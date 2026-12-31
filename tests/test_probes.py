import json
import re

from evaluate import probes
from review_board import public_demo


def test_diagnostics_do_not_auto_approve():
    rows = {r["id"]:r for r in probes()}
    assert len(rows)==12
    assert rows["P07"]["blocked"]
    assert rows["P04"]["warnings"]=={3}
    assert rows["P12"]["warnings"]=={1}
    assert not rows["P09"]["warnings"]
    assert sum(r["false_ready"] for r in rows.values())==4
    assert sum(len(r["errors"] & r["warnings"]) for r in rows.values())==8
    assert rows["P06"]["inventions"] and not rows["P06"]["warnings"]



def test_public_page_has_no_service_adapter():
    page = public_demo()
    assert "connect-src 'none'" in page and 'fetch(' not in page
    assert "X-Desk" not in page and "/*DATA*/" not in page
    assert "重查与补写" in page


def test_public_samples_match_replay():
    payload = json.loads(re.search(r'id="batch">(.*?)</script>', public_demo()).group(1))
    assert payload["browser"] and "session" not in payload
    assert payload["digest"] == "4440e63e7faff77566fc89fedc801883321dac2c5463ebec1aba6a01beb5e91d"
    pairs = {r["id"]:r["runs"] for r in payload["rows"]}
    assert len(pairs)==20
    assert sum(a["values"]!=b["values"] for a,b in pairs.values())==8
    assert [k for k,(a,b) in pairs.items() if a["status"]!=b["status"]]==["DEMO-14"]
    assert [r["values"][4] for r in pairs["DEMO-04"]]==["App","App 消息中心"]


def test_checked_in_page_is_current():
    from review_board import ROOT
    assert (ROOT / "docs/brief-desk.html").read_text(encoding="utf8") == public_demo()
