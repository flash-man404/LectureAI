"""New controls, Web Audio routing and the energy saving path. No physical microphone or speaker."""

from playwright.sync_api import sync_playwright, expect
from scripts.measure import URL, INJECT
import shutil

# Tap the actual output path at the last node without sending any sound to a device.
TAP = """()=>{
 const original=AudioNode.prototype.connect;
 window.outputTap=null;
 AudioNode.prototype.connect=function(destination,...args){
    if(destination===this.context.destination){
       const sink=this.context.createMediaStreamDestination();
       window.outputTap=this;
       const meter=this.context.createAnalyser();
       original.call(this,meter);original.call(meter,sink);
       window.peak=()=>{const v=new Float32Array(meter.fftSize);meter.getFloatTimeDomainData(v);return Math.max(...v)};
       return destination;
    }
    return original.call(this,destination,...args)
 };
 const old=navigator.mediaDevices.getUserMedia;
 navigator.mediaDevices.enumerateDevices=async()=>[{deviceId:'wav',kind:'audioinput',label:'Петличка'},{deviceId:'other',kind:'audioinput',label:'Внешний микрофон'}];
 navigator.mediaDevices.getUserMedia=async (opts)=>{
    const stream=await old(opts);
    const track=stream.getAudioTracks()[0];
    const value=opts.audio.deviceId?.exact||'wav';
    track.getSettings=()=>({deviceId:value});
    const osc=audio.createOscillator(),quiet=audio.createGain();quiet.gain.value=.04;
    osc.connect(quiet);quiet.connect(output);osc.start();return stream
 };
 window.WebSocket=class extends WebSocket{constructor(...a){super(...a);window.link=this}};
}"""

CHECK_FAILOVER = """async ()=>{
 const {Notes,cloud,standard}=await import("/notes.js");
 const actual=fetch,calls=[];
 const notes=new Notes("test",()=>{},()=>{});
 notes.push({id:1,ms:1000,text:"local-only"});
 notes.change({...standard(),model:cloud,key:"fake-example-for-tests"},1500);
 notes.push({id:2,ms:2000,text:"after-consent"});
 window.fetch=async (url,init)=>{
   const data=JSON.parse(init.body);calls.push([data.model,data.phrases[0].text,!!init.headers["X-Lecture-Key"]]);
   if(data.model===cloud)return {ok:false,status:503};
   return actual(url,init);
 };
 try{
   await notes.update(3000);
   return [calls,notes.previous?.now.text,notes.message];
 }finally{window.fetch=actual;notes.clear()}
}"""


def main():
    with sync_playwright() as pw:
        b = pw.chromium.launch(executable_path=shutil.which("chromium"))
        errors = []
        sent = []
        p = b.new_page(viewport=dict(width=1366, height=768))
        p.set_default_timeout(6500)
        p.on("pageerror", lambda e: errors.append(str(e)))
        p.on(
            "request",
            lambda req: sent.append(req.url) if not req.url.startswith(URL) else None,
        )
        p.add_init_script("(" + INJECT + ")();(" + TAP + ")()")
        p.goto(URL)
        calls, now, msg = p.evaluate(CHECK_FAILOVER)
        assert (
            len(calls) == 2
            and calls[0][1:] == ["after-consent", True]
            and calls[1] == ["extract", "after-consent", False]
        )
        assert now == "after-consent" and "ПК" in msg
        p.click("#aiSetup")
        p.select_option("#channel", "online")
        p.click("#applyAI")
        expect(p.locator("#brainAlert")).to_contain_text("ключ")
        p.select_option("#channel", "eco")
        p.click("#applyAI")
        expect(p.locator("#aiLabel")).to_contain_text("Ключевые")
        p.click("#settings")
        for k, v in [("spacing", 20), ("tracking", 5), ("noteLeading", 155)]:
            p.locator("#" + k).evaluate(
                "(e,v)=>{e.value=v;e.dispatchEvent(new Event('input'))}", v
            )
        p.click("#saveLooks")
        p.reload()
        expect(p.locator("#aiLabel")).to_contain_text("Ключевые")
        assert (
            p.evaluate("document.documentElement.style.getPropertyValue('--tracking')")
            == "0.05em"
        )
        p.click("#start")
        badge = p.locator("#badge")
        expect(badge).to_have_text("В эфире", timeout=35000)
        assert p.evaluate("outputTap===null")
        p.click("#liveSound")
        p.click("#speakerToggle")
        expect(p.locator("#killSound")).to_be_visible()
        p.wait_for_timeout(450)
        v1 = p.evaluate("peak()")
        p.locator("#volume").evaluate(
            "el=>{el.value=55;el.dispatchEvent(new Event('input'))}"
        )
        p.wait_for_timeout(450)
        assert 0.0002 < v1 < p.evaluate("peak()") / 2
        p.click("#doneSound")
        p.evaluate("link.close()")
        expect(p.locator("#lines .gap")).to_have_count(1)
        expect(badge).to_have_text("В эфире", timeout=20000)
        assert p.evaluate("peak()>0.0002")
        p.keyboard.press("m")
        p.wait_for_timeout(250)
        assert p.evaluate("peak()===0")
        p.click("#liveSound")
        p.click("#speakerToggle")
        p.click("#sInput")
        p.select_option("#replacement", "other")
        p.click("#applySound")
        expect(badge).to_have_text("В эфире", timeout=30000)
        assert (
            p.evaluate("output.stream.getAudioTracks()[0].getSettings().deviceId")
            == "other"
        )
        assert p.is_hidden("#killSound")
        p.click("#liveSound")
        p.click("#speakerToggle")
        p.click("#doneSound")
        p.click("#toggle")
        assert p.is_hidden("#killSound")
        assert p.evaluate("output.stream.getTracks()[0].readyState") == "ended"
        p.click("#end")
        p.click("#confirm")
        assert not errors and not sent, (errors, sent)
        print(
            "Real WebAudio graph: muted startup, rising output, socket fault, mute, device switch, pause OK. Local privacy, cloud consent and recovery OK.",
            flush=True,
        )
        b.close()


if __name__ == "__main__":
    main()
