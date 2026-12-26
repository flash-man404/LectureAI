"""Browser regression and accelerated simulation. Start run.py --no-browser first."""

import argparse
import shutil
from playwright.sync_api import sync_playwright, expect

from scripts.measure import URL, INJECT

SIMULATION = """async ()=>{
 const {Demo}=await import('/demo.js');
 const {Transcript}=await import('/transcript.js');
 const {Notes}=await import('/notes.js');
 const sid="simulation", demo=new Demo();
 const wrap=document.createElement("div");
 wrap.innerHTML="<div></div>";
 document.body.append(wrap);
 const board=new Transcript(sid,"",wrap,document.createElement("button"));
 board.auto=false;
 const notes=new Notes(sid,()=>{},()=>{});
 let repeated=0, summaries=0, finals=0;
 for(let ms=0;ms<5400000;ms+=100){
   demo.tick(ms,(text,final)=>{
     const f={sid,ms,id:board.next,text,final};
     board.put(f);
     if(final){
       notes.push(f);
       if(board.put(f)) repeated++;
       finals++;
     }
   },()=>summaries++);
 }
 const size=wrap.firstChild.children.length;
 const pending=notes.pending.length;
 board.clear();wrap.remove();notes.clear();
 return {finals,summaries,repeated,size,pending};
}"""

STALE = """async ()=>{
 const {Notes}=await import('/notes.js');
 const oldFetch=window.fetch;
 let done,painted=false;
 window.fetch=()=>new Promise(resolve=>{done=resolve;});
 const s=new Notes("old",()=>{painted=true;},()=>{});
 s.push({id:1,text:"Фраза",ms:1});
 const request=s.update(30000);
 s.clear();
 const next=new Notes("new",()=>{},()=>{});
 done({ok:true,json:async()=>({sid:"old",last:1,summary:{}})});
 await request;
 window.fetch=oldFetch;
 return !painted && !next.previous && s.pending.length===0;
}"""


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--channel", choices=["chrome", "msedge"])
    parser.add_argument("--screens", action="store_true")
    args = parser.parse_args()
    with sync_playwright() as pw:
        browser = pw.chromium.launch(
            channel=args.channel, executable_path=None if args.channel else shutil.which("chromium")
        )
        page = browser.new_page(viewport={"width": 1366, "height": 768})
        errors = []
        page.on("pageerror", lambda e: errors.append(type(e).__name__))
        page.goto(URL)
        page.evaluate("""() => {navigator.mediaDevices.getUserMedia=async()=>{
            throw new DOMException('Denied','NotAllowedError')}}""")
        page.click("#test")
        expect(page.locator("#setupWarning")).to_contain_text("Нет доступа")
        page.click("#start")
        expect(page.locator("#notice")).to_contain_text("Нет доступа")
        assert "Демо" not in page.inner_text("#badge")
        page.click("#end")
        page.click("#confirm")
        page.click("#demo")
        page.keyboard.press("Space")
        expect(page.locator("#badge")).to_contain_text("Пауза")
        page.keyboard.press("Space")
        page.keyboard.press("c")
        expect(page.locator("#notes")).to_be_hidden()
        page.keyboard.press("c")
        page.keyboard.press("f")
        page.wait_for_timeout(300)
        assert page.evaluate("!!document.fullscreenElement")
        page.keyboard.press("f")
        page.wait_for_timeout(300)
        # Drive the real demo clock forward without waiting for the entire sample.
        page.evaluate("""()=>{const initial=performance.now.bind(performance);window.advance=0;
          performance.now=()=>initial()+advance}""")
        for _ in range(13):
            page.evaluate("advance+=3400")
            page.wait_for_timeout(130)
        for width, height in [(1366, 768), (1920, 1080), (3840, 2160)]:
            page.set_viewport_size(dict(width=width, height=height))
            page.wait_for_timeout(300)
            metrics = page.evaluate("""()=> {
             const q=s=>document.querySelector(s), b=q('#scroll'), a=q('#summary');
             return [getComputedStyle(q('#lines')).fontSize, document.body.scrollWidth<=innerWidth,
                     q('footer').getBoundingClientRect().bottom<=innerHeight+1,
                     a.scrollHeight-a.clientHeight,b.scrollHeight-b.clientHeight];
            }""")
            assert metrics[1] and metrics[2] and metrics[3] < 5, metrics
            if width == 1920:
                assert metrics[0] == "48px"
            if args.screens:
                page.screenshot(path=f"scratch/screen{width}.png")
            print(width, height, metrics)
        page.locator("#scroll").evaluate("el=>el.scrollTop=0")
        expect(page.locator("#follow")).to_be_visible(timeout=2000)
        page.click("#follow")
        expect(page.locator("#follow")).to_be_hidden()
        page.keyboard.press("Control+Enter")
        page.click("#confirm")
        assert not page.inner_text("#lines")
        assert page.evaluate(STALE)
        result = page.evaluate(SIMULATION)
        assert (
            result["finals"] == 1038  # 51 full cycles + 18 phrases in the new demo
            and result["repeated"] == 0
            and result["size"] <= 240
            and result["pending"] == 80
        )
        print("90 мин, шаг 100 мс", result, flush=True)
        page.close()
        page = browser.new_page()
        page.on("pageerror", lambda e: errors.append(type(e).__name__))
        page.add_init_script("(" + INJECT + ")()")
        page.add_init_script("""window.WebSocket = class extends WebSocket {
          constructor(...args){super(...args);window.link=this;}
        }""")
        page.goto(URL)
        assert not page.evaluate("!!window.output")
        page.click("#start")
        badge = page.locator("#badge")
        expect(badge).to_have_text("В эфире", timeout=30000)
        expect(page.locator("#signal")).to_have_text("Тишина", timeout=7500)
        page.evaluate("window.link.close()")
        expect(page.locator("#lines .gap")).to_have_count(1)
        expect(badge).to_have_text("В эфире", timeout=10000)
        page.click("#toggle")
        assert page.evaluate("output.stream.getAudioTracks()[0].readyState") == "ended"
        page.click("#toggle")
        expect(badge).to_have_text("В эфире", timeout=10000)
        page.evaluate("output.stream.getAudioTracks()[0].stop()")
        expect(page.locator("#notice")).to_contain_text("Потерян", timeout=2500)
        page.click("#retry")
        expect(badge).to_have_text("В эфире", timeout=10000)
        page.click("#end")
        page.click("#confirm")
        assert page.evaluate("output.stream.getAudioTracks()[0].readyState") == "ended"
        assert not errors, errors
        print("Проверки браузера пройдены")
        browser.close()


if __name__ == "__main__":
    main()
