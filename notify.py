import base64
import hmac
import time
from collections.abc import Mapping

import httpx

from schema import STATUSES


class NotifyError(RuntimeError):
    pass


def summary_text(counts: Mapping[str, int]) -> str:
    return "设计需求单 AI 预审｜" + "、".join(f"{counts.get(status, 0)} 条{status}" for status in STATUSES)


def webhook_payload(counts: Mapping[str, int], secret: str = "") -> dict:
    payload = {"msg_type": "text", "content": {"text": summary_text(counts)}}
    if secret:
        timestamp = str(int(time.time()))
        key = f"{timestamp}\n{secret}".encode("utf-8")
        signature = base64.b64encode(hmac.digest(key, b"", "sha256")).decode("ascii")
        payload.update({"timestamp": timestamp, "sign": signature})
    return payload


def send_summary(http: httpx.Client, url: str, payload: dict) -> None:
    try:
        response = http.post(url, json=payload)
    except httpx.RequestError as error:
        raise NotifyError(f"飞书群通知请求失败（{type(error).__name__}）") from None
    if not response.is_success:
        raise NotifyError(f"飞书群通知请求失败（HTTP {response.status_code}）")
    try:
        data = response.json()
    except ValueError:
        raise NotifyError("飞书群通知响应不是 JSON") from None
    code = data.get("code", data.get("StatusCode")) if isinstance(data, dict) else None
    if type(code) is not int or code != 0:
        code_text = code if type(code) is int else "未知"
        raise NotifyError(f"飞书群通知未确认送达（code {code_text}）")
