"""Verify both layouts of the embedded test lecture with network access disabled."""

import shutil
from pathlib import Path
from playwright.sync_api import sync_playwright, expect

ROOT = Path(__file__).resolve().parents[1]


def main():
    with sync_playwright() as pw:
        b = pw.chromium.launch(executable_path=shutil.which("chromium"))
        errors = []
        url = "http://127.0.0.1:8809/demo"
        for width, height in [(1366, 768), (390, 844), (320, 620), (1024, 760)]:
            page = b.new_page(viewport={"width": width, "height": height})
            page.set_default_timeout(3200)
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.on(
                "console",
                lambda e: errors.append(e.text[:140]) if e.type == "error" else None,
            )
            page.on(
                "request",
                lambda r: errors.append(r.url[:100])
                if r.url.startswith("http") and r.url.split("#")[0] != url
                else None,
            )
            page.context.set_offline(True)
            page.route(
                url,
                lambda r: r.fulfill(
                    path=ROOT / "LectureAI-1.1-Demo.html",
                    content_type="text/html; charset=utf-8",
                ),
            )
            page.goto(url)
            page.wait_for_timeout(300)
            assert not errors, errors
            expect(page.locator("#lines")).to_contain_text("увеличить напряжение")
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth+1")
            if width > 850:
                page.click("#toggle")
                expect(page.locator("#badge")).to_contain_text("Пауза")
                page.click('[data-pick="paper"]', strict=False)
                page.click("#settings")
                page.click("#saveLooks")
                page.click("#only")
                expect(page.locator("#notes")).to_be_hidden()
                page.click("#replay")
                page.click("#end")
                page.wait_for_selector("#stream")
            page.click("#summary")
            expect(page.locator("#topic")).to_have_text("Закон Ома для участка цепи")
            page.click("#settings")
            page.select_option("#theme", "paper")
            page.click("#done")
            page.click("#speech")
            page.click("#more")
            expect(page.locator("#size")).to_have_text("25 px")
            if width > 850:
                page.click("#back")
                page.wait_for_selector("#lesson")
            assert not errors, errors
            print(width, height, "OK")
            page.close()
        b.close()


if __name__ == "__main__":
    main()
