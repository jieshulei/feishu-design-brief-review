import json

import httpx
import pytest

import feishu_client
from feishu_client import FeishuClient, FeishuError, submitted_date


RECORDS = "/open-apis/bitable/v1/apps/base-test/tables/tbl-test/records"
AUTH = "/open-apis/auth/v3/tenant_access_token/internal"


def make_client(http, **kwargs):
    return FeishuClient(
        http, base_url="https://feishu.invalid", app_id="test",
        app_secret="test", app_token="base-test", table_id="tbl-test", **kwargs,
    )


def token(value="first"):
    return httpx.Response(200, json={"code": 0, "tenant_access_token": value, "expire": 7200})


def page(items, next_token=None):
    return httpx.Response(200, json={
        "code": 0, "data": {"items": items, "has_more": next_token is not None, "page_token": next_token},
    })


def test_search_paginates_in_query_and_keeps_only_pending():
    requests = []

    def handler(request):
        requests.append(request)
        assert request.method == "POST"
        if request.url.path == AUTH:
            assert json.loads(request.content) == {"app_id": "test", "app_secret": "test"}
            return token()
        assert request.url.path == f"{RECORDS}/search"
        assert request.headers["Authorization"] == "Bearer first"
        assert request.url.params["page_size"] == "2"
        assert json.loads(request.content)["filter"] == {
            "conjunction": "and", "conditions": [{"field_name": "状态", "operator": "isEmpty", "value": []}],
        }
        if "page_token" not in request.url.params:
            return page([
                {"record_id": "rec1", "fields": {"需求编号": [{"text": "D1", "type": "text"}],
                    "需求描述": [{"text": "分段"}, {"text": "文本"}], "提交日": "2026-06-08"}},
                {"record_id": "done", "fields": {"状态": "可排期"}},
            ], "next/+")
        assert request.url.params["page_token"] == "next/+"
        return page([{"record_id": "rec2", "fields": {"状态": None, "需求描述": "第二页"}}])

    with httpx.Client(transport=httpx.MockTransport(handler)) as http:
        rows = list(make_client(http).pending_briefs(2))
    assert len(requests) == 3
    assert [(row.record_id, row.brief_id, row.description) for row in rows] == [
        ("rec1", "D1", "分段文本"), ("rec2", "rec2", "第二页"),
    ]


def test_repeated_cursor_fails_fast():
    def handler(request):
        return token() if request.url.path == AUTH else page([], "repeated")

    with httpx.Client(transport=httpx.MockTransport(handler)) as http:
        with pytest.raises(FeishuError, match="page_token"):
            list(make_client(http).pending_briefs(1))


def test_refreshes_rejected_token_and_backs_off_on_both_rate_limit_forms(monkeypatch):
    waits = []
    monkeypatch.setattr(feishu_client.time, "sleep", waits.append)
    replies = iter([
        token("expired"),
        httpx.Response(400, json={"code": 99991663}),
        token("new"),
        httpx.Response(429, headers={"Retry-After": "3"}, text="rate limited"),
        httpx.Response(200, json={"code": 99991400}),
        page([]),
    ])
    headers = []

    def handler(request):
        headers.append(request.headers.get("Authorization"))
        return next(replies)

    with httpx.Client(transport=httpx.MockTransport(handler)) as http:
        assert list(make_client(http).pending_briefs(100)) == []
    assert headers == [None, "Bearer expired", None, "Bearer new", "Bearer new", "Bearer new"]
    assert waits == [3, 2]


def test_rate_limit_retry_budget(monkeypatch):
    waits = []
    monkeypatch.setattr(feishu_client.time, "sleep", waits.append)

    def handler(request):
        return token() if request.url.path == AUTH else httpx.Response(200, json={"code": 99991400})

    with httpx.Client(transport=httpx.MockTransport(handler)) as http:
        with pytest.raises(FeishuError, match="99991400"):
            list(make_client(http, rate_retries=2).pending_briefs(1))
    assert waits == [1, 2]


def test_batch_requires_acknowledgment_for_every_record():
    def handler(request):
        if request.url.path == AUTH:
            return token()
        return httpx.Response(200, json={"code": 0, "data": {"records": []}})

    with httpx.Client(transport=httpx.MockTransport(handler)) as http:
        with pytest.raises(FeishuError, match="未确认"):
            list(make_client(http).batch_update([{"record_id": "rec1", "fields": {"状态": "可排期"}}], 1))


@pytest.mark.parametrize(("value", "expected"), [
    (1780848000000, "2026-06-08"),
    (1780847999999, "2026-06-07"),
    ("2026-06-08", "2026-06-08"),
    ([{"text": "2026-06-08"}], "2026-06-08"),
    (True, ""),
    (10**100, ""),
])
def test_imported_submission_date(value, expected):
    assert submitted_date(value) == expected
