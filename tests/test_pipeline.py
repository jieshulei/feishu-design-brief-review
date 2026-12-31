import csv
import json
from collections import Counter

import httpx
import pytest

import main


@pytest.fixture
def local_paths(monkeypatch, tmp_path):
    monkeypatch.setattr(main, "load_dotenv", lambda *args: None)
    for key in ("DEEPSEEK_API_KEY", "SAMPLE_PATH", "GOLD_PATH", "MOCK_PATH", "HTTP_TIMEOUT_SECONDS"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("OUTPUT_DIR", str(tmp_path / "output"))
    monkeypatch.setenv("REPORTS_DIR", str(tmp_path / "reports"))
    return tmp_path


@pytest.mark.parametrize("flag", ["--offline", "--dry-run"])
def test_offline_mock_generates_json_and_report_without_http(monkeypatch, local_paths, flag):
    def reject_request(*args, **kwargs):
        pytest.fail("离线 mock 不应发起 HTTP 请求")

    monkeypatch.setattr(httpx.Client, "send", reject_request)
    assert main.main([flag, "--mock-llm"]) == 0
    output, = (local_paths / "output").glob("run_*.json")
    report, = (local_paths / "reports").glob("run_*.md")
    assert output.stem == report.stem
    data = json.loads(output.read_text(encoding="utf-8"))
    assert data["model"] == "mock"
    assert len(data["records"]) == 20
    assert Counter(record["fields"]["状态"] for record in data["records"]) == {
        "可排期": 11, "需补充": 7, "需人工": 2,
    }
    by_id = {record["brief_id"]: record for record in data["records"]}
    assert by_id["DEMO-04"]["fields"]["截止日期"] == "2026-06-19"
    assert by_id["DEMO-06"]["fields"]["尺寸"] == "1080x1920"
    assert by_id["DEMO-06"]["attempts"] == 2
    assert by_id["DEMO-12"]["fields"]["缺失信息"] == "尺寸、截止日期"
    assert by_id["DEMO-19"]["fields"]["数量"] == 2
    assert len(by_id["DEMO-07"]["validation_errors"]) == 2
    assert data["webhook_preview"]["content"]["text"] == data["summary"]
    markdown = report.read_text(encoding="utf-8")
    assert "预录的 mock 响应" in markdown
    assert "| 数量 | 17/20 |" in markdown
    assert "| 截止日期 | 18/20 |" in markdown
    assert "| 状态 | 20/20 |" in markdown


def test_csv_matches_twenty_sample_records():
    json_path = main.ROOT / "data/sample_briefs.json"
    rows = json.loads(json_path.read_text(encoding="utf-8"))
    with json_path.with_suffix(".csv").open(encoding="utf-8-sig", newline="") as file:
        csv_rows = list(csv.DictReader(file))
    assert len(csv_rows) == len(rows) == 20
    assert csv_rows == [
        {"需求编号": row["brief_id"], "需求描述": row["description"],
         "提交日": row["submitted_on"], "状态": ""}
        for row in rows
    ]


def test_mock_does_not_depend_on_gold(monkeypatch, local_paths):
    monkeypatch.setenv("GOLD_PATH", str(local_paths / "absent.json"))
    assert main.main(["--offline", "--mock-llm"]) == 0
    report, = (local_paths / "reports").glob("run_*.md")
    assert "未提供 gold 标注，未评分" in report.read_text(encoding="utf-8")


@pytest.mark.parametrize("fail_second_write", [False, True])
def test_online_confirmation_order_and_readback(monkeypatch, local_paths, fail_second_write):
    config = {
        "FEISHU_BASE_URL": "https://feishu.invalid",
        "FEISHU_APP_ID": "demo", "FEISHU_APP_SECRET": "test-only",
        "FEISHU_APP_TOKEN": "base", "FEISHU_TABLE_ID": "tbl",
        "FEISHU_WEBHOOK_URL": "https://webhook.invalid/test",
        "FEISHU_WEBHOOK_SECRET": "",
        "FEISHU_BATCH_SIZE": "1", "FEISHU_PAGE_SIZE": "1", "FEISHU_RATE_RETRIES": "0",
        "DEEPSEEK_BASE_URL": "https://model.invalid", "DEEPSEEK_MODEL": "deepseek-flash",
        "DEEPSEEK_API_KEY": "test-only",
    }
    for name, value in config.items():
        monkeypatch.setenv(name, value)
    operations = []
    table = {}
    label = json.loads((main.ROOT / "data/gold.json").read_text(encoding="utf-8"))["DEMO-01"]
    label.pop("status")
    records_root = "/open-apis/bitable/v1/apps/base/tables/tbl/records"

    def handler(request):
        body = json.loads(request.content)
        path = request.url.path
        operation = path.rsplit("/", 1)[-1]
        operations.append(operation)
        if path == "/open-apis/auth/v3/tenant_access_token/internal":
            return httpx.Response(200, json={"code": 0, "tenant_access_token": "test", "expire": 7200})
        if path == f"{records_root}/search":
            first = "page_token" not in request.url.params
            index = 1 if first else 2
            return httpx.Response(200, json={"code": 0, "data": {
                "items": [{"record_id": f"r{index}", "fields": {
                    "需求编号": f"LIVE-{index}", "需求描述": f"测试需求 {index}", "提交日": "2026-06-08",
                }}],
                "has_more": first, "page_token": "n2" if first else None,
            }})
        if path == "/chat/completions":
            assert body["model"] == "deepseek-flash"
            assert body["thinking"] == {"type": "disabled"}
            assert body["response_format"] == {"type": "json_object"}
            assert "JSON Schema" in body["messages"][0]["content"]
            return httpx.Response(200, json={
                "choices": [{"message": {"content": json.dumps(label, ensure_ascii=False)}}],
            })
        if path == f"{records_root}/batch_get":
            records = [{"record_id": k, "fields": {
                "需求编号": "LIVE-"+k[1:], "需求描述": "测试需求 "+k[1:], "提交日": "2026-06-08",
                **table.get(k, {})}} for k in body["record_ids"]]
            return httpx.Response(200, json={"code": 0, "data": {"records": records}})
        if path == f"{records_root}/batch_update":
            assert len(body["records"]) == 1
            row = body["records"][0]
            assert row["fields"]["状态"] == "可排期"
            assert row["fields"]["截止日期"] == "2026-06-15"
            if row["record_id"] == "r2" and fail_second_write:
                return httpx.Response(403, json={"code": 1254302})
            table[row["record_id"]] = row["fields"]
            return httpx.Response(200, json={"code": 0, "data": {"records": body["records"]}})
        pytest.fail("不应调用群通知")

    def review(results, feishu, size, model):
        from approval import Session
        assert operations == ["internal", "search", "search", "completions", "completions"]
        session = Session(results, feishu, size)
        tickets = {r.brief.brief_id: session.confirm(r.brief.brief_id, [
            "新品 Banner", "1440x560", "2", "2026-06-15", "官网首屏"]) for r in results}
        outcome = session.submit(tickets)
        assert outcome["LIVE-1"]["state"] == "ok"
        assert outcome["LIVE-2"]["state"] == ("retry" if fail_second_write else "ok")
        assert len(table) == (1 if fail_second_write else 2)

    real_client = httpx.Client
    monkeypatch.setattr(httpx, "Client", lambda **kwargs: real_client(transport=httpx.MockTransport(handler), **kwargs))
    monkeypatch.setattr(main, "serve", review)
    assert main.main([]) == 0
    assert not operations
    assert main.main(["--review-online"]) == 0
    assert operations[5:] == ["batch_get", "batch_update", "batch_get"] * 2
