import httpx
import pytest

from approval import Session
from desk import Sandbox
from feishu_client import FeishuClient
from schema import Brief, Review, DESCRIPTION_FIELD, ID_FIELD, SUBMITTED_FIELD, FIELD_LABELS

VALUES = ["活动图", "960x540", "3", "2026-06-20", "校园论坛"]


@pytest.fixture
def pair():
    rows = [Review(Brief("r"+k, k, "活动图 3 张", "2026-06-08"), "可排期", 1, None, "") for k in "AB"]
    api = Sandbox(rows)
    with httpx.Client(transport=httpx.MockTransport(lambda req: api.handle(req))) as http:
        client = FeishuClient(http, base_url="https://mock.invalid", app_id="id", app_secret="test",
                              app_token="base", table_id="table")
        yield Session(rows, client, 50), api


def test_only_current_confirmation_can_submit(pair):
    desk, api = pair
    old = desk.confirm("A", VALUES)
    new = desk.confirm("A", VALUES[:2]+["5"]+VALUES[3:])
    for request in ({}, {"A": old}, {"A": new, "B": "invalid"}, {"A": VALUES}):
        with pytest.raises(ValueError):
            desk.submit(request)
    assert api.writes == []
    for _ in range(2):
        assert desk.submit({"A": new})["A"]["state"] == "ok"
    assert api.writes == ["rA"]
    assert api.table["rA"]["数量"] == 5
    with pytest.raises(ValueError):
        desk.confirm("A", VALUES)


@pytest.mark.parametrize("i,bad", [(1,"3:2"),(2,"0"),(2,True),(2,"3.1"),(3,"2026-06-31"),(3,"2026-06-07")])
def test_invalid_fields_rejected_on_server(pair, i, bad):
    desk, api = pair
    with pytest.raises(ValueError):
        desk.confirm("A", VALUES[:i]+[bad]+VALUES[i+1:])
    assert not desk.confirmed and not api.writes


def test_missing_follow_up_recomputed(pair):
    desk, api = pair
    desk.submit({"A":desk.confirm("A", ["海报", "", "1", "", "门店"])})
    row = api.table["rA"]
    assert (row["状态"],row["缺失信息"],row["追问话术"]) == ("需补充","尺寸、截止日期","请补充尺寸、截止日期。")


@pytest.mark.parametrize("field", [ID_FIELD, DESCRIPTION_FIELD, SUBMITTED_FIELD, "状态", "数量"])
def test_invalidated_even_if_later_reverted(pair, field):
    desk, api = pair
    tickets = {"A":desk.confirm("A", VALUES)}
    old = api.table["rA"].copy()
    api.table["rA"][field] = "变更"
    assert desk.submit(tickets)["A"]["state"] == "stop"
    api.table["rA"] = old
    with pytest.raises(ValueError):
        desk.submit(tickets)
    assert not api.writes


def test_partial_only_retries_empty_and_readback_handles_rich_text(pair):
    desk, api = pair
    tickets = {k:desk.confirm(k, VALUES) for k in "AB"}
    api.partial = True
    outcome = desk.submit(tickets)
    assert [v["state"] for v in outcome.values()] == ["ok","retry"]
    assert "接口未确认" in outcome["A"]["detail"]
    api.table["rA"]["使用渠道"] = [{"text":"校园"},{"text":"论坛"}]
    assert all(v["state"]=="ok" for v in desk.submit(tickets).values())
    assert api.writes == ["rA","rB"]


@pytest.mark.parametrize("fault", ["timeout", "lost_read", "empty_ack", "429", "duplicate_ack", "absent"])
def test_uncertain_write_recheck_before_retry(pair, fault):
    desk, api = pair
    handle = api.handle
    tickets = {"A":desk.confirm("A", VALUES)}
    writes = []
    def handler(req):
        if req.url.path.endswith("/batch_update"):
            writes.append(1)
            if fault == "429":
                return httpx.Response(429, json={"code":99991400})
            result = handle(req)
            if fault == "timeout":
                raise httpx.ReadTimeout("lost")
            if fault in {"empty_ack","duplicate_ack"}:
                data = result.json()
                data["data"]["records"] *= 2 if fault=="duplicate_ack" else 0
                return httpx.Response(200,json=data)
            return result
        if req.url.path.endswith("/batch_get"):
            if fault == "lost_read" and api.writes:
                raise httpx.ReadTimeout("lost")
            if fault == "absent":
                return httpx.Response(200,json={"code":0,"data":{"records":[],"absent_record_ids":["rA"]}})
        return handle(req)
    api.handle = handler
    result = desk.submit(tickets)["A"]
    if fault == "absent":
        assert result["state"] == "stop" and not writes
        return
    assert len(writes)==1
    if fault in {"429","lost_read"}:
        assert result["state"]=="retry"
    else:
        assert result["state"]=="ok" and "接口未确认" in result["detail"]
    api.handle = handle
    assert desk.submit(tickets)["A"]["state"]=="ok"
    assert api.writes==["rA"]


@pytest.mark.parametrize("field", [*FIELD_LABELS.values(),"状态","缺失信息","追问话术",DESCRIPTION_FIELD])
def test_ack_without_actual_equality_is_not_success(pair,field):
    desk, api = pair
    handle = api.handle
    def handler(req):
        result = handle(req)
        if req.url.path.endswith("/batch_update"):
            api.table["rA"][field] = "错值"
        return result
    api.handle = handler
    result = desk.submit({"A":desk.confirm("A", VALUES)})["A"]
    assert result["state"]=="stop"
    assert field in result["detail"] or "原始需求" in result["detail"]
