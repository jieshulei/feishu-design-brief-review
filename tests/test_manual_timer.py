import json
from types import SimpleNamespace

import metrics
from scripts import manual_timer


def test_review_edits_current_ai_fields_and_excludes_pauses(monkeypatch, capsys):
    answers = iter(["", "p", "", "e", "2", "4", "", "p", "", ""])
    ticks = iter([10, 12, 32, 45, 50, 52, 57, 65])
    monkeypatch.setattr("builtins.input", lambda _: next(answers))
    monkeypatch.setattr(manual_timer, "perf_counter", lambda: next(ticks))
    monkeypatch.setattr(manual_timer.sys, "stdin", SimpleNamespace(isatty=lambda: True))
    rows = [{"brief_id": "test-case", "submitted_on": "2026-06-08", "description": "测试描述"}]
    suggestions = {"test-case": {"状态": "可排期", "数量": 2}}

    reviewed, final_check = manual_timer.record_interactively(rows, suggestions)

    assert reviewed == [{
        "brief_id": "test-case",
        "seconds": 15,
        "reviewed_fields": {"状态": "可排期", "数量": 4},
    }]
    assert suggestions["test-case"]["数量"] == 2
    assert final_check == 10
    output = capsys.readouterr().out
    assert "测试描述" in output and "数量　2" in output and "数量　4" in output


def test_comparison_includes_all_three_tool_stages(monkeypatch, tmp_path):
    monkeypatch.setattr(manual_timer, "REPORTS", tmp_path)
    monkeypatch.setattr(manual_timer, "sample_batch", lambda: ("test-sha", [{"brief_id": "test-case"}]))
    source = {"output": str(tmp_path / "source.json"), "pipeline_seconds": 10, "model": "test-fixture"}
    monkeypatch.setattr(manual_timer, "read_review_run", lambda *_: (source, {}))
    for kind, row_time, final_time, path in [
        ("manual", 50, 10, "manual_timing.json"),
        ("tool_review", 20, 5, "tool_review_timing.json"),
    ]:
        (tmp_path / path).write_text(json.dumps({
            "kind": kind,
            "finished_at": "2026-12-11T00:00:00+08:00",
            "sample_sha256": "test-sha",
            "records": [{"brief_id": "test-case", "seconds": row_time}],
            "final_check_seconds": final_time,
            "source_run": source if kind == "tool_review" else None,
        }), encoding="utf-8")

    assert metrics.comparison_main() == 0

    report = (tmp_path / "timing_comparison.md").read_text(encoding="utf-8")
    assert "人工 1.00 分钟 vs 工具 0.58 分钟" in report
    assert "逐条人工复核与纠错　20.00 秒" in report
    assert "工具侧最终检查与汇总　5.00 秒" in report
