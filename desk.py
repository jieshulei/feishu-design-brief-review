"""Loopback-only review desk. The mock and Feishu modes share the submission path."""
import json
import secrets
import webbrowser
from http.server import BaseHTTPRequestHandler, HTTPServer

import httpx

from approval import Session, evidence
from feishu_client import FeishuClient
from review_board import render
from schema import FIELD_LABELS, ID_FIELD, DESCRIPTION_FIELD, SUBMITTED_FIELD


class Sandbox:
    def __init__(self, results):
        self.table = {r.brief.record_id: {
            ID_FIELD: r.brief.brief_id, DESCRIPTION_FIELD: r.brief.description,
            SUBMITTED_FIELD: r.brief.submitted_on,
        } for r in results}
        self.partial = False
        self.writes = []

    def handle(self, request):
        body = json.loads(request.content)
        if request.url.path.endswith("/batch_get"):
            records = [{"record_id": k, "fields": self.table[k]} for k in body["record_ids"] if k in self.table]
        elif request.url.path.endswith("/batch_update"):
            records = body["records"]
            if self.partial:
                records = records[:-1]
                self.partial = False
            for record in records:
                self.writes.append(record["record_id"])
                self.table[record["record_id"]].update(record["fields"])
        else:
            return httpx.Response(200, json={"code": 0, "tenant_access_token": "demo", "expire": 7200})
        return httpx.Response(200, json={"code": 0, "data": {"records": records}})


def make_server(results, client, size, model, sandbox=None):
    session = Session(results, client, size)
    secret = secrets.token_urlsafe(24)
    rows = []
    for r in results:
        fields = r.update_record()["fields"]
        rows.append(dict(id=r.brief.brief_id, text=r.brief.description, day=r.brief.submitted_on,
                         hints=evidence(r.brief), runs=[dict(status=r.status, ask=r.follow_up,
                         values=[fields[k] for k in FIELD_LABELS.values()], attempts=r.attempts,
                         errors=[e for group in r.errors for e in group])]))
    if sandbox:
        rows.sort(key=lambda row: not (row["runs"][0]["values"][2] and 2 in row["hints"]
                  and str(row["runs"][0]["values"][2]) != row["hints"][2]))
    page = render(dict(labels=list(FIELD_LABELS.values()), rows=rows, models=[model],
                       session=secret, demo=bool(sandbox), digest="")).encode()

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def reply(self, content, mime):
            self.send_response(200)
            self.send_header("Content-Type", mime+"; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Frame-Options", "DENY")
            self.send_header("Content-Length", str(len(content)))
            self.end_headers()
            self.wfile.write(content)

        def do_GET(self):
            if self.path != "/" or self.headers.get("Host") != address:
                return self.send_error(404)
            self.reply(page, "text/html")

        def do_POST(self):
            if (self.headers.get("Host") != address or self.headers.get("Origin") != "http://"+address
                    or self.headers.get("X-Desk") != secret):
                return self.send_error(403)
            try:
                length = int(self.headers["Content-Length"])
                if not 0 < length <= 200000:
                    raise ValueError()
                data = json.loads(self.rfile.read(length))
                if self.path == "/confirm":
                    answer = {"ticket": session.confirm(data["id"], data["values"])}
                elif self.path == "/revoke":
                    key = data["id"]
                    if key not in session.closed and session.confirmed.get(key, (None,))[0] == data["ticket"]:
                        session.confirmed.pop(key, None)
                    answer = {}
                elif self.path == "/submit":
                    if sandbox:
                        sandbox.partial = data.get("partial") is True
                    answer = session.submit(data["tickets"])
                else:
                    return self.send_error(404)
            except (ValueError, TypeError, KeyError):
                return self.send_error(400)
            self.reply(json.dumps(answer).encode(), "application/json")

    server = HTTPServer(("127.0.0.1", 0), Handler)
    address = f"127.0.0.1:{server.server_port}"
    return server


def serve(results, client, size, model, sandbox=None):
    with make_server(results, client, size, model, sandbox) as server:
        url = f"http://127.0.0.1:{server.server_port}/"
        print("本机模拟表" if sandbox else "联机复核 · 提交将写入飞书", url, "  Ctrl+C 结束", flush=True)
        webbrowser.open(url)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


def demo(results):
    sandbox = Sandbox(results)
    with httpx.Client(transport=httpx.MockTransport(sandbox.handle)) as http:
        client = FeishuClient(http, base_url="https://demo.invalid", app_id="demo",
                              app_secret="demo", app_token="demo", table_id="demo")
        serve(results, client, 100, "预录响应", sandbox)
