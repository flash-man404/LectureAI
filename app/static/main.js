import { sound } from "./sound.js";
import { brain } from "./brain.js";
import { classroom } from "./classroom.js";
import { appearance } from "./appearance.js";
import { Capture, errors } from "./audio.js?v=1.2.0";
import { Transcript, stamp } from "./transcript.js";
import { Demo } from "./demo.js";
import { Notes } from "./notes.js";

const $ = (id) => document.getElementById(id);
let session,
  capture,
  testing = false,
  terms = "",
  retryTimer,
  pinned = "",
  selected = "";

const audio = sound(
  () => capture,
  () => devices($("replacement"), session ? pinned : selected),
  applyDevice,
  () => !!session?.demo,
);
const ai = brain((settings) => {
  if (!session || session.demo) return;
  if (
    settings.model === "gpt-4.1-mini" &&
    (session.notes.config.model !== settings.model || settings.key !== session.notes.config.key)
  )
    session.onlineFrom = session.transcript.next + (session.transcript.partial ? 1 : 0);
  session.notes.change(settings, elapsed());
  $("noteState").textContent = "";
});
const room = classroom(
  () => !!session,
  () => session?.notes.config.eco,
);
for (const button of document.querySelectorAll("[data-close]"))
  button.onclick = () => button.closest("dialog").close();
function applyDevice(id = session ? pinned : selected, changed) {
  if (!changed && id === (session ? pinned : selected)) return;
  const wasTesting = testing;
  stopCheck();
  pinned = selected = id;
  devices();
  if (session && !session.demo && !session.paused) {
    session.ready = false;
    session.failures = 0;
    session.transcript.gap(stamp(elapsed()) + " · Изменены настройки входа");
    session.notes.gap = session.gap = true;
    badge();
    connect();
  } else if (wasTesting) checkSpeech();
}

const style = appearance(() => {
  if (session?.transcript.auto) session.transcript.bottom();
});
const bars = Array.from({ length: 42 }, () => $("meter").appendChild(document.createElement("i")));

