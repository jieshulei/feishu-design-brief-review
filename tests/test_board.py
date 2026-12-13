import hashlib
import json

import pytest

from review_board import build
from schema import FIELD_LABELS


@pytest.fixture
def inputs(tmp_path):
    path = tmp_path / "sample.json"
    path.write_text(json.dumps([dict(brief_id="X", submitted_on="2026-06-08",
                                     description="</script><img src=x onerror=alert()>")]), encoding="utf8")
    fields = {label: None for label in FIELD_LABELS.values()}
    fields.update({"状态": "需人工", "追问话术": None})
    row = dict(brief_id="X", submitted_on="2026-06-08", record_id="private-id",
               fields=fields, validation_errors=[], attempts=2)
    return path, dict(mode="offline", model="mock",
                      sample_sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
                      records=[row])


def save(path, data):
    target = path.with_name("run.json")
    target.write_text(json.dumps(data), encoding="utf8")
    return target


def test_single_run_is_safe_and_self_contained(inputs):
    path, data = inputs
    page = build(path, save(path, data))
    assert "private-id" not in page and "<img" not in page
    assert r"\u003c/script>" in page
    assert "/*DATA*/" not in page and "/*STYLE*/" not in page and "/*SCRIPT*/" not in page


@pytest.mark.parametrize("case", ["hash", "duplicate", "unknown", "missing", "online", "submitted"])
def test_rejects_incompatible_inputs(inputs, case):
    path, data = inputs
    row = data["records"][0]
    if case == "hash":
        data["sample_sha256"] = "different"
    elif case == "duplicate":
        data["records"].append(row)
    elif case == "unknown":
        row["brief_id"] = "other"
    elif case == "missing":
        data["records"].clear()
    elif case == "online":
        data["mode"] = "online"
    else:
        row["submitted_on"] = "2026-05-01"
    with pytest.raises(ValueError):
        build(path, save(path, data))
