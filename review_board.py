"""Render one or two compatible offline runs, without loading .env or calling APIs."""
import argparse
import hashlib
import json
from pathlib import Path

from schema import FIELD_LABELS, STATUS_FIELD, FOLLOW_UP_FIELD, STATUSES

ROOT = Path(__file__).resolve().parent


def load_run(path, digest, inputs):
    obj = json.loads(path.read_bytes())
    if obj["mode"] != "offline" or obj.get("sample_sha256") != digest:
        raise ValueError("运行记录与样例指纹不一致，不能合并")
    rows = {}
    for item in obj["records"]:
        key = item["brief_id"]
        if key in rows or key not in inputs or item["submitted_on"] != inputs[key]["submitted_on"]:
            raise ValueError("需求编号重复、未知或提交日不符")
        fields = item["fields"]
        values = [fields[label] for label in FIELD_LABELS.values()]
        status = fields[STATUS_FIELD]
        if status not in STATUSES:
            raise ValueError("无效预审状态")
        # Keep a display allowlist. Never embed provider metadata or raw responses.
        rows[key] = dict(values=values, status=status, ask=fields[FOLLOW_UP_FIELD] or "",
                         errors=[str(s) for group in item["validation_errors"] for s in group],
                         attempts=item["attempts"])
    if rows.keys() != inputs.keys():
        raise ValueError("批次缺少需求")
    return {"name": obj["model"], "rows": rows}


def build(samples, first, second=None):
    raw = samples.read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    inputs = {}
    for item in json.loads(raw):
        if item.get("status") not in (None, ""):
            continue
        key = item["brief_id"]
        if not key.strip() or key in inputs:
            raise ValueError("需求编号为空或重复")
        inputs[key] = item
    if not inputs:
        raise ValueError("没有可复核的需求")
    runs = [load_run(p, digest, inputs) for p in (first, second) if p]
    rows = []
    for key, item in inputs.items():
        results = [run["rows"][key] for run in runs]
        rows.append(dict(id=key, text=item["description"], day=item["submitted_on"], runs=results))
    payload = dict(labels=list(FIELD_LABELS.values()), models=[r["name"] for r in runs],
                   rows=rows, digest=digest)
    source = ROOT / "board"
    template = (source / "index.html").read_text(encoding="utf-8")
    return (template.replace("/*STYLE*/", (source / "style.css").read_text(encoding="utf-8"))
            .replace("/*SCRIPT*/", (source / "review.js").read_text(encoding="utf-8"))
            .replace("/*DATA*/", json.dumps(payload, ensure_ascii=False).replace("<", r"\u003c")))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description="从原有离线预审 JSON 生成单文件复核台")
    cli.add_argument("first", type=Path)
    cli.add_argument("--compare", type=Path, help="同一批输入的另一次离线运行")
    cli.add_argument("--samples", type=Path, default=ROOT / "data/sample_briefs.json")
    cli.add_argument("-o", type=Path, required=True)
    args = cli.parse_args()
    if args.o.suffix.lower() != ".html":
        cli.error("输出须为 .html 文件")
    page = build(args.samples, args.first, args.compare)
    args.o.parent.mkdir(exist_ok=True, parents=True)
    with args.o.open("x", encoding="utf-8") as f:
        f.write(page)
    print(args.o)
