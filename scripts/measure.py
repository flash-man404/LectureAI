"""Play a labeled WAV in real time through the UI, including AudioWorklet. No transcript logs."""

import argparse
import base64
import io
import json
import re
import math
from pathlib import Path
import shutil
import subprocess
import sys
import time
import wave
import psutil
from playwright.sync_api import sync_playwright, expect

URL = "http://127.0.0.1:8765/"
TARGETS = [
    "градусов",
    "датчик",
    "поправка",
    "не меняем",
    "ошибка",
    "обратную связь",
    "регулятор",
    "температура",
    "график",
    "время",
    "теме",
    "пружина",
    "пружины",
    "сила",
    "жёсткость",
    "графиком",
]

# Synthesize an input stream inside the browser. Actual app audio processing is unchanged.
INJECT = """() => {
  const ctx = new AudioContext({sampleRate:48000});
  window.audio = ctx;
  navigator.mediaDevices.getUserMedia = async () => {
    await ctx.resume();
    const out = ctx.createMediaStreamDestination();
    window.output = out;
    const t = out.stream.getAudioTracks()[0];
    const original = t.getSettings.bind(t);
    t.getSettings = () => ({...original(),deviceId:'wav'});
    return out.stream;
  };
  navigator.mediaDevices.enumerateDevices = async () =>
    [{deviceId:'wav', label:'WAV',kind:'audioinput'}];
}"""
PLAY = """async ([b64,total])=>{
  const buf=await audio.decodeAudioData(Uint8Array.from(atob(b64),c=>c.charCodeAt(0)).buffer);
  const el=document.querySelector('#lines');
  window.changes=[]; window.gaps=0; window.finals=0;
  let previous=null;
  new MutationObserver(list=>{
    const p=el.lastElementChild;
    if(!p||p.matches('.gap,.hint')) return;
    if(p===previous) return;
    previous=p;
    requestAnimationFrame(()=>requestAnimationFrame(()=>{
      if(p.isConnected && p.getBoundingClientRect().top<innerHeight)
        changes.push(performance.now()-startTime);
    }));
  }).observe(el,{childList:true});
  new MutationObserver(list=>{
    for(const entry of list) {
      for(const node of entry.addedNodes) if(node.className==='gap') gaps++;
      if(entry.type==='attributes'&&entry.target.className==='') finals++;
    }
  }).observe(el,{childList:true,subtree:true,attributes:true,attributeFilter:['class']});
  const source=audio.createBufferSource();
  source.buffer=buf; source.loop=true;
  source.connect(output);
  window.startTime=performance.now()+500;
  source.start(audio.currentTime+.5,0,total);
}"""


def wav_data(args):
    if args.fixture:
        exe = Path(args.piper)
        p = subprocess.run(
            [exe, Path(__file__).with_name("fixture.py"), args.fixture],
            capture_output=True,
            check=True,
        )
        return p.stdout, [
            (float(t), word)
            for t, word in zip(p.stderr.decode().splitlines(), TARGETS, strict=True)
        ]
    wav = Path(args.wav).read_bytes()
    labels = (
        json.loads(Path(args.labels).read_text(encoding="utf-8")) if args.labels else []
    )
    return wav, labels


def memory():
    groups = [0, 0, 0]
    for p in psutil.process_iter(["cmdline", "name", "memory_info"]):
        try:
            cmd = " ".join(p.info["cmdline"] or [])
            name = p.info["name"].lower()
            m = p.info["memory_info"].rss
            if "python" in name and ("app.worker" in cmd or "run.py" in cmd):
                groups[0] += m
            elif "ollama" in name or "llama-server" in name:
                groups[1] += m
            elif "chrom" in name or "msedge" in name:
                groups[2] += m
        except (psutil.Error, AttributeError):
            continue
    return [round(x / 2**20) for x in groups]


