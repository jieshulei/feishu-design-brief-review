"""Optional browser check for the bundled two-run demonstration."""
import argparse
import csv
import os
import sys
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

from playwright.sync_api import sync_playwright


def check(page, url, width, screenshots):
    problems = []
    page.on("pageerror", lambda error: problems.append(str(error)))
    page.on("request", lambda request: problems.append(request.url)
            if request.url.startswith(("http:", "https:")) else None)
    page.goto(url)
    page.set_default_timeout(5000)
    public=page.locator("#restart").count()>0
    if public and width<=780:
        page.click("#toggleQueue")
    query = page.locator
    assert "DEMO-14" in query(".meta").inner_text()
    assert query("mark").inner_text() == "电商详情页"
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    if screenshots:
        page.screenshot(path=str(screenshots / f"desk-{width}.png"), full_page=True)
    page.click('[data-tab="有差异"]')
    assert query(".item").count() == 8
    page.click('[data-field="4"][data-run="1"]')
    assert query("#confirm").inner_text() == "确认待补充"
    page.click('[data-field="4"][data-run="0"]')
    page.click("#confirm")
    assert "1 / 20" in query("#progress").inner_text()
    page.click("#reset")
    assert "0 / 20" in query("#progress").inner_text()
    page.click('[data-tab="全部"]')
    page.fill("#search", "DEMO-02")
    page.fill("#f1", "0x12")
    assert query("#confirm").is_disabled()
    page.fill("#f1", "1080 × 1920")
    assert query("#confirm").inner_text() == "确认可排期"
    page.click("#confirm")
    page.fill("#search", "DEMO-07")
    assert "日期" in query(".quote").inner_text()
    page.fill("#f3", "2026-06-31")
    assert query("#confirm").is_disabled()
    page.fill("#f3", "2026-06-07")
    assert query("#confirm").is_disabled()
    page.click("#reset")
    page.click("#confirm")
    page.fill("#search", "DEMO-04")
    page.click('[data-field="4"][data-run="1"]')
    page.click("#confirm")
    page.fill("#f0", "=123")
    page.click("#confirm")
    page.fill("#f4", "未确认的草稿")
    page.click("#export")
    if public:
        assert "2/20" in query("#summary").input_value()
        page.click("#close")
        page.fill("#f4","App 消息中心")
        page.click("#confirm")
        page.click("#export")
    assert "3/20" in query("#summary").input_value()
    with TemporaryDirectory() as folder, page.expect_download() as download:
        page.click("#csv")
        result = Path(folder) / "review.csv"
        download.value.save_as(result)
        with result.open(encoding="utf-8-sig", newline="") as f:
            lines = list(csv.DictReader(f))
        assert len(lines) == 20
        assert lines[1]["尺寸"] == "1080x1920"
        assert lines[3]["使用渠道"] == "App 消息中心"
        assert lines[3]["物料类型"] == "'=123"
        assert lines[6]["当前状态"] == "需人工"
    page.click("#close")
    page.fill("#search", "missing-key")
    page.click("#clear")
    page.click("#pending")
    assert query(".item").count() == 17
    assert not problems, problems


def check_session(page, url, width, screenshots):
    errors = []
    page.on("pageerror", lambda err: errors.append(str(err)))
    page.on("request", lambda req: errors.append(req.url) if not req.url.startswith(url) else None)
    page.set_default_timeout(4000)
    page.goto(url)
    q = page.locator
    assert "DEMO-19" in q(".meta").inner_text()
    assert "数量" in q("#clues").inner_text() and q("#submit").is_disabled()
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    if screenshots:
        page.screenshot(path=str(screenshots / f"demo-{width}.png"), full_page=True)
    page.fill("#f2", "3")
    assert not q("#clues").inner_text()
    page.click("#confirm")
    page.wait_for_selector("#submit:enabled")
    assert q("#confirm").is_disabled()
    page.fill("#f2", "4")
    assert q("#submit").is_disabled()
    page.fill("#f2", "3")
    page.click("#confirm")
    page.wait_for_selector("#submit:enabled")
    page.fill("#search", "DEMO-02")
    assert "请补充尺寸" in q("#verdict").inner_text()
    page.click("#confirm")
    page.wait_for_selector('#submit:has-text("写入模拟表 · 2")')
    page.click("#submit")
    assert "数量 3" in q("#panel").inner_text()
    page.check("#partial")
    page.click("#send")
    page.wait_for_selector("#panel:has-text('仍空白')")
    assert "回读一致" in q("#panel").inner_text()
    if screenshots:
        page.screenshot(path=str(screenshots / f"retry-{width}.png"), full_page=True)
    page.click("#close")
    assert q("#submit").inner_text().endswith("1")
    page.click("#submit")
    page.click("#send")
    page.wait_for_selector("#panel:has-text('回读一致')")
    page.click("#close")
    assert q("#submit").is_disabled()
    assert q("#f2").is_disabled()
    assert "已核对写入 2 条" in q("#tip").inner_text()
    assert not errors, errors


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("file", type=Path, nargs="?")
    parser.add_argument("--demo", action="store_true")
    parser.add_argument("--channel", default="chrome")
    parser.add_argument("--screenshots", type=Path)
    args = parser.parse_args()
    with sync_playwright() as p:
        browser = p.chromium.launch(channel=args.channel, headless=True)
        for w, h in [(1440, 900), (390, 844)]:
            tab = browser.new_page(viewport={"width": w, "height": h}, offline=True)
            if args.demo:
                root = Path(__file__).resolve().parents[1]
                with subprocess.Popen([sys.executable, "-c",
                        "import main,webbrowser; webbrowser.open=lambda url:None; main.main(['--demo'])"],
                        cwd=root, stdout=subprocess.PIPE, encoding="utf8", env=dict(os.environ, PYTHONUTF8="1")) as proc:
                    try:
                        url = proc.stdout.readline().split()[1]
                        tab.context.set_offline(False)
                        tab.route("**/*", lambda route: route.continue_() if route.request.url.startswith(url) else route.abort())
                        check_session(tab, url, w, args.screenshots)
                    finally:
                        proc.terminate()
            else:
                check(tab, args.file.resolve().as_uri(), w, args.screenshots)
            tab.close()
            print(f"OK {w}x{h}")
        browser.close()
