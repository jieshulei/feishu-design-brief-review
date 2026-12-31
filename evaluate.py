"""Replay independent injected faults. Use the public, allowlisted model fields for comparison."""
import json

from approval import evidence
from review_board import ROOT
from schema import Brief, FIELD_LABELS
from validate import review_brief


def probes():
    cases = json.loads((ROOT / "data/probes.json").read_bytes())
    scores = []
    for key, text, values, corrections in cases:
        brief = Brief(key, key, text, "2026-06-08")
        fields = dict(zip(FIELD_LABELS, values, strict=True))
        missing = [k for k, v in fields.items() if v is None]
        reply = json.dumps(dict(fields, missing_fields=missing, follow_up="请补充" if missing else ""))
        result = review_brief(brief, lambda *_: reply)
        expected = fields | corrections
        status = expected.get("status", "需补充" if None in expected.values() else "可排期")
        errors = {i for i,k in enumerate(FIELD_LABELS) if fields[k] != expected[k]}
        warnings = {i for i,v in evidence(brief).items() if str(values[i] or "") != v} if result.extraction else set()
        scores.append(dict(id=key, errors=errors, warnings=warnings, blocked=result.status=="需人工",
                           wrong_status=result.status!=status, false_ready=result.status=="可排期" and result.status!=status,
                           omissions=sum(values[i] is None for i in errors),
                           inventions=sum(expected[k] is None and fields[k] is not None for k in FIELD_LABELS),
                           extra_asks=sum(expected[k] is not None for k in missing)))
    return scores


def history():
    from metrics import load_gold
    gold = load_gold(ROOT / "data/gold.json")
    replay = json.loads((ROOT / "data/model_replay.json").read_bytes())
    assert replay.keys() == gold.keys()
    for i in range(2):
        valid = [(pair[i], gold[key]) for key,pair in replay.items() if pair[i]["status"] != "需人工"]
        matches = {label: sum(r["values"][j] == getattr(g, k) for r,g in valid)
                   for j,(k,label) in enumerate(FIELD_LABELS.items())}
        print("首轮" if i == 0 else "复跑", matches, "状态",
              sum(pair[i]["status"] == gold[key].status for key,pair in replay.items()), "/", len(gold))
    for field in ("values", "status"):
        print(field, "两轮差异", [key for key,(a,b) in replay.items() if a[field]!=b[field]])


if __name__ == "__main__":
    results = probes()
    for r in results:
        print(r["id"],"差错字段",r["errors"],"提示字段",r["warnings"],"转人工",r["blocked"])
    for k in ("omissions","inventions","extra_asks","wrong_status","false_ready"):
        print(k,sum(r[k] for r in results))
    history()
