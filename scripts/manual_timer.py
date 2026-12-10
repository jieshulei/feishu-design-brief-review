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


def show_fields(fields: dict) -> None:
    for name, value in fields.items():
        print(f"  {name}　{'（空）' if value is None else value}")


def edit_field(fields: dict) -> None:
    names = list(fields)
    for number, name in enumerate(names, start=1):
        print(f"  {number}. {name}")
    choice = input("输入字段编号，直接回车返回：").strip()
    if not choice:
        return
    if choice not in {str(number) for number in range(1, len(names) + 1)}:
        print("字段编号无效。")
        return
    name = names[int(choice) - 1]
    value = input(f"{name}的新值（直接回车保留，输入 - 清空）：").strip()
    if not value:
        return
    if name == "状态" and value not in ("可排期", "需补充", "需人工"):
        print("状态须为可排期、需补充或需人工。")
        return
    if value == "-":
        fields[name] = None
    elif name == "数量":
        try:
            number = int(value)
        except ValueError:
            print("数量须为正整数。")
            return
        if number <= 0:
            print("数量须为正整数。")
            return
        fields[name] = number
    else:
        fields[name] = value


def wait_for_completion(prompt: str, fields: dict | None = None) -> float:
    paused_seconds = 0.0
    instructions = "回车完成 / P 暂停"
    if fields is not None:
        instructions += " / E 修改"
    while True:
        action = input(f"{prompt} [{instructions}] ").strip().lower()
        if not action:
            return paused_seconds
        if action == "p":
            paused_at = perf_counter()
            input("已暂停，准备好后按回车继续。")
            paused_seconds += perf_counter() - paused_at
        elif action == "e" and fields is not None:
            edit_field(fields)
            print("当前结果")
            show_fields(fields)
        else:
            print("命令无效，请按括号内提示操作。")


def record_interactively(rows: list[dict], suggestions: dict | None) -> tuple[list[dict], float]:
    if not sys.stdin.isatty():
        raise ValueError("请本人在交互式终端中按回车计时")
    if suggestions is None:
        print("手工记录物料、尺寸、数量、截止日期、渠道、缺失项、追问和状态。请先准备一张空表。")
    else:
        print("逐条核对 AI 结果，必要时修改字段或标记人工跟进。完成 20 条及最终检查后保存。")
    input("准备好后按回车开始。")
    measurements = []
    for index, row in enumerate(rows, start=1):
        started = perf_counter()
        brief_id = row["brief_id"]
        print(f"\n[{index}/{len(rows)}] {brief_id}　提交日 {row['submitted_on']}")
        print(row["description"])
        fields = None
        if suggestions is not None:
            fields = suggestions[brief_id].copy()
            show_fields(fields)
        paused_seconds = wait_for_completion("处理本条", fields)
        measurement = {"brief_id": brief_id, "seconds": perf_counter() - started - paused_seconds}
        if fields is not None:
            measurement["reviewed_fields"] = fields
        measurements.append(measurement)
    started = perf_counter()
    if suggestions is not None:
        print("\n最终检查")
        for status in ("可排期", "需补充", "需人工"):
            count = sum(row["reviewed_fields"]["状态"] == status for row in measurements)
            print(f"  {status}　{count} 条")
    paused_seconds = wait_for_completion("核对交付结果与三类状态汇总")
    return measurements, perf_counter() - started - paused_seconds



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
