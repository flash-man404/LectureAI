"""Bundle the classroom and student screens for preview without a server or device access."""

import base64
import json
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT / "app" / "static"


def read(name):
    return (ASSETS / name).read_text(encoding="utf-8")


def data(path):
    file = ASSETS / path.lstrip("/")
    mime = "image/svg+xml" if file.suffix == ".svg" else "font/woff2"
    return "data:" + mime + ";base64," + base64.b64encode(file.read_bytes()).decode()


def body(name):
    return read(name + ".html").split("<body>")[1].split("</body>")[0]


def js(name):
    return read(name + ".js").replace("export ", "")


def main():
    mark = data("mark.svg")
    phone_html = (
        body("reader")
        .replace("/mark.svg", mark)
        .replace(
            '<span role="status"', '<button id="back">На ПК</button><span role="status"'
        )
    )
    phone_css = (
        read("reader.css")
        + """
    #back {margin-left:auto;font-size:14px;cursor:pointer}
    @media(min-width:851px){body{max-width:430px}header{display:flex}}
    @media(max-width:850px){#back{display:none}}
    """
    )
    phone = (
        js("reader").split("function end(msg)")[0]
        + """
    $("back").onclick=()=>switchView("desktop");
    let lesson=new Demo(),frame={lines:[],mode:"Демо",notes:null};
    const origin=performance.now()-39500;
    let timer;
    function step(){
      if(document.hidden)return;
      lesson.tick(performance.now()-origin,(text,final,at)=>{
        if(frame.lines.at(-1)?.[0]===stamp(at))frame.lines.pop();
        frame.lines.push([stamp(at),text]);
        if(frame.lines.length>13)frame.lines.shift();
      },note=>{frame.notes={...note,time:"До "+stamp(note.ms)}});
      show(frame);
      timer=setTimeout(step,options.eco?1200:280);
    }
    document.addEventListener("visibilitychange",()=>{clearTimeout(timer);step()});
    step();
    """
    )
    html = body("index")
    html = (
        html[: html.index('<main id="setup">')]
        + '<div class="art" hidden></div>'
        + html[html.index('<main id="lesson"') :]
    )
    html = (
        html[: html.index('<dialog id="dictionary">')]
        + html[html.index('<dialog id="hotkeys">') :]
    )
    html = (
        html[: html.index('<dialog id="finish">')]
        + html[html.index('<dialog id="outline"') :]
    )
    html = re.sub(
        r"<dt>(?:Отключить колонки|Завершить лекцию|Пунктир под словом)</dt>\s*<dd>.+?</dd>",
        "",
        html,
    )
    css = (
        read("style.css")
        + read("studio.css")
        + """
    #end{color:var(--ink);border-color:var(--rule)}
    #end:hover{background:var(--soft)}
    """
    )
    css = re.sub(r"url\((/fonts/[^)]+)\)", lambda m: "url(" + data(m[1]) + ")", css)
    source = js("main")
    desk = (
        js("appearance")
        + source[source.index("function section(") : source.index("function connect()")]
        + """
    document.body.classList.add("live");
    for(const id of ["air","fullscreen","lesson","replay"])$(id).hidden=false;
    $("security").hidden=true;
    $("end").innerHTML='<svg><use href="#phone"/></svg>На телефоне';
    $("end").setAttribute("aria-label","Показать экран телефона");
    $("end").onclick=()=>switchView("phone");
    $("badge").className="demo";
    $("badge").textContent="Демо";
    const style=appearance(()=>{if(board?.auto)board.bottom()});
    for(const button of document.querySelectorAll("[data-close]"))button.onclick=()=>button.closest("dialog").close();
    let lesson,offset,began,lastNote,paused=false;
    var board;
    function begin(at){
      board?.clear();renderNote(null);lastNote=null;
      board=new Transcript("demo","",$("scroll"),$("follow"));
      lesson=new Demo();
      offset=at;began=performance.now();
      if(paused)$("toggle").click();
      tick();
    }
    function tick(){
      if(paused||document.hidden)return;
      const ms=performance.now()-began+offset;
      $("clock").textContent=stamp(ms);
      lesson.tick(ms,(text,final,time)=>board.put({text,final,ms:time,sid:"demo",id:board.next}),
        note=>{lastNote=note;if(!$("notes").hidden)renderNote(note,[])});
    }
    $("toggle").onclick=()=>{
      if(paused)began=performance.now();
      else offset+=performance.now()-began;
      paused=!paused;
      $("badge").textContent=paused?"Демо · Пауза":"Демо";
      $("toggle").querySelector("use").setAttribute("href",paused?"#play":"#pause");
      $("toggle").lastElementChild.textContent=paused?"Продолжить":"Пауза";
    };
    $("only").onclick=()=>{
      const wide=$("notes").hidden=!$("notes").hidden;
      document.querySelector(".boards").classList.toggle("wide",wide);
      $("only").setAttribute("aria-pressed",wide);
      if(!wide&&lastNote)renderNote(lastNote);
      if(board.auto)board.bottom();
    };
    $("replay").onclick=()=>begin(0);
    $("keys").onclick=()=>$("hotkeys").showModal();
    $("fullscreen").onclick=async()=>{
      try{if(document.fullscreenElement)await document.exitFullscreen();
        else await document.documentElement.requestFullscreen()}
      catch{$("fullscreen").textContent="F11"}
    };
    $("minus").onclick=()=>style.zoom(-4);
    $("plus").onclick=()=>style.zoom(4);
    document.addEventListener("keydown",event=>{
      if(event.repeat||event.ctrlKey||event.metaKey||event.altKey||document.querySelector("dialog[open]"))return;
      const action={Space:"toggle",KeyF:"fullscreen",KeyR:"replay",KeyO:"settings",KeyC:"only",Equal:"plus",Minus:"minus",End:"follow"}[event.code];
      if(event.key==="?")$("keys").click();
      else if(action){event.preventDefault();$(action).click()}
      else if(["1","2","3"].includes(event.key))style.choose(["air","cinema","paper"][+event.key-1]);
    });
    begin(39500);
    setInterval(tick,180);
    """
    )

    def mount(template, styles, code):
        return (
            "document.body.innerHTML="
            + json.dumps(template, ensure_ascii=False)
            + ";\ndocument.querySelector('style').textContent="
            + json.dumps(styles, ensure_ascii=False)
            + ";\n"
            + code
        )

    code = (
        js("demo")
        + js("transcript")
        + """
    function switchView(mode){location.hash=mode;location.reload()}
    if(matchMedia("(max-width:850px)").matches || location.hash==="#phone"){
    """
        + mount(phone_html, phone_css, phone)
        + "\n}else{\n"
        + mount(html, css, desk)
        + "\n}"
    )
    licenses = "\n".join(read("fonts/" + f) for f in ("LICENSE", "Lora-OFL.txt"))
    page = (
        """<!doctype html><html lang="ru"><head><meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
    <meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; font-src data:; img-src data:; connect-src 'none'; base-uri 'none'">
    <title>Лекция ИИ · Демо 1.1</title><link rel="icon" href="ICON_URI"><style></style></head>
    <body><noscript>Откройте демо в браузере с JavaScript.</noscript><script>"""
        + code.replace("</script", "<\\/script")
        + '</script><script type="text/plain" id="font-licenses">'
        + licenses
        + "</script></body></html>"
    )
    page = page.replace("ICON_URI", mark)
    assert all(
        x not in page
        for x in ("getUserMedia", "WebSocket(", "fetch(", 'src="/', "url(/")
    )
    (ROOT / "LectureAI-1.1-Demo.html").write_text(page, encoding="utf-8")


if __name__ == "__main__":
    main()