function level(value) {
  $("meter").setAttribute("aria-valuenow", Math.round(value * 100));
  bars.forEach((b, n) => b.classList.toggle("lit", n < 42 * value));
  $("levelLabel").textContent = testing ? (value > 0.1 ? "Есть сигнал" : "Ждём речь") : "Микрофон выключен";
}
async function devices(element = $("device"), requested = selected) {
  if (!navigator.mediaDevices) return;
  try {
    const list = (await navigator.mediaDevices.enumerateDevices()).filter(
      (d) => d.kind === "audioinput" && !["", "default", "communications"].includes(d.deviceId),
    );
    const options = list.map((d, i) => new Option(d.label || "Микрофон " + (i + 1), d.deviceId));
    if (requested && !list.some((d) => d.deviceId === requested))
      options.unshift(new Option("Выбранный микрофон недоступен", requested));
    if (!options.length) options.push(new Option("Системный микрофон", ""));
    element.replaceChildren(...options);
    if (requested) element.value = requested;
  } catch {
    warn("Не удалось получить список устройств.");
  }
}
function warn(msg = "") {
  $("setupWarning").textContent = msg;
  $("setupWarning").hidden = !msg;
}
function notice(msg = "", retry = false) {
  $("notice").hidden = !msg;
  $("notice").firstElementChild.textContent = msg;
  $("retry").hidden = $("switch").hidden = !retry;
}
function refinement(state) {
  const label = $("refineStatus");
  const hint = {
    loading: "Qwen загружается",
    ready: "Qwen3-ASR",
    checking: "Qwen уточняет…",
    slow: "Только Vosk · высокая нагрузка",
    off: "Только Vosk · Qwen недоступна",
  }[state];
  label.hidden = !hint;
  label.textContent = hint || "";
}
function disconnect() {
  refinement();
  clearTimeout(retryTimer);
  capture?.close();
  capture = null;
}
function checkUI(active) {
  testing = active;
  for (const id of ["device", "glossary", "refresh"]) $(id).disabled = active;
  $("test").lastElementChild.textContent = active ? "Остановить" : "Проверить речь";
  $("sample").hidden = !active;
  $("sample").textContent = active ? "Подключение микрофона…" : "";

  level(0);
}
function stopCheck() {
  disconnect();
  checkUI(false);
}
function checkSpeech() {
  if (testing) return stopCheck();
  warn();
  checkUI(true);
  let latest = 0;
  const c = (capture = new Capture({
    config: audio.config,
    active: audio.active,
    playing: audio.playing,
    time: () => Math.floor(performance.now()),
    level,
    pinned: (id) => {
      selected = id;
      devices();
    },
    ready: () => {
      $("sample").textContent = "Произнесите несколько слов…";
    },
    fragment: (f) => {
      if (f.text && f.id >= latest) {
        latest = f.id;
        $("sample").textContent = f.text;
      }
    },
    overload: () => warn("Обработка задерживается."),
    signal: (t) => {
      if (t) $("levelLabel").textContent = t;
    },
    error: (key) => {
      stopCheck();
      warn(errors[key]);
    },
  }));
  c.start(selected || $("device").value, crypto.randomUUID(), 1, terms);
}
function elapsed() {
  return Math.floor(session.offset + (session.started === null ? 0 : performance.now() - session.started));
}
function fragment(f) {
  if (session?.transcript.put(f) && f.final && !session.demo && f.text) {
    if (session.notes.config.model === "gpt-4.1-mini" && f.id < (session.onlineFrom || 1)) return;
    session.notes.push(f);
    session.notes.warmup();
  }
}
function section(value, phrases) {
  const item = document.createElement("details");
  const title = document.createElement("summary");
  title.textContent = stamp(value.ms) + "  ·  " + value.now;
  item.append(title);
  if (value.past.length) {
    const list = document.createElement("ul");
    for (const text of value.past) {
      const li = document.createElement("li");
      li.textContent = text;
      list.append(li);
    }
    item.append(list);
  }
  if (phrases?.length) {
    const sources = document.createElement("details"),
      label = document.createElement("summary");
    label.textContent = "Речь преподавателя за этот отрезок";
    sources.append(label);
    for (const f of phrases) {
      const row = document.createElement("p");
      row.textContent = stamp(f.ms) + "  ·  " + f.text;
      sources.append(row);
    }
    item.append(sources);
  }
  const chapters = $("chapters");
  if (chapters.firstChild && !$("outline").open) chapters.firstChild.open = false;
  item.open = !$("outline").open;
  chapters.prepend(item);
  if (chapters.childElementCount > 180) chapters.lastChild.remove();
  $("outlineStatus").textContent = "Последние разделы · по времени обновления. ИИ может ошибаться.";
}
$("expandNotes").onclick = () => $("outline").showModal();
function renderNote(value, phrases) {
  if (!value) {
    $("chapters").replaceChildren();
    $("outlineStatus").textContent = "Здесь появятся разделы конспекта по мере обновления.";
  } else if (phrases) section(value, phrases);
  $("topic").textContent = value && value.topic !== value.now ? value.topic : "";
  $("now").textContent = value?.now || "Ждём первые фразы…";
  $("past").replaceChildren();
  for (const text of value?.past || []) {
    const item = document.createElement("li");
    item.textContent = text.replace(/(\d) (В|А|Ом)(?![а-яёА-ЯЁ])/gu, "$1\u00a0$2");
    $("past").append(item);
  }
  $("asof").textContent = value ? "До " + stamp(value.ms) : "";
  $("asof").title = value ? "Учтена речь до " + stamp(value.ms) : "";
  $("summary").scrollTop = 0;
}
function connect() {
  clearTimeout(retryTimer);
  const s = session;
  if (!s || s.paused || s.demo) return;
  if (capture?.out && !capture.closed) {
    notice("Переподключаем распознавание. Колонки продолжают работать.");
    capture.link(s.id, s.transcript.next, terms);
    return;
  }
  disconnect();
  notice("Подключаем микрофон и распознаватель…");
  const c = (capture = new Capture({
    config: audio.config,
    active: audio.active,
    playing: audio.playing,
    time: elapsed,
    level: () => {},
    pinned: (id) => {
      pinned = selected = id;
    },
    ready: () => {
      notice();
      if (s.started === null) s.started = performance.now();
      s.ready = true;
      s.connectedAt = performance.now();
      s.gap = false;
      badge();
    },
    fragment,
    refiner: refinement,
    signal: (t) => {
      $("signal").textContent = t;
    },
    overload: () => s.notes.overload(elapsed()),
    error: (key) => {
      if (s !== session || s.paused) return;
      refinement();
      s.ready = false;
      $("signal").textContent = "";
      badge();
      if (s.started !== null && !s.gap) {
        s.transcript.gap(stamp(elapsed()) + " · Возможен пропуск речи");
        s.notes.gap = s.gap = true;
      }
      if (s.connectedAt && performance.now() - s.connectedAt > 10000) s.failures = 0;
      s.connectedAt = null;
      const auto =
        pinned &&
        ["input", "worker", "overload", "missing", "stalled", "link", "busy"].includes(key) &&
        s.failures < 4;
      notice(errors[key] + (auto ? " Повторное подключение…" : ""), true);
      if (auto) retryTimer = setTimeout(connect, 1000 * 2 ** s.failures++);
    },
  }));
  c.start(pinned, s.id, s.transcript.next, terms);
}
function badge() {
  const b = $("badge");
  b.className = session.paused ? "paused" : session.demo ? "demo" : "";
  b.classList.toggle("offline", !session.paused && !session.demo && !session.ready);
  b.textContent =
    (session.demo ? "Демо" : "") +
    (session.paused
      ? session.demo
        ? " · Пауза"
        : "Пауза"
      : session.demo
        ? ""
        : session.ready
          ? "В эфире"
          : "Нет эфира");
  $("toggle").lastElementChild.textContent = session.paused ? "Продолжить" : "Пауза";
  $("toggle")
    .querySelector("use")
    .setAttribute("href", session.paused ? "#play" : "#pause");
}
function tick() {
  const s = session;
  if (!s || s.paused) return;
  const ms = elapsed();
  if ($("clock").textContent !== stamp(ms)) $("clock").textContent = stamp(ms);
  if (s.demo)
    s.demo.tick(
      ms,
      (text, final, time) => fragment({ text, final, ms: time, id: s.transcript.next, sid: s.id }),
      (data) => {
        s.demoNote = data;
        if (s.notes.enabled) renderNote(data, []);
      },
    );
  else if (s.ready) s.notes.tick(ms);
}
function view(live) {
  document.body.classList.toggle("live", live);
  $("themes").hidden = $("setup").hidden = $("security").hidden = live;
  $("broadcast").hidden = !live;
  $("lesson").hidden = $("air").hidden = $("fullscreen").hidden = !live;
}
function start(demo, at = 0) {
  if (session) return;
  stopCheck();
  warn();
  view(true);
  $("liveSound").hidden = $("aiLive").hidden = demo;
  pinned = selected || $("device").value;
  const id = demo ? "demo" : crypto.randomUUID();
  session = {
    id,
    demo: demo ? new Demo() : null,
    transcript: new Transcript(id, terms, $("scroll"), $("follow")),
    notes: new Notes(
      id,
      renderNote,
      (msg) => {
        if ($("noteState").textContent !== msg) $("noteState").textContent = msg;
      },
      ai.get(),
      (text) => {
        $("now").textContent = text;
      },
    ),
    paused: false,
    started: demo ? performance.now() : null,
    offset: at,
    failures: 0,
  };
  renderNote(null);
  $("noteState").textContent = "";
  $("replay").hidden = !demo;
  $("end").lastElementChild.textContent = demo ? "Завершить демо" : "Завершить";
  $("finish").querySelector("h2").textContent = demo ? "Завершить демо?" : "Завершить лекцию?";
  $("finish").querySelector("p").textContent = demo
    ? "Вы вернётесь к экрану подготовки. Оформление сохранится."
    : "Субтитры и конспект будут удалены.";
  $("noteState").classList.toggle("example", demo);
  $("signal").textContent = "";
  noteUI(true);
  style.apply();
  badge();
  tick();
  session.timer = setInterval(tick, demo ? 150 : 250);
  if (!demo) connect();
}
function pause() {
  if (!session) return;
  const s = session;
  if (!s.paused) {
    s.offset = elapsed();
    s.started = null;
    s.paused = true;
    s.ready = false;
    disconnect();
    s.notes.stop();
    if (!s.demo) s.transcript.gap(stamp(s.offset) + " · Пауза");
    $("signal").textContent = "";
    notice();
  } else {
    s.paused = false;
    s.failures = 0;
    if (s.demo) s.started = performance.now();
    else connect();
  }
  badge();
}
function finish() {
  disconnect();
  if (!session) {
    checkUI(false);
    return;
  }
  clearInterval(session.timer);
  room.stop();
  if (!session.demo) session.notes.release();
  ai.reset();
  session.notes.clear();
  session.transcript.clear();
  session = null;
  pinned = "";
  renderNote(null);
  $("noteState").textContent = $("signal").textContent = "";
  $("clock").textContent = "00:00";
  notice();
  view(false);
  if (document.fullscreenElement) document.exitFullscreen().catch(() => {});
  devices();
}
function noteUI(enabled) {
  $("notes").hidden = !enabled;
  document.querySelector(".boards").classList.toggle("wide", !enabled);
  $("only").setAttribute("aria-pressed", String(!enabled));
}
function only() {
  const notes = session.notes;
  notes.toggle(!notes.enabled, elapsed());
  noteUI(notes.enabled);
  if (notes.enabled && session.demo) renderNote(session.demoNote);
  if (session.transcript.auto) session.transcript.bottom();
}
function replay() {
  if (!session?.demo) return;
  const s = session;
  s.transcript.clear();
  s.transcript = new Transcript(s.id, terms, $("scroll"), $("follow"));
  s.demo = new Demo();
  s.demoNote = null;
  renderNote(null);
  s.offset = 0;
  s.started = performance.now();
  s.paused = false;
  badge();
  tick();
}
async function full() {
  try {
    if (document.fullscreenElement) await document.exitFullscreen();
    else await document.documentElement.requestFullscreen();
  } catch {
    notice("Браузер заблокировал полный экран. Нажмите F11.");
  }
}
$("device").onchange = () => {
  selected = $("device").value;
  warn();
};
$("refresh").onclick = () => devices();
$("test").onclick = checkSpeech;
$("start").onclick = () => start(false);
$("demo").onclick = () => start(true);
$("glossary").onclick = () => {
  $("terms").value = terms;
  $("dictionary").showModal();
};
$("save").onclick = () => {
  terms = $("terms").value.split("\n").slice(0, 80).join("\n").trim();
  $("count").textContent = terms ? terms.split("\n").filter((t) => t.trim()).length : "";
  $("dictionary").close();
};
$("keys").onclick = () => $("hotkeys").showModal();
$("fullscreen").onclick = full;
$("toggle").onclick = pause;
$("only").onclick = only;
$("minus").onclick = () => style.zoom(-4);
$("plus").onclick = () => style.zoom(4);
$("end").onclick = () => $("finish").showModal();
$("confirm").onclick = finish;
$("retry").onclick = () => {
  session.failures = 0;
  connect();
};
$("switch").onclick = audio.open;
$("replay").onclick = replay;
window.addEventListener("pagehide", finish);
document.addEventListener("keydown", (event) => {
  if (document.querySelector("dialog[open]") || event.repeat || event.altKey || event.metaKey) return;
  if (event.key === "?") return $("hotkeys").showModal();
  if (event.code === "KeyO" && !event.ctrlKey) return $("settings").click();
  if (["Digit1", "Digit2", "Digit3"].includes(event.code) && !event.ctrlKey) {
    style.choose(["air", "cinema", "paper"][Number(event.code.at(-1)) - 1]);
    return;
  }
  if (!session) return;
  const actions = {
    Space: pause,
    KeyF: full,
    KeyC: only,
    KeyR: replay,
    Minus: () => style.zoom(-4),
    Equal: () => style.zoom(4),
    NumpadAdd: () => style.zoom(4),
    NumpadSubtract: () => style.zoom(-4),
    End: () => session.transcript.bottom(),
  };
  const fn = event.ctrlKey ? (event.code === "Enter" ? () => $("end").click() : null) : actions[event.code];
  if (fn) {
    event.preventDefault();
    fn();
  }
});
navigator.mediaDevices?.addEventListener("devicechange", () => devices());
devices();
fetch("/api/status")
  .then((r) => r.json())
  .then((data) => {
    audio.configure(data);
    if (data.version !== "1.2.0") {
      warn("Запущена другая версия сервера. Закройте её и запустите start.cmd в обновлённой папке.");
    } else if (!data.speech && !data.stream && !data.large && !session) warn(errors.model);
  })
  .catch(() => warn(errors.link));