def measure(browser, data, marks, duration, ai, speech):
    page = browser.new_page(viewport={"width": 1920, "height": 1080})
    page.add_init_script("(" + INJECT + ")()")
    reviewed = 0

    def on_packet(data):
        nonlocal reviewed
        if isinstance(data, str):
            for f in json.loads(data).get("fragments", []):
                if f.get("source") == "qwen":
                    reviewed += 1

    page.on("websocket", lambda socket: socket.on("framereceived", on_packet))
    page.goto(URL)
    if speech:
        page.click("#speechSetup")
        page.select_option("#speechModel", speech)
        expect(page.locator("#applySound")).to_be_enabled()
        page.click("#applySound")
    page.click("#start")
    expect(page.locator("#badge")).to_have_text("В эфире", timeout=35000)
    if not ai:
        page.click("#only")
    notes = []
    warm = []

    def on_response(r):
        if r.url.endswith("/api/warm"):
            warm.append(r.status)
        if r.url.endswith("/api/notes"):
            notes.append(r.status)

    page.on("response", on_response)
    page.evaluate(PLAY, [base64.b64encode(data).decode(), duration])
    end = time.monotonic() + duration + (6 if speech == "qwen" else 2)
    rss = []
    while time.monotonic() < end:
        page.wait_for_timeout(500)
        rss.append(memory())
    # Give a summary already in flight a chance to finish.
    if ai and "Обновление" in page.inner_text("#noteState"):
        expect(page.locator("#noteState")).not_to_contain_text(
            "Обновление", timeout=30000
        )
    changes, gaps, finals, words, updated = page.evaluate("""() => [changes,gaps,finals,
      [...document.querySelectorAll('#lines p:not(.partial,.reviewing,.gap,.hint)')].map(e=>e.textContent),
      document.getElementById('asof').textContent]""")
    page.click("#end")
    page.click("#confirm")
    page.close()
    delays = []
    for i, (onset, _) in enumerate(marks):
        stop = marks[i + 1][0] if i + 1 < len(marks) else duration + 1
        matches = [t / 1000 - onset for t in changes if onset <= t / 1000 < stop]
        if matches:
            delays.append(min(matches))

    # Count missing exact target phrases for one pass, without exporting lecture text.
    def fold(s):
        return s.casefold().replace("ё", "е")

    misses = sum(
        not re.search(r"(?<!\w)" + re.escape(fold(token)) + r"(?!\w)", fold(word))
        for (_, token), word in zip(marks, words)
    )
    print(
        json.dumps(
            dict(
                ai=ai,
                speech=speech or "default",
                qwen_accepted=reviewed,
                seconds=round(duration, 2),
                marked=len(marks),
                seen=len(delays),
                within2=sum(t <= 2 for t in delays),
                p95_seen=round(sorted(delays)[math.ceil(len(delays) * 0.95) - 1], 3)
                if delays
                else None,
                missing_targets=misses
                if len(marks) == len(words) and finals <= 240
                else None,
                finals=finals,
                gaps=gaps,
                warm_http=warm,
                notes_http=notes,
                last_summary=updated,
                peak_rss_MiB=list(map(max, zip(*rss))),
                end_rss_MiB=rss[-1],
            ),
            ensure_ascii=False,
        ),
        flush=True,
    )


def main():
    parser = argparse.ArgumentParser()
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--wav")
    group.add_argument("--fixture", help="Путь к ru_RU-irina-medium.onnx")
    parser.add_argument("--piper", default=sys.executable)
    parser.add_argument("--labels")
    parser.add_argument("--minutes", type=float)
    parser.add_argument("--mode", choices=["both", "on", "off"], default="both")
    parser.add_argument("--speech", choices=["small", "large", "stream", "qwen"])
    parser.add_argument("--channel", choices=["chrome", "msedge"])
    args = parser.parse_args()
    data, labels = wav_data(args)
    with wave.open(io.BytesIO(data)) as w:
        length = w.getnframes() / w.getframerate()
    duration = args.minutes * 60 if args.minutes else length
    marks = [
        (t + i * length, word)
        for i in range(math.ceil(duration / length))
        for t, word in labels
        if t + i * length < duration
    ]
    with sync_playwright() as pw:
        browser = pw.chromium.launch(
            channel=args.channel,
            executable_path=None if args.channel else shutil.which("chromium"),
        )
        for mode in [False, True] if args.mode == "both" else [args.mode == "on"]:
            measure(browser, data, marks, duration, mode, args.speech)
        browser.close()


if __name__ == "__main__":
    main()
