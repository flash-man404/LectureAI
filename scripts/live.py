"""Attended real-time microphone run. The operator starts capture inside the app."""

import argparse
import json
import math
import time
from playwright.sync_api import sync_playwright, expect
from scripts.measure import URL, memory

MONITOR = """() => {
  const box=document.getElementById("lines");
  window.stats={marks:[],shown:[],gaps:0};
  const started=performance.now();
  addEventListener("keydown",event=>{
    if(event.code==="KeyB"&&!event.repeat) stats.marks.push(performance.now()-started);
  });
  const observer=new MutationObserver(entries=>{
    for(const entry of entries) for(const node of entry.addedNodes) {
      if(node.className==="gap") {stats.gaps++;continue;}
      if(node.nodeName!=="P"||node.className==="hint") continue;
      requestAnimationFrame(()=>requestAnimationFrame(()=>{
        const bounds=node.getBoundingClientRect();
        const viewport=box.parentNode.getBoundingClientRect();
        if(node.isConnected && bounds.top<viewport.bottom && bounds.bottom>viewport.top)
          stats.shown.push(performance.now()-started);
      }));
    }
  });
  observer.observe(box,{childList:true});
}"""


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--channel", choices=["chrome", "msedge", "chromium"], default="msedge")
    parser.add_argument("--minutes", type=float, default=90)
    parser.add_argument("--only", action="store_true")
    args = parser.parse_args()
    with sync_playwright() as pw:
        browser = pw.chromium.launch(
            channel=args.channel if args.channel != "chromium" else None, headless=False
        )
        page = browser.new_page(no_viewport=True)
        page.goto(URL)
        print(
            "Проверьте вход и нажмите «Начать лекцию». В начале каждой контрольной фразы нажимайте B.",
            flush=True,
        )
        expect(page.locator("#badge")).to_have_text("В эфире", timeout=600000)
        if args.only and page.get_attribute("#only", "aria-pressed") == "false":
            page.click("#only")
        page.evaluate(MONITOR)
        start = time.monotonic()
        rss = []
        while time.monotonic() - start < args.minutes * 60 and page.is_visible("#lesson"):
            rss.append(memory())
            page.wait_for_timeout(1000)
        duration = time.monotonic() - start
        stats = page.evaluate("window.stats")
        if page.is_visible("#lesson"):
            page.evaluate("document.getElementById('end').click()")
            page.evaluate("document.getElementById('confirm').click()")
        browser.close()
    marks = stats["marks"]
    delays = []
    for onset, until in zip(marks, marks[1:] + [duration * 1000]):
        seen = next((x for x in stats["shown"] if onset <= x < until), None)
        if seen is not None:
            delays.append((seen - onset) / 1000)
    print(
        json.dumps(
            dict(
                seconds=round(duration),
                marked=len(marks),
                seen=len(delays),
                within2=sum(t <= 2 for t in delays),
                gaps=stats["gaps"],
                p95_seen=round(sorted(delays)[math.ceil(0.95 * len(delays)) - 1], 3)
                if delays
                else None,
                peak_rss_MiB=list(map(max, zip(*rss))),
            ),
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main()
