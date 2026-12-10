import argparse
import hashlib
import json
import math
import os
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path
from time import perf_counter

import httpx
from dotenv import load_dotenv
from pydantic import ValidationError

from feishu_client import FeishuClient, FeishuError
from llm_extract import DeepSeek, MockDeepSeek, ModelAPIError
from metrics import load_gold, report_text
from notify import NotifyError, send_summary, summary_text, webhook_payload
from schema import Brief, Review
from validate import review_brief


ROOT = Path(__file__).resolve().parent


def configured_path(name: str, default: str) -> Path:
    return ROOT / (os.getenv(name, "").strip() or default)


def required(name: str) -> str:
    value = os.getenv(name, "").strip()
    if not value:
        raise ValueError(f"请在 .env 设置 {name}")
    return value


def integer_setting(name: str, default: int, minimum: int, maximum: int) -> int:
    value = os.getenv(name, "").strip() or str(default)
    if not value.isascii() or not value.isdecimal() or len(value) > 4 or not minimum <= int(value) <= maximum:
        raise ValueError(f"{name} 须为 {minimum} 到 {maximum} 的整数")
    return int(value)


def load_samples(path: Path) -> tuple[str, list[Brief]]:
    raw = path.read_bytes()
    rows = json.loads(raw)
    if not isinstance(rows, list):
        raise ValueError("样例文件须为 JSON 数组")
    briefs = []
    for row in rows:
        if not isinstance(row, dict) or not all(
            isinstance(row.get(name), str) for name in ("brief_id", "description", "submitted_on")
        ) or not row["brief_id"].strip():
            raise ValueError("每条样例须包含 brief_id、description 和 submitted_on 三个文本字段")
        if row.get("status") not in (None, ""):
            continue
        briefs.append(Brief(row["brief_id"], row["brief_id"], row["description"], row["submitted_on"]))
    return hashlib.sha256(raw).hexdigest(), briefs


