"""Interactive manual and AI-assisted timing for the 20 bundled examples."""

import argparse
import hashlib
import json
import re
import sys
from datetime import datetime
from pathlib import Path
from time import perf_counter


ROOT = Path(__file__).resolve().parents[1]
SAMPLES = ROOT / "data" / "sample_briefs.json"
REPORTS = ROOT / "reports"


def sample_batch() -> tuple[str, list[dict]]:
    raw = SAMPLES.read_bytes()
    rows = json.loads(raw)
    if not isinstance(rows, list) or len(rows) != 20 or len({row["brief_id"] for row in rows}) != 20:
        raise ValueError("随附计时样本须为 20 条且需求编号唯一")
    return hashlib.sha256(raw).hexdigest(), rows


def read_review_run(path: Path, sample_sha: str, sample_ids: list[str]) -> tuple[dict, dict]:
    raw = path.read_bytes()
    output = json.loads(raw)
    model = output.get("model")
    if output.get("mode") != "offline" or not isinstance(model, str) or not model or model == "mock":
        raise ValueError("请选择真实 DeepSeek 离线试跑生成的结果 JSON")
    records = output.get("records", [])
    if output.get("sample_sha256") != sample_sha or [row["brief_id"] for row in records] != sample_ids:
        raise ValueError("试跑输入必须与随附 20 条样例完全一致")
    report = (REPORTS / path.with_suffix(".md").name).read_text(encoding="utf-8")
    elapsed = re.search(r"^- 总耗时　([0-9]+\.[0-9]+) 秒$", report, re.MULTILINE)
    if not elapsed or "**运行中止**" in report or f"- 抽取　{model}\n" not in report:
        raise ValueError("找不到与结果对应的完整真实模型报告")
    return {
        "output": str(path.resolve()),
        "output_sha256": hashlib.sha256(raw).hexdigest(),
        "model": model,
        "pipeline_seconds": float(elapsed[1]),
    }, {
        row["brief_id"]: row["fields"] for row in records
    }


def record_interactively(rows: list[dict], suggestions: dict | None) -> tuple[list[dict], float]:
    if not sys.stdin.isatty():
        raise ValueError("请本人在交互式终端中按回车计时")
    if suggestions is None:
        print("手工记录物料、尺寸、数量、截止日期、渠道、缺失项、追问和状态。请先准备一张空表。")
    else:
        print("请检查展示的预审结果，并实际记录改正或转人工处理，直到可交付。")
    input("准备好后按回车开始。")
    measurements = []
    for index, row in enumerate(rows, start=1):
        started = perf_counter()
        print(f"\n[{index}/{len(rows)}] {row['brief_id']}　提交日 {row['submitted_on']}")
        print(row["description"])
        if suggestions is not None:
            for name, value in suggestions[row["brief_id"]].items():
                print(f"  {name}　{'（空）' if value is None else value}")
        input("完成本条后按回车。")
        measurements.append({"brief_id": row["brief_id"], "seconds": perf_counter() - started})
    started = perf_counter()
    input("\n完成三类状态的汇总并核对交付结果后按回车。")
    return measurements, perf_counter() - started


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="由用户本人进行设计需求计时")
    parser.add_argument("--review-output", type=Path, help="用真实离线输出做逐条抽查及纠错计时")
    args = parser.parse_args(argv)
    output = REPORTS / ("tool_review_timing.json" if args.review_output else "manual_timing.json")
    try:
        if output.exists():
            raise ValueError(f"已有计时文件 {output.name}，请先归档后再开始另一轮")
        sample_sha, rows = sample_batch()
        source = suggestions = None
        if args.review_output:
            source, suggestions = read_review_run(args.review_output, sample_sha, [row["brief_id"] for row in rows])
        measurements, final_check_seconds = record_interactively(rows, suggestions)
        session = {
            "kind": "tool_review" if args.review_output else "manual",
            "finished_at": datetime.now().astimezone().isoformat(timespec="seconds"),
            "sample_sha256": sample_sha,
            "records": measurements,
            "final_check_seconds": final_check_seconds,
            "source_run": source,
        }
        REPORTS.mkdir(exist_ok=True)
        with output.open("x", encoding="utf-8") as file:
            json.dump(session, file, ensure_ascii=False, indent=2)
            file.write("\n")
    except (KeyboardInterrupt, EOFError):
        print("\n计时已取消。", file=sys.stderr)
        return 1
    except (OSError, ValueError, KeyError, TypeError) as error:
        print(f"无法保存本轮计时　{error}", file=sys.stderr)
        return 1
    print(f"已保存 {output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
