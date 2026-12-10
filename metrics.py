import json
from pathlib import Path

from schema import FIELD_LABELS, Extraction, Review, Status


class GoldLabel(Extraction):
    status: Status


def load_gold(path: Path) -> dict[str, GoldLabel]:
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or not data:
        raise ValueError("gold 文件须为以需求编号为键的非空 JSON 对象")
    return {brief_id: GoldLabel.model_validate(expected) for brief_id, expected in data.items()}


def accuracy_lines(gold: dict[str, GoldLabel] | None, results: list[Review]) -> list[str]:
    if gold is None:
        return ["未提供 gold 标注，未评分。"]
    matched = [(result, gold[result.brief.brief_id]) for result in results if result.brief.brief_id in gold]
    count = len(matched)
    lines = [
        f"标注覆盖 {count}/{len(gold)} 条；本次另有 {len(results) - count} 条预审结果没有对应标注。",
        "",
    ]
    if not matched:
        return lines + ["本次没有可评分记录。"]
    lines += [
        "只对本次已处理且有标注的记录评分。前五项为规范化后逐字段精确匹配。"
        "有有效结构化结果时，正确留空可得分。没有有效结构化结果时，五个字段及缺项集合均计错。",
        "追问话术统计文本一致数，话术的恰当性由人工复核。",
        "",
        "| 指标 | 正确数 / 参评数 | 比例 |",
        "| --- | ---: | ---: |",
    ]

    def row(label: str, correct: int) -> str:
        return f"| {label} | {correct}/{count} | {correct / count:.1%} |"

    for name, label in FIELD_LABELS.items():
        correct = sum(
            actual.extraction is not None and getattr(actual.extraction, name) == getattr(expected, name)
            for actual, expected in matched
        )
        lines.append(row(label, correct))
    lines.extend([
        row("缺失信息集合", sum(
            actual.extraction is not None and set(actual.extraction.missing_fields) == set(expected.missing_fields)
            for actual, expected in matched
        )),
        row("状态", sum(actual.status == expected.status for actual, expected in matched)),
        row("追问话术（文本一致）", sum(actual.follow_up == expected.follow_up for actual, expected in matched)),
    ])
    return lines


def report_text(
    *, mode: str, model: str, uses_mock: bool, elapsed: float, results: list[Review],
    gold: dict[str, GoldLabel] | None, summary: str, delivery: str, failure: str | None,
) -> str:
    count = len(results)
    timing = f"{elapsed / count:.4f} 秒" if count else "无记录"
    lines = [
        "# 设计需求单 AI 预审运行报告",
        "",
        f"- 模式　{mode}",
        f"- 抽取　{model}",
        f"- 结果　{summary}",
        f"- 写回与通知　{delivery}",
        f"- 处理记录　{count} 条，其中 {sum(item.attempts == 2 for item in results)} 条触发一次校验重试",
        f"- 总耗时　{elapsed:.4f} 秒",
        f"- 单条平均耗时　{timing}",
        "",
        "总耗时从读取输入前计到结果写入本地或飞书写回及通知结束，报告生成与写盘在计时之后。"
        "单条平均耗时以已生成预审结果的条数为分母。",
    ]
    if uses_mock:
        lines.extend([
            "",
            "**本次使用预录的 mock 响应。** 计时只反映本地模拟流程；准确率反映对样例标注的回归结果。",
            "实际模型能力和人工节省时间需要真实接入后单独测量。",
        ])
    if failure:
        lines.extend(["", f"**运行中止**　{failure}"])
    lines.extend(["", "## 标注对照", "", *accuracy_lines(gold, results), ""])
    return "\n".join(lines)


def measured_seconds(value: object) -> float:
    from math import isfinite

    if type(value) not in (int, float) or not isfinite(value) or value <= 0:
        raise ValueError("计时记录须包含有效的正数秒数")
    return value


def read_timing_session(path: Path, kind: str, sample_sha: str, sample_ids: list[str]) -> tuple[dict, float, float]:
    session = json.loads(path.read_text(encoding="utf-8"))
    rows = session["records"]
    if (
        session["kind"] != kind
        or session["sample_sha256"] != sample_sha
        or [row["brief_id"] for row in rows] != sample_ids
    ):
        raise ValueError(f"{path.name} 的标记或样本与当前 20 条需求不一致")
    seconds = sum(measured_seconds(row["seconds"]) for row in rows)
    return session, seconds, measured_seconds(session["final_check_seconds"])


def comparison_main() -> int:
    import sys
    from datetime import datetime

    from scripts.manual_timer import REPORTS, read_review_run, sample_batch

    try:
        sample_sha, rows = sample_batch()
        sample_ids = [row["brief_id"] for row in rows]
        manual, manual_rows, manual_final = read_timing_session(
            REPORTS / "manual_timing.json", "manual", sample_sha, sample_ids,
        )
        tool, review_rows, review_final = read_timing_session(
            REPORTS / "tool_review_timing.json", "tool_review", sample_sha, sample_ids,
        )
        source, _ = read_review_run(Path(tool["source_run"]["output"]), sample_sha, sample_ids)
        if source != tool["source_run"]:
            raise ValueError("被复核的抽取结果或运行报告已经变更")
        pipeline_seconds = measured_seconds(source["pipeline_seconds"])
        manual_seconds = manual_rows + manual_final
        assisted_manual_seconds = review_rows + review_final
        tool_seconds = pipeline_seconds + review_rows + review_final
        manual_date, review_date = (
            datetime.fromisoformat(run["finished_at"]).strftime("%Y-%m-%d") for run in (manual, tool)
        )
        headline = f"人工 {manual_seconds / 60:.2f} 分钟 vs 工具 {tool_seconds / 60:.2f} 分钟（含抽查纠错）"
        report = "\n".join([
            "# 设计需求预审 · 人工与工具计时",
            "",
            headline,
            "",
            f"- 样本　{len(sample_ids)} 条相同的虚构设计需求",
            f"- 人工整理　{manual_seconds:.2f} 秒（{manual_date}）",
            f"- {source['model']} 离线运行　{pipeline_seconds:.4f} 秒",
            f"- 逐条人工复核与纠错　{review_rows:.2f} 秒（{review_date}）",
            f"- 工具侧最终检查与汇总　{review_final:.2f} 秒",
            f"- 人工操作时间减少比例　{(manual_seconds - assisted_manual_seconds) / manual_seconds:.1%}",
            f"- 计入工具运行后的总耗时变化　{(tool_seconds - manual_seconds) / manual_seconds:+.1%}",
            "",
            "工具侧总耗时 = AI 离线运行 + 逐条人工复核与纠错 + 最终检查与汇总。",
            "脚本提供的主动暂停不计入人工用时。AI 运行时间包含真实 DeepSeek 的请求等待和本地结果写入。",
            "当前样本为本地演示，计时未覆盖真实飞书写回、多人协作等待和二次回访。",
            "",
        ])
        path = REPORTS / "timing_comparison.md"
        path.write_text(report, encoding="utf-8")
    except FileNotFoundError as error:
        missing = Path(error.filename).name if error.filename else "计时文件"
        print(f"缺少 {missing}，请完成对应真人计时或保留原始模型试跑产物。", file=sys.stderr)
        return 1
    except (OSError, ValueError, KeyError, TypeError) as error:
        print(f"无法生成计时对照　{error}", file=sys.stderr)
        return 1
    print(headline)
    print(path)
    return 0


if __name__ == "__main__":
    raise SystemExit(comparison_main())
