"""Single-reviewer session. Only the server constructs updates from confirmed snapshots."""
import re
from secrets import token_urlsafe

from feishu_client import FeishuError, cell_text, submitted_date
from schema import (FIELD_LABELS, DESCRIPTION_FIELD, ID_FIELD, SUBMITTED_FIELD,
                    Extraction, Review)
from validate import parse_iso_date, normalize_deadline


def evidence(brief):
    """Literal clues for the reviewer, never automatic corrections."""
    text = brief.description
    hints = {}
    sizes = set(re.findall(r"([1-9]\d*)\s*[xX×*]\s*([1-9]\d*)", text))
    if sizes:
        hints[1] = "x".join(next(iter(sizes))) if len(sizes) == 1 else ""
    elif re.search(r"比例\s*\d+\s*[:：]\s*\d+", text):
        hints[1] = ""
    counts = re.findall(r"(?<!\d)([1-9]\d*)\s*张", text)
    if re.search(r"几张|\d+\s*[-~至到]\s*\d+\s*张", text):
        hints[2] = ""
    elif len(counts) == 1:
        hints[2] = counts[0]
    days = re.findall(r"\d{4}-\d\d-\d\d|\d{4}年\d{1,2}月\d{1,2}日|[本这下]周[一二三四五六日天]|今天|明天|后天", text)
    if re.search(r"(交稿日|交付日|截止日)(?:另定|待定|未定)", text):
        hints[3] = ""
    elif len(days) == 1:
        try:
            hints[3] = normalize_deadline(days[0], parse_iso_date(brief.submitted_on))
        except (ValueError, OverflowError):
            pass
    channels = set(re.findall(r"App\s*(?:首页|消息中心|推送)|电商(?:详情页|活动页)|公众号次条|邮件正文首屏|社群置顶消息", text))
    if len(channels) == 1:
        hints[4] = channels.pop()
    return hints


def reviewed(original, values):
    if not isinstance(values, list) or len(values) != 5 or not all(isinstance(v, str) for v in values):
        raise ValueError("需要五个文本框的内容")
    brief = original.brief
    submitted = parse_iso_date(brief.submitted_on)
    if not brief.description.strip():
        raise ValueError("原文为空")
    fields = dict(zip(FIELD_LABELS, (v.strip() or None for v in values)))
    qty = fields["quantity"]
    if qty:
        if not re.fullmatch(r"[1-9][0-9]{0,15}", qty) or int(qty) > 2**53-1:
            raise ValueError("数量无效")
        fields["quantity"] = int(qty)
    if fields["deadline"] and parse_iso_date(fields["deadline"]) < submitted:
        raise ValueError("截止日期早于提交日")
    missing = [k for k, v in fields.items() if v is None]
    ask = "请补充" + "、".join(FIELD_LABELS[k] for k in missing) + "。" if missing else ""
    result = Extraction(**fields, missing_fields=missing, follow_up=ask)
    status = "需补充" if missing else "可排期"
    if original.status == "需人工" and missing:
        status, ask = "需人工", original.follow_up
        if len(missing) == 5:
            return original
    return Review(brief, status, original.attempts, result, ask)


def actual(value):
    # Unknown cell shapes are conflicts, never treated as empty.
    if value is None or value == "" or value == []:
        return None
    if isinstance(value, list) and all(isinstance(x, dict) and isinstance(x.get("text"), str) for x in value):
        return "".join(x["text"] for x in value) or None
    return value


def compare(row, fields):
    b = row.brief
    if fields is None:
        return "记录缺失或不可读"
    if (cell_text(fields.get(ID_FIELD)) or b.record_id, cell_text(fields.get(DESCRIPTION_FIELD)),
            submitted_date(fields.get(SUBMITTED_FIELD))) != (b.brief_id, b.description, b.submitted_on):
        return "原始需求已变，请重新预审"
    target = row.update_record()["fields"]
    got = {key: actual(fields.get(key)) for key in target}
    if all(v is None for v in got.values()):
        return "空白"
    diff = [k for k, v in got.items() if isinstance(v, bool) or v != target[k]]
    if not diff:
        return "一致"
    def display(v):
        return "空" if v is None else str(v)[:120] if isinstance(v, (int, float, str)) else "格式异常"
    return "不一致 · " + "、".join(
        f"{k}（预期 {display(target[k])}，实读 {display(got[k])}）" for k in diff
    )


class Session:
    def __init__(self, results, client, size):
        self.rows = {r.brief.brief_id: r for r in results}
        if len(self.rows) != len(results) or len({r.brief.record_id for r in results}) != len(results):
            raise ValueError("需求编号或记录 ID 重复")
        self.client, self.size = client, size
        self.confirmed = {}
        self.closed = set()

    def confirm(self, key, values):
        if key in self.closed:
            raise ValueError("已结束")
        result = reviewed(self.rows[key], values)
        ticket = token_urlsafe(18)
        self.confirmed[key] = (ticket, result)
        return ticket

    def submit(self, tickets):
        if not isinstance(tickets, dict) or not tickets:
            raise ValueError("未确认")
        rows = []
        for key, ticket in tickets.items():
            if key not in self.confirmed or self.confirmed[key][0] != ticket:
                raise ValueError("确认已失效")
            rows.append(self.confirmed[key][1])
        outcomes = {}
        for start in range(0, len(rows), self.size):
            batch = rows[start:start + self.size]
            pending = self.check(batch, outcomes)
            if pending:
                failure = ""
                try:
                    list(self.client.batch_update([r.update_record() for r in pending], self.size))
                except FeishuError as error:
                    failure = str(error)
                self.check(pending, outcomes, after=True, failure=failure)
        return outcomes

    def check(self, rows, outcomes, after=False, failure=""):
        try:
            snapshot = self.client.batch_get([r.brief.record_id for r in rows])
        except FeishuError as error:
            for r in rows:
                outcomes[r.brief.brief_id] = {"state": "retry", "detail": f"读表失败，请重查 · {error}"}
            return []
        pending = []
        for r in rows:
            key = r.brief.brief_id
            verdict = compare(r, snapshot.get(r.brief.record_id))
            if verdict == "一致":
                state = "ok"
                detail = "回读一致" if after else "已一致，跳过写入"
                if failure:
                    detail += "（接口未确认）"
            elif verdict == "空白" and key not in self.closed:
                if not after:
                    pending.append(r)
                    continue
                state, detail = "retry", "回读仍空白，请重查后补写" + (" · "+failure if failure else "")
            else:
                state, detail = "stop", verdict + "，已停止"
            outcomes[key] = {"state": state, "detail": detail}
            if state != "retry":
                self.closed.add(key)
                # Invalidate conflicting approvals even if someone later restores the old source.
                if state == "stop":
                    self.confirmed.pop(key, None)
        return pending
