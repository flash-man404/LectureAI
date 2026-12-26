"use strict";
const $ = (id) => document.getElementById(id);
const settingsKey = "lectureAI.reader.v1";
let options = { theme: "cinema", size: 23, leading: 140, tracking: 0, eco: true, bold: false };
try {
  const opt = JSON.parse(localStorage.getItem(settingsKey) || "{}");
  if (["cinema", "paper", "air"].includes(opt.theme)) options.theme = opt.theme;
  for (const [k, min, max] of [
    ["size", 17, 45],
    ["leading", 115, 185],
    ["tracking", 0, 14],
  ]) {
    if (Number.isInteger(opt[k]) && opt[k] >= min && opt[k] <= max) options[k] = opt[k];
  }
  for (const k of ["bold", "eco"]) if (typeof opt[k] === "boolean") options[k] = opt[k];
} catch {}
let following = true,
  revision = -1,
  delay,
  request,
  key,
  fails = 0,
  stopped = false,
  latest;
const stream = $("stream"),
  lines = $("lines");
function bottom() {
  following = true;
  $("follow").hidden = true;
  stream.scrollTop = stream.scrollHeight;
  trim();
}
function trim() {
  const top = stream.getBoundingClientRect().top;
  let cut = 0;
  for (const row of lines.children) {
    const box = row.getBoundingClientRect();
    if (box.bottom <= top) continue;
    if (box.top < top - 1) {
      const range = document.createRange();
      range.selectNodeContents(row);
      for (const r of range.getClientRects()) {
        if (r.top < top - 1 && r.bottom > top - 2) cut = Math.max(cut, Math.ceil(r.bottom - top + 2));
      }
    }
    break;
  }
  stream.style.clipPath = cut ? "inset(" + cut + "px 0 0)" : "";
}
stream.onscroll = () => {
  if (stopped || stream.hidden) return;
  const wasFollowing = following;
  following = stream.scrollHeight - stream.clientHeight - stream.scrollTop < 7;
  if (following && !wasFollowing && latest) show(latest);
  if (following) trim();
  else stream.style.clipPath = "";
  $("follow").hidden = following || stream.hidden;
};
function apply() {
  const root = document.documentElement;
  root.dataset.theme = options.theme;
  root.style.setProperty("--size", options.size + "px");
  root.style.setProperty("--weight", options.bold ? 660 : 460);
  root.style.setProperty("--tracking", options.tracking / 100 + "em");
  root.style.setProperty("--leading", options.leading / 100);
  $("size").textContent = options.size + " px";
  $("less").disabled = options.size === 17;
  $("more").disabled = options.size === 45;
  if (following && !stream.hidden) bottom();
  try {
    localStorage.setItem(settingsKey, JSON.stringify(options));
  } catch {}
}
for (const k of ["theme", "leading", "tracking", "bold", "eco"]) {
  const el = $(k),
    check = el.type === "checkbox";
  if (check) el.checked = options[k];
  else el.value = options[k];
  el.oninput = () => {
    options[k] = check ? el.checked : k === "theme" ? el.value : +el.value;
    apply();
  };
}
$("less").onclick = () => {
  options.size = Math.max(17, options.size - 2);
  apply();
};
$("more").onclick = () => {
  options.size = Math.min(45, options.size + 2);
  apply();
};
$("settings").onclick = () => $("prefs").showModal();
$("done").onclick = () => $("prefs").close();
function mode(showNotes) {
  stream.hidden = showNotes;
  $("notes").hidden = !showNotes;
  $("speech").setAttribute("aria-pressed", !showNotes);
  $("summary").setAttribute("aria-pressed", showNotes);
  $("follow").hidden = showNotes || following;
  if (!showNotes && following) bottom();
}
$("speech").onclick = () => mode(false);
$("summary").onclick = () => mode(true);
window.addEventListener("resize", () => {
  if (following && !stream.hidden) bottom();
});
apply();
function show(frame) {
  $("status").textContent = frame.mode;
  $("warn").hidden = !frame.warning;
  $("warn").textContent = frame.warning;
  // Freeze while reading an earlier line, then catch up with the latest snapshot on demand.
  latest = frame;
  if (following) {
    for (let i = 0; i < frame.lines.length; i++) {
      let row = lines.children[i];
      if (!row) {
        row = document.createElement("p");
        row.append(document.createElement("time"), document.createTextNode(""));
        lines.append(row);
      }
      const [t, value] = frame.lines[i];
      if (row.lastChild.data !== value || row.firstChild.textContent !== t) {
        row.lastChild.data = value;
        row.firstChild.textContent = t;
        row.firstChild.hidden = !t;
      }
    }
    while (lines.children.length > frame.lines.length) lines.lastChild.remove();
    if (!stream.hidden) bottom();
  }
  const n = frame.notes;
  $("summary").disabled = !n;
  if (!n && stream.hidden) mode(false);
  if (n) {
    $("topic").textContent = n.topic;
    $("current").textContent = n.now;
    $("info").textContent = [n.time, n.status].filter(Boolean).join(" · ");
    if (JSON.stringify(n.past) !== $("past").dataset.items) {
      $("past").dataset.items = JSON.stringify(n.past);
      $("past").replaceChildren(
        ...n.past.map((t) => {
          const el = document.createElement("li");
          el.textContent = t;
          return el;
        }),
      );
    }
  } else clearNotes();
}
function clearNotes() {
  for (const id of ["topic", "current", "info", "past"]) $(id).replaceChildren();
  delete $("past").dataset.items;
}
$("follow").onclick = () => {
  following = true;
  if (latest) show(latest);
  bottom();
};
function end(msg) {
  stopped = true;
  clearTimeout(delay);
  request?.abort();
  key?.fill(0);
  latest = null;
  lines.replaceChildren();
  clearNotes();
  $("status").textContent = "Нет эфира";
  $("warn").hidden = false;
  $("warn").textContent = msg;
  $("follow").hidden = true;
}
async function receive() {
  if (stopped || document.hidden) return;
  const ctrl = (request = new AbortController());
  const timeout = setTimeout(() => ctrl.abort(), 12000);
  let wait = options.eco ? 1200 : 280;
  try {
    const r = await fetch("/frame?v=" + revision, { signal: ctrl.signal, cache: "no-store" });
    if (request !== ctrl || stopped) return;
    if (r.status === 410 || r.status === 403) return end("Трансляция завершена.");
    if (!r.ok) throw Error();
    if (r.status !== 204) {
      const body = new Uint8Array(await r.arrayBuffer());
      if (stopped || request !== ctrl) return;
      const plain = nacl.secretbox.open(body.subarray(24), body.subarray(0, 24), key);
      if (!plain) return end("Этот код больше не действует. Отсканируйте новый QR-код.");
      revision = Number(r.headers.get("X-Revision"));
      show(JSON.parse(new TextDecoder().decode(plain)));
    } else if (latest) $("status").textContent = latest.mode;
    fails = 0;
  } catch {
    if (request !== ctrl || stopped) return;
    $("status").textContent = "Переподключение…";
    if (++fails >= 5) return end("Нет связи. Проверьте Wi-Fi и снова отсканируйте код.");
    wait = 2300;
  } finally {
    clearTimeout(timeout);
  }
  if (!stopped && !document.hidden && request === ctrl) delay = setTimeout(receive, wait);
}
document.addEventListener("visibilitychange", () => {
  clearTimeout(delay);
  const old = request;
  request = null;
  old?.abort();
  if (!document.hidden) {
    revision = -1;
    receive();
  }
});
window.addEventListener("pagehide", () => end("Войдите по QR-коду заново."));
const fragment = location.hash.slice(1);
if (/^[a-zA-Z0-9_-]{43}$/.test(fragment)) {
  key = Uint8Array.from(atob(fragment.replaceAll("-", "+").replaceAll("_", "/") + "="), (c) =>
    c.charCodeAt(0),
  );
  history.replaceState(null, "", location.pathname);
  receive();
} else end("Отсканируйте QR-код с экрана преподавателя.");