def output_record(result: Review) -> dict:
    return {
        "brief_id": result.brief.brief_id,
        "submitted_on": result.brief.submitted_on,
        "extraction": result.extraction.model_dump() if result.extraction else None,
        "attempts": result.attempts,
        "validation_errors": result.errors,
        **result.update_record(),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="设计需求单 AI 预审")
    parser.add_argument("--offline", "--dry-run", action="store_true", help="读本地样例，写 JSON，不连接飞书")
    parser.add_argument("--mock-llm", action="store_true", help="离线回放预录模型响应，无需 API key")
    args = parser.parse_args(argv)
    if args.mock_llm and not args.offline:
        parser.error("--mock-llm 只能与 --offline 或 --dry-run 一起使用")
    load_dotenv(ROOT / ".env")

    model = os.getenv("DEEPSEEK_MODEL", "").strip() or "deepseek-flash"
    gold_path = configured_path("GOLD_PATH", "data/gold.json")
    output_dir = configured_path("OUTPUT_DIR", "output")
    report_dir = configured_path("REPORTS_DIR", "reports")
    prefix = datetime.now().strftime("run_%Y%m%d_%H%M")
    stem = prefix
    sequence = 1
    while (report_dir / f"{stem}.md").exists() or (args.offline and (output_dir / f"{stem}.json").exists()):
        sequence += 1
        stem = f"{prefix}_{sequence}"

    started = perf_counter()
    results: list[Review] = []
    gold = None
    failure = None
    confirmed = 0
    delivered = False
    notification_attempted = False
    offline_path = None
    try:
        gold = load_gold(gold_path) if gold_path.is_file() else None
        timeout = float(os.getenv("HTTP_TIMEOUT_SECONDS", "").strip() or "45")
        if not math.isfinite(timeout) or timeout <= 0:
            raise ValueError("HTTP_TIMEOUT_SECONDS 须为有限正数")
        with httpx.Client(timeout=timeout) as http:
            if args.mock_llm:
                extract = MockDeepSeek(configured_path("MOCK_PATH", "data/mock_responses.json"))
            else:
                extract = DeepSeek(
                    http, os.getenv("DEEPSEEK_BASE_URL", "").strip() or "https://api.deepseek.com",
                    required("DEEPSEEK_API_KEY"), model,
                )

            if args.offline:
                sample_sha, briefs = load_samples(configured_path("SAMPLE_PATH", "data/sample_briefs.json"))
            else:
                webhook_url = required("FEISHU_WEBHOOK_URL")
                page_size = integer_setting("FEISHU_PAGE_SIZE", 100, 1, 500)
                batch_size = integer_setting("FEISHU_BATCH_SIZE", 100, 1, 500)
                feishu = FeishuClient(
                    http, base_url=os.getenv("FEISHU_BASE_URL", "").strip() or "https://open.feishu.cn",
                    app_id=required("FEISHU_APP_ID"), app_secret=required("FEISHU_APP_SECRET"),
                    app_token=required("FEISHU_APP_TOKEN"), table_id=required("FEISHU_TABLE_ID"),
                    rate_retries=integer_setting("FEISHU_RATE_RETRIES", 3, 0, 6),
                )
                # Finish pagination before writes can change the set returned by isEmpty.
                briefs = list(feishu.pending_briefs(page_size))

            if len({brief.brief_id for brief in briefs}) != len(briefs):
                raise ValueError("待处理记录存在重复需求编号，请修正编号后重试")
            for brief in briefs:
                results.append(review_brief(brief, extract))

            counts = Counter(row.status for row in results)
            if args.offline:
                output_dir.mkdir(parents=True, exist_ok=True)
                path = output_dir / f"{stem}.json"
                output = {
                    "mode": "offline",
                    "sample_sha256": sample_sha,
                    "model": "mock" if args.mock_llm else model,
                    "summary": summary_text(counts),
                    "records": [output_record(row) for row in results],
                    "webhook_preview": webhook_payload(counts),
                }
                with path.open("x", encoding="utf-8") as file:
                    json.dump(output, file, ensure_ascii=False, indent=2)
                    file.write("\n")
                offline_path = path
            elif results:
                for size in feishu.batch_update([row.update_record() for row in results], batch_size):
                    confirmed += size
                notification_attempted = True
                send_summary(http, webhook_url, webhook_payload(counts, os.getenv("FEISHU_WEBHOOK_SECRET", "").strip()))
                delivered = True
    except (FeishuError, ModelAPIError, NotifyError, ValueError, OSError, httpx.InvalidURL) as error:
        # Do not print exception bodies that can include raw input, URLs or secrets.
        if isinstance(error, (OSError, httpx.InvalidURL)):
            failure = f"读取或写入失败（{type(error).__name__}）"
        elif isinstance(error, ValidationError):
            failure = "gold 标注格式与字段定义不符"
        else:
            failure = str(error)

    elapsed = perf_counter() - started
    summary = summary_text(Counter(row.status for row in results))
    if args.offline:
        delivery = "已生成本地 JSON 与通知预览" if offline_path else "未完成本地写入"
    else:
        notice = "已推送群通知" if delivered else ("群通知未确认送达" if notification_attempted else "未发送群通知")
        delivery = f"已确认写回 {confirmed}/{len(results)} 条，{notice}"
    try:
        report_dir.mkdir(parents=True, exist_ok=True)
        report = report_dir / f"{stem}.md"
        with report.open("x", encoding="utf-8") as file:
            file.write(report_text(
                mode="离线（本地样例）" if args.offline else "联机（飞书多维表格）",
                model="Mock LLM（预录响应）" if args.mock_llm else model,
                uses_mock=args.mock_llm,
                elapsed=elapsed, results=results, gold=gold, summary=summary, delivery=delivery, failure=failure,
            ))
    except OSError as error:
        print(f"无法写入报告（{type(error).__name__}）", file=sys.stderr)
        if failure:
            print(f"运行中止　{failure}", file=sys.stderr)
        print(delivery)
        return 1

    print(summary)
    print(f"总耗时 {elapsed:.4f} 秒" + (f"，单条平均 {elapsed / len(results):.4f} 秒" if results else ""))
    print(delivery)
    if offline_path:
        print(f"结果　{offline_path}")
    print(f"报告　{report}")
    if failure:
        print(f"运行中止　{failure}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
