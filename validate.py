import json
import re
from collections.abc import Callable
from datetime import date, timedelta

from pydantic import ValidationError

from schema import Brief, Extraction, Review


def parse_iso_date(value: str) -> date:
    if not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
        raise ValueError("日期格式必须为 YYYY-MM-DD")
    try:
        return date.fromisoformat(value)
    except ValueError:
        raise ValueError("日期不是有效的日历日期") from None


def normalize_deadline(value: str, submitted: date) -> str:
    value = value.strip()
    relative_days = {"今天": 0, "明天": 1, "后天": 2}
    if value in relative_days:
        return (submitted + timedelta(days=relative_days[value])).isoformat()
    week = re.fullmatch(r"(本|这|下)周([一二三四五六日天])", value)
    if week:
        offset = 7 if week[1] == "下" else 0
        weekday = "一二三四五六日".index(week[2].replace("天", "日"))
        return (submitted + timedelta(days=offset + weekday - submitted.weekday())).isoformat()
    calendar = re.fullmatch(r"([0-9]{4})年([0-9]{1,2})月([0-9]{1,2})日", value)
    if calendar:
        year, month, day = map(int, calendar.groups())
        value = f"{year:04d}-{month:02d}-{day:02d}"
    return parse_iso_date(value).isoformat()


def validate_output(raw: str, submitted: date) -> Extraction:
    try:
        payload = json.loads(raw)
    except ValueError:
        raise ValueError("返回内容必须是可解析的 JSON 对象") from None
    if not isinstance(payload, dict):
        raise ValueError("返回内容必须是 JSON 对象")
    if isinstance(payload.get("deadline"), str):
        try:
            deadline = normalize_deadline(payload["deadline"], submitted)
        except (ValueError, OverflowError) as error:
            raise ValueError(f"deadline: {error}") from None
        if date.fromisoformat(deadline) < submitted:
            raise ValueError("deadline: 截止日期不能早于提交日")
        payload["deadline"] = deadline
    return Extraction.model_validate(payload)


def review_brief(brief: Brief, extract: Callable[[Brief, list[str]], str]) -> Review:
    try:
        submitted = parse_iso_date(brief.submitted_on)
    except ValueError as error:
        return Review(brief, "需人工", 0, None, "请先核对并补录提交日。", [[f"提交日: {error}"]])
    if not brief.description.strip():
        return Review(brief, "需人工", 0, None, "请先补录需求描述。", [["需求描述为空"]])

    history = []
    feedback: list[str] = []
    for attempt in (1, 2):
        raw = extract(brief, feedback)
        try:
            extraction = validate_output(raw, submitted)
        except ValidationError as error:
            feedback = [
                f"{'.'.join(map(str, issue['loc'])) or '整体'}: {issue['msg']}"
                for issue in error.errors(include_url=False, include_context=False, include_input=False)
            ]
        except ValueError as error:
            feedback = [str(error)]
        else:
            status = "需补充" if extraction.missing_fields else "可排期"
            return Review(brief, status, attempt, extraction, extraction.follow_up, history)
        history.append(feedback)
    return Review(brief, "需人工", 2, None, "请人工核对原始需求，确认后再排期。", history)
