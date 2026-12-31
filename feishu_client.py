import time
from collections.abc import Iterator
from datetime import datetime, timedelta, timezone
from urllib.parse import quote

import httpx

from schema import Brief, DESCRIPTION_FIELD, ID_FIELD, STATUS_FIELD, SUBMITTED_FIELD


REJECTED_TOKEN = {99991663, 99991665, 99991677}
RATE_LIMITED = {99991400, 1254290}


class FeishuError(RuntimeError):
    pass


def cell_text(value: object) -> str:
    if isinstance(value, str):
        return value.strip()
    if isinstance(value, list):
        return "".join(
            item["text"] for item in value
            if isinstance(item, dict) and isinstance(item.get("text"), str)
        ).strip()
    return ""


def submitted_date(value: object) -> str:
    # Feishu auto-detects dates when importing CSV and returns milliseconds since epoch.
    if type(value) is int:
        try:
            china_time = timezone(timedelta(hours=8))
            return datetime.fromtimestamp(value / 1000, tz=china_time).date().isoformat()
        except (OSError, OverflowError, ValueError):
            return ""
    return cell_text(value)


class FeishuClient:
    def __init__(
        self, http: httpx.Client, *, base_url: str, app_id: str, app_secret: str,
        app_token: str, table_id: str, rate_retries: int = 3,
    ):
        self.http = http
        self.base_url = base_url.rstrip("/")
        self.auth_body = {"app_id": app_id, "app_secret": app_secret}
        self.records_path = (
            f"/open-apis/bitable/v1/apps/{quote(app_token, safe='')}/"
            f"tables/{quote(table_id, safe='')}/records"
        )
        self.rate_retries = rate_retries
        self.token = ""
        self.refresh_at = 0.0

    def _token(self) -> str:
        if not self.token or time.monotonic() >= self.refresh_at:
            started = time.monotonic()
            data = self._post(
                "/open-apis/auth/v3/tenant_access_token/internal", self.auth_body, auth=False,
            )
            token, ttl = data.get("tenant_access_token"), data.get("expire")
            if not isinstance(token, str) or not token or type(ttl) is not int or ttl <= 0:
                raise FeishuError("飞书鉴权响应缺少有效的 tenant_access_token 或 expire")
            self.token = token
            self.refresh_at = started + ttl - min(60, ttl / 10)
        return self.token

    def _post(self, path: str, body: dict, *, params: dict | None = None, auth: bool = True) -> dict:
        retries = 0
        refreshed = False
        operation = path.rsplit("/", 1)[-1]
        while True:
            headers = {"Authorization": f"Bearer {self._token()}"} if auth else {}
            try:
                response = self.http.post(f"{self.base_url}{path}", json=body, params=params, headers=headers)
            except httpx.RequestError as error:
                raise FeishuError(f"飞书 {operation} 请求失败（{type(error).__name__}）") from None

            try:
                payload = response.json()
            except ValueError:
                payload = None
            raw_code = payload.get("code") if isinstance(payload, dict) else None
            code = raw_code if type(raw_code) is int else None
            if operation != "batch_update" and auth and not refreshed and (response.status_code == 401 or code in REJECTED_TOKEN):
                self.token = ""
                refreshed = True
                continue
            if operation != "batch_update" and (response.status_code == 429 or code in RATE_LIMITED) and retries < self.rate_retries:
                after = response.headers.get("Retry-After", "")
                retry_delay = int(after) if after.isascii() and after.isdecimal() and len(after) <= 6 else 0
                if retry_delay > 60:
                    raise FeishuError(f"飞书 {operation} 限流，请等待 {retry_delay} 秒再运行")
                time.sleep(max(2 ** retries, retry_delay))
                retries += 1
                continue
            if response.is_success and code == 0:
                return payload
            code_text = code if type(code) is int else "未知"
            raise FeishuError(f"飞书 {operation} 失败（HTTP {response.status_code}，code {code_text}）")

    def pending_briefs(self, page_size: int) -> Iterator[Brief]:
        body = {
            "field_names": [ID_FIELD, DESCRIPTION_FIELD, SUBMITTED_FIELD, STATUS_FIELD],
            "filter": {
                "conjunction": "and",
                "conditions": [{"field_name": STATUS_FIELD, "operator": "isEmpty", "value": []}],
            },
        }
        params = {"page_size": page_size}
        seen_tokens: set[str] = set()
        seen_records: set[str] = set()
        while True:
            result = self._post(f"{self.records_path}/search", body, params=params)
            page = result.get("data")
            if not isinstance(page, dict) or type(page.get("has_more")) is not bool:
                raise FeishuError("飞书查询响应缺少分页信息")
            items = page.get("items")
            if items is None:
                items = []
            if not isinstance(items, list):
                raise FeishuError("飞书查询响应的 items 格式错误")
            for item in items:
                record_id = item.get("record_id") if isinstance(item, dict) else None
                if not isinstance(record_id, str) or not record_id or record_id in seen_records:
                    raise FeishuError("飞书分页返回了无效或重复的 record_id")
                seen_records.add(record_id)
                fields = item.get("fields", {})
                if not isinstance(fields, dict):
                    raise FeishuError("飞书记录的 fields 格式错误")
                if fields.get(STATUS_FIELD) not in (None, "", []):
                    continue
                yield Brief(
                    record_id, cell_text(fields.get(ID_FIELD)) or record_id,
                    cell_text(fields.get(DESCRIPTION_FIELD)), submitted_date(fields.get(SUBMITTED_FIELD)),
                )
            if not page["has_more"]:
                return
            token = page.get("page_token")
            if not isinstance(token, str) or not token or token in seen_tokens:
                raise FeishuError("飞书还有下一页，但未返回新的 page_token")
            seen_tokens.add(token)
            params = {"page_size": page_size, "page_token": token}

    def batch_get(self, ids: list[str]) -> dict[str, dict]:
        data = self._post(f"{self.records_path}/batch_get", {"record_ids": ids}).get("data")
        records = data.get("records") if isinstance(data, dict) else None
        if not isinstance(records, list):
            raise FeishuError("飞书回读缺少记录列表")
        result = {}
        for record in records:
            key = record.get("record_id") if isinstance(record, dict) else None
            if key not in ids or key in result or not isinstance(record.get("fields"), dict):
                raise FeishuError("回读记录重复、未知或字段无效")
            result[key] = record["fields"]
        return result

    def batch_update(self, records: list[dict], batch_size: int) -> Iterator[int]:
        for start in range(0, len(records), batch_size):
            batch = records[start:start + batch_size]
            payload = self._post(f"{self.records_path}/batch_update", {"records": batch})
            data = payload.get("data")
            acknowledged = data.get("records") if isinstance(data, dict) else None
            if not isinstance(acknowledged, list) or len(acknowledged) != len(batch) or {row.get("record_id") for row in acknowledged if isinstance(row, dict)} != {
                row["record_id"] for row in batch
            }:
                raise FeishuError("飞书未确认整批记录已更新，请核对表格后再运行")
            yield len(batch)
