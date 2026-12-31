"""Exercise only the bundled browser simulator, offline or at its public Pages URL."""
import argparse
import hashlib
from pathlib import Path

from playwright.sync_api import sync_playwright

URL = "https://jieshulei.github.io/feishu-design-brief-review/"
FILE = Path(__file__).resolve().parents[1] / "docs/brief-desk.html"


def check(page, live, width, folder):
    unexpected = []
    page.on("pageerror", lambda e: unexpected.append(str(e)))
    page.on("request", lambda r: unexpected.append(r.url) if r.resource_type != "document" else None)
    page.set_default_timeout(6000)
    q = page.locator
    click = page.click
    response = page.goto(URL if live else FILE.as_uri(), timeout=35000)
    if live:
        assert response.status == 200
        body = response.body().replace(b"\r\n", b"\n")
        assert body == FILE.read_bytes().replace(b"\r\n", b"\n"), hashlib.sha256(body).hexdigest()
    assert "浏览器模拟" in q(".transfer").inner_text()
    assert q("footer a").get_attribute("href") == "https://github.com/jieshulei/feishu-design-brief-review"
    assert q("#submit").is_disabled()
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    if folder:
        page.screenshot(path=str(folder / f"start-{width}.png"), full_page=True)
    click("#help")
    assert "两轮" in q("#panel").inner_text()
    click("#close")
    if width <= 780:
        click("#toggleQueue")
        assert q("#search").is_visible()
        click("#toggleQueue")
    assert "DEMO-14" in q(".meta").inner_text()
    click('[data-field="4"][data-run="1"]')
    assert "请补充使用渠道" in q("#verdict").inner_text()
    click('[data-field="4"][data-run="0"]')
    click("#confirm")
    assert q("#confirm").is_disabled()
    page.fill("#f2","0")
    assert q("#confirm").is_disabled() and q("#submit").is_disabled()
    assert "正整数" in q("#verdict").inner_text()
    page.fill("#f2","5")
    assert q("#submit").is_disabled()
    click("#confirm")
    click("#guide")
    assert "DEMO-04" in q(".meta").inner_text()
    click('[data-field="4"][data-run="1"]')
    assert q("#f4").input_value()=="App 消息中心"
    click("#confirm")
    click("#guide")
    assert "App 消息中心" in q("#panel").inner_text()
    page.select_option("#fault","partial")
    click("#send")
    assert q(".result.ok").count()==q(".result.retry").count()==1
    assert "DEMO-04" in q(".retry").inner_text()
    click(".result.ok summary")
    assert q(".ok tbody tr").count()==8 and not q(".ok tr.warn").count()
    assert page.evaluate("document.querySelector('dialog').scrollWidth <= document.querySelector('dialog').clientWidth")
    if folder:
        page.screenshot(path=str(folder / f"partial-{width}.png"))
    click("#retry")
    assert "DEMO-04" in q("#panel").inner_text() and "DEMO-14" not in q("#panel").inner_text()
    click("#send")
    assert "回读一致" in q(".ok").inner_text() and "已写入 1 次" in q(".ok summary").inner_text()
    click("#close")
    assert q("#submit").is_disabled() and q("#f4").is_disabled()
    assert q(".choice:enabled").count()==0 and "已核对写入 2 条" in q("#tip").inner_text()
    for fault, expected in [("stale","旧确认失效"),("timeout","无需重发"),("mismatch","回读不一致")]:
        click("#restart")
        with page.expect_navigation():
            click("#restartYes")
        assert "0 / 20" in q("#progress").inner_text()
        click("#confirm")
        click("#submit")
        page.select_option("#fault",fault)
        click("#send")
        assert expected in q("#panel").inner_text(), (fault,q("#panel").inner_text())
        if fault=="mismatch":
            assert q(".result tr.warn").inner_text().split()==["数量","5","6"]
        click("#close")
        assert q("#submit").is_disabled()
    assert not unexpected, unexpected
    print("PASS", width, "online" if live else "offline", "review / retry / stale / timeout / mismatch / reset")


if __name__ == "__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--live",action="store_true")
    parser.add_argument("--screenshots",type=Path)
    args=parser.parse_args()
    with sync_playwright() as p:
        browser=p.chromium.launch(channel="chrome",headless=True)
        for width,height in [(1440,900),(390,844)]:
            page=browser.new_page(viewport={"width":width,"height":height},offline=not args.live,
                                  is_mobile=width<500,has_touch=width<500)
            check(page,args.live,width,args.screenshots)
            page.close()
        browser.close()
