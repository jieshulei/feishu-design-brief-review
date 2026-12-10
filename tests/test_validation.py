import json
from datetime import date

import pytest
from pydantic import ValidationError

from schema import Brief, Extraction
from validate import normalize_deadline, review_brief, validate_output


SUBMITTED = date(2026, 6, 8)
VALID = {
    "material_type": "启动页", "size": "1080x1920", "quantity": 1,
    "deadline": "2026-06-08", "channel": "App", "missing_fields": [], "follow_up": "",
}
BRIEF = Brief("rec-demo", "DEMO-01", "交付一张启动页。", SUBMITTED.isoformat())


@pytest.mark.parametrize(("raw", "submitted", "expected"), [
    ("下周五", SUBMITTED, "2026-06-19"),
    ("本周日", SUBMITTED, "2026-06-14"),
    ("这周天", SUBMITTED, "2026-06-14"),
    ("2028年2月29日", SUBMITTED, "2028-02-29"),
    ("明天", date(2026, 12, 31), "2027-01-01"),
    ("后天", SUBMITTED, "2026-06-10"),
    ("今天", SUBMITTED, "2026-06-08"),
])
def test_normalize_deadline(raw, submitted, expected):
    assert normalize_deadline(raw, submitted) == expected
    assert validate_output(json.dumps(VALID | {"deadline": raw}), submitted).deadline == expected


@pytest.mark.parametrize("raw", ["2026-06-07", "2026-06-31", "2026-6-8", "本周一"])
def test_invalid_date_or_date_before_submission(raw):
    with pytest.raises(ValueError, match="deadline"):
        validate_output(json.dumps(VALID | {"deadline": raw}), date(2026, 6, 9))


@pytest.mark.parametrize("changes", [
    {"size": "1080 × 1920 px"}, {"size": "0x1920"}, {"size": "1080x1920\nother"},
    {"quantity": "1"}, {"quantity": 0}, {"quantity": True}, {"quantity": 1.5},
    {"material_type": " "}, {"extra_field": "x"}, {"channel": None},
    {"channel": None, "missing_fields": ["channel"]},
    {"channel": None, "missing_fields": ["channel", "channel"], "follow_up": "用在哪？"},
    {"follow_up": "需要补充"},
])
def test_schema_rejects_invalid_or_inconsistent_fields(changes):
    with pytest.raises(ValidationError):
        Extraction.model_validate(VALID | changes)


def test_schema_requires_every_key():
    incomplete = {name: value for name, value in VALID.items() if name != "size"}
    with pytest.raises(ValidationError, match="Field required"):
        Extraction.model_validate(incomplete)


def test_valid_missing_fields_request_follow_up():
    payload = VALID | {"size": None, "missing_fields": ["size"], "follow_up": "请确认像素宽高。"}
    result = review_brief(BRIEF, lambda *_: json.dumps(payload))
    assert result.status == "需补充"
    assert result.attempts == 1
    assert result.update_record()["fields"]["缺失信息"] == "尺寸"
    assert result.update_record()["fields"]["尺寸"] is None


@pytest.mark.parametrize("recover", [True, False])
def test_one_retry_and_feedback(recover):
    calls = []

    def extract(brief, feedback):
        calls.append(feedback)
        return json.dumps(VALID if feedback and recover else VALID | {"size": "竖版"})

    result = review_brief(BRIEF, extract)
    assert calls[0] == []
    assert "size" in calls[1][0]
    assert len(calls) == result.attempts == 2
    assert result.status == ("可排期" if recover else "需人工")
    assert len(result.errors) == (1 if recover else 2)
    assert (result.extraction is not None) == recover


def test_bad_submission_date_does_not_call_model():
    def fail(*_):
        pytest.fail("无提交日时不应调用模型")

    result = review_brief(Brief("r1", "D1", "正文", ""), fail)
    assert result.status == "需人工"
    assert result.attempts == 0
