"""Model chooser and out-of-order review checks. Requires the local web server, no Internet."""

import shutil

from playwright.sync_api import sync_playwright, expect
from scripts.measure import URL


REVIEW = """async ()=>{
 const {Transcript}=await import('/transcript.js');
 const wrap=document.createElement('div');
 const lines=wrap.appendChild(document.createElement('div'));
 const t=new Transcript("lesson","",wrap,document.createElement('button'));
 t.auto=false;
 function put(id,text,flags={}){
   return t.put({sid:"lesson", id, text, final:false, ms:id*1000,...flags});
 }
 put(1,"поправправка");
 put(1,"поправправка",{review:true});
 put(2,"следующая");
 put(1,"Поправка.",{final:true});
 if(lines.children.length!==2 || lines.children[0].textContent!=="Поправка." ||
    t.next!==2 || t.partial.textContent!=="следующая") return false;
 if(put(1,"дубль",{final:true}) || put(2,"чужая",{sid:"old"}))return false;
 put(2,"следующая фраза",{review:true});
 t.gap("Пауза");
 if(put(2,"поздно",{final:true})||lines.querySelector(".reviewing") ||
    lines.children[1].textContent!=="следующая фраза") return false;
 put(3,"после паузы",{final:true});
 return t.next===4 && lines.lastChild.textContent==="после паузы";
}"""


def main():
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=shutil.which("chromium"))
        page = browser.new_page(viewport=dict(width=1366, height=768))
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        status = dict(
            version="1.2.0", speech=True, stream=True, large=False, qwen=False
        )
        page.route("**/api/status", lambda r: r.fulfill(json=status))
        requests = []

        def install(route):
            requests.append(route.request.headers.get("x-download"))
            assert route.request.url.endswith("model=qwen")
            status["qwen"] = True
            route.fulfill(body="12\n80\n100\ndone\n", content_type="text/plain")

        page.route("**/api/install-speech*", install)
        page.goto(URL)
        expect(page.locator("#speechLabel")).to_contain_text("0.56")
        assert page.evaluate(REVIEW)
        page.click("#speechSetup")
        page.select_option("#speechModel", "qwen")
        expect(page.locator("#speechDownload")).to_contain_text("987")
        expect(page.locator("#applySound")).to_be_disabled()
        assert not requests
        page.click("#speechDownload")
        expect(page.locator("#downloadInfo")).to_contain_text("Готово")
        page.click("#applySound")
        page.reload()
        expect(page.locator("#speechLabel")).to_contain_text("Qwen3-ASR")
        page.set_viewport_size(dict(width=360, height=740))
        page.click("#speechSetup")
        assert page.evaluate(
            "()=>{const p=document.querySelector('#sound .prefs-body');return p.scrollWidth<=p.clientWidth+1}"
        )
        page.select_option("#speechModel", "small")
        page.click("#applySound")
        page.reload()
        expect(page.locator("#speechLabel")).to_contain_text("0.22")
        assert requests == ["confirm"] and not errors, (requests, errors)
        print("Проверены выбор и сохранение модели, явное скачивание, порядок и пауза.")
        browser.close()


if __name__ == "__main__":
    main()
