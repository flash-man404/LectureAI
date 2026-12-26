"""Simulate the presenter and a phone on this machine with the example lecture only."""

import shutil
import sys
import httpx
from playwright.sync_api import sync_playwright, expect
from scripts.measure import URL


def main():
    with sync_playwright() as pw:
        b = pw.chromium.launch(executable_path=shutil.which("chromium"))
        errors = []

        def observe(p):
            p.on("pageerror", lambda e: errors.append(str(e)))
            p.on(
                "console",
                lambda e: errors.append(e.text[:140])
                if e.type == "error"
                and "ERR_CONNECTION" not in e.text
                and "410 (Gone)" not in e.text
                else None,
            )
            p.set_default_timeout(6500)

        p = b.new_page(viewport={"width": 1366, "height": 768})
        observe(p)
        p.goto(URL)
        p.evaluate("window.time=0;performance.now=()=>window.time")
        p.click("#demo")
        p.evaluate("time=39500")
        p.click("#share")
        p.click("#openRoom")
        try:
            p.wait_for_selector("#qr canvas")
            link = p.input_value("#roomLink")
            url = link.split("#")[0]
            p.wait_for_timeout(450)
            p.screenshot(path="scratch/code110.png")
            with httpx.Client(base_url=url, trust_env=False) as client:
                assert "reader.js" in client.get("/").text
                assert client.get("/api/status").status_code == 404
                assert client.post("/api/release").status_code == 403
                contents = client.get("/frame")
                assert (
                    contents.status_code == 200
                    and "напряжение".encode() not in contents.content
                )
                assert (
                    client.get(
                        "/frame", headers={"Origin": "http://x.invalid"}
                    ).status_code
                    == 403
                )
            q = b.new_page(
                viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True
            )
            observe(q)
            # A local fixture transport for test environments without a browser LAN route.
            if "--fixture" in sys.argv:
                base = url

                def fetch_view(route):
                    from urllib.parse import urlsplit

                    local = urlsplit(route.request.url)
                    try:
                        r = httpx.get(
                            base
                            + local.path.lstrip("/")
                            + ("?" + local.query if local.query else ""),
                            trust_env=False,
                            timeout=10,
                        )
                        headers = {
                            k: v
                            for k, v in r.headers.items()
                            if k
                            in ["content-type", "x-revision", "content-security-policy"]
                        }
                        route.fulfill(
                            status=r.status_code, headers=headers, body=r.content
                        )
                    except httpx.HTTPError:
                        route.fulfill(status=410)

                q.route("http://127.0.0.1:8790/**", fetch_view)
                url = "http://127.0.0.1:8790/"
                link = url + "#" + link.split("#")[1]
            q.goto(link)
            expect(q.locator("#lines")).to_contain_text("напряжение вдвое")
            assert q.url == url
            q.screenshot(path="scratch/mobile110.png")
            q.click("#summary")
            expect(q.locator("#notes")).to_contain_text("Закон Ома")
            q.screenshot(path="scratch/mobile-notes110.png")
            q.click("#settings")
            q.uncheck("#eco")
            q.select_option("#theme", "paper")
            q.click("#done")
            q.click("#speech")
            q.click("#more")
            assert q.inner_text("#size") == "25 px"
            q.screenshot(path="scratch/mobile-paper110.png")
            p.click("#room [data-close]")
            p.evaluate("time=49000")
            expect(q.locator("#lines")).to_contain_text("Сопротивление оставим прежним")
            p.click("#toggle")
            expect(q.locator("#status")).to_contain_text("Пауза")
            p.click("#only")
            expect(q.locator("#summary")).to_be_disabled()
            assert not q.inner_text("#topic")
            assert q.evaluate(
                "Object.values(localStorage).every(s=>!s.includes('Ома'))"
            )
            p.click("#end")
            p.click("#confirm")
            expect(q.locator("#status")).to_contain_text("Нет эфира", timeout=17000)
            assert not q.inner_text("#lines")
            assert not errors, errors
            print(
                "PC -> encrypted snapshots -> handheld reader OK. No admin access, updates, pause, consent and teardown OK."
            )
        finally:
            if not p.is_closed():
                p.close()
            b.close()


if __name__ == "__main__":
    main()
