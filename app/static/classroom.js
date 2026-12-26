const $ = (id) => document.getElementById(id);
const status = (t) => ($("joinStatus").textContent = t);
const encode = (bytes) =>
  btoa(String.fromCharCode(...bytes))
    .replaceAll("+", "-")
    .replaceAll("/", "_")
    .replaceAll("=", "");
export function classroom(live, eco) {
  let room = null,
    generation = 0;
  const panel = $("room");
  function paint() {
    $("join").hidden = $("closeRoom").hidden = !room;
    $("instructions").hidden = !!room;
    $("openRoom").hidden = $("addresses").hidden = !!room || !live();
    $("share").classList.toggle("playing", !!room);
    $("share").querySelector("span").textContent = room ? "В сети" : "QR-код";
  }
  async function show() {
    paint();
    panel.showModal();
    if (room || !live()) return;
    status("");
    $("openRoom").disabled = true;
    try {
      const { addresses: list, names = {} } = await (await fetch("/api/room/interfaces")).json();
      $("address").replaceChildren(
        ...list.map((ip) => new Option(names[ip] ? names[ip] + " · " + ip : ip, ip)),
      );
      if (list.length) $("openRoom").disabled = false;
      else status("Нет локального адреса. Подключите ПК к Wi-Fi или точке доступа.");
    } catch {
      status("Не удалось получить список сетей.");
    }
  }
  function stop() {
    ++generation;
    const r = room;
    room = null;
    if (r) {
      clearTimeout(r.timer);
      r.key.fill(0);
      r.last = "";
      fetch("/api/room/close", { method: "POST", headers: { "X-Owner": r.owner }, keepalive: true }).catch(
        () => {},
      );
    }
    $("roomLink").value = "";
    $("qr").replaceChildren();
    status("");
    paint();
  }
  function snapshot() {
    const lines = [];
    for (let p = $("lines").lastElementChild; p && lines.length < 13; p = p.previousElementSibling) {
      lines.unshift([p.dataset.time || "", p.textContent.slice(-700)]);
    }
    return {
      lines,
      mode: $("badge").textContent,
      warning: $("notice").hidden ? $("signal").textContent : "Проверьте связь с микрофоном",
      notes: $("notes").hidden
        ? null
        : {
            topic: $("topic").textContent,
            now: $("now").textContent,
            past: Array.from($("past").children, (p) => p.textContent),
            time: $("asof").textContent,
            status: $("noteState").textContent,
          },
    };
  }
  async function send(r) {
    if (room !== r || !live()) return;
    const text = JSON.stringify(snapshot());
    if (text !== r.last || Date.now() - r.at > 4500) {
      let body = null;
      if (text !== r.last) {
        const nonce = nacl.randomBytes(nacl.secretbox.nonceLength);
        const encrypted = nacl.secretbox(new TextEncoder().encode(text), nonce, r.key);
        body = new Uint8Array(nonce.length + encrypted.length);
        body.set(nonce);
        body.set(encrypted, nonce.length);
      }
      try {
        const answer = await fetch("/api/room/send", {
          method: "POST",
          headers: { "X-Owner": r.owner },
          body,
          signal: AbortSignal.timeout(4500),
        });
        if (!answer.ok) throw Error();
        if (room !== r) return;
        r.last = text;
        r.at = Date.now();
        r.errors = 0;
      } catch {
        if (room !== r) return;
        if (++r.errors >= 3) {
          stop();
          status("Трансляция прервалась. Откройте доступ повторно.");
          $("share").querySelector("span").textContent = "Обрыв связи";
          return;
        }
      }
    }
    if (room === r) r.timer = setTimeout(() => send(r), eco() ? 900 : 380);
  }
  $("openRoom").onclick = async () => {
    if (!live() || room) return;
    const rev = ++generation;
    $("openRoom").disabled = true;
    try {
      const key = nacl.randomBytes(nacl.secretbox.keyLength);
      const response = await fetch("/api/room/open?address=" + encodeURIComponent($("address").value), {
        method: "POST",
      });
      if (!response.ok) throw Error();
      const { url, owner } = await response.json();
      if (rev !== generation || !panel.open || !live()) {
        fetch("/api/room/close", { method: "POST", headers: { "X-Owner": owner } }).catch(() => {});
        return;
      }
      room = { owner, key, last: "", errors: 0, at: 0 };
      const link = url + "#" + encode(key);
      $("roomLink").value = link;
      const qr = qrcode(0, "M");
      qr.addData(link);
      qr.make();
      const n = qr.getModuleCount(),
        canvas = document.createElement("canvas");
      canvas.width = canvas.height = (n + 8) * 8;
      const ctx = canvas.getContext("2d");
      ctx.fillStyle = "#fff";
      ctx.fillRect(0, 0, canvas.width, canvas.height);
      ctx.fillStyle = "#111";
      for (let i = 0; i < n; i++)
        for (let j = 0; j < n; j++) if (qr.isDark(i, j)) ctx.fillRect((j + 4) * 8, (i + 4) * 8, 8, 8);
      $("qr").replaceChildren(canvas);
      status("");
      paint();
      send(room);
    } catch {
      if (rev === generation) {
        stop();
        status("Не удалось открыть доступ. Проверьте сеть и порт 8766.");
      }
    } finally {
      $("openRoom").disabled = false;
    }
  };
  $("copyLink").onclick = async () => {
    try {
      await navigator.clipboard.writeText($("roomLink").value);
      status("Ссылка скопирована");
    } catch {
      $("roomLink").select();
      status("Нажмите Ctrl+C для копирования");
    }
  };
  $("share").onclick = $("joinHelp").onclick = show;
  $("closeRoom").onclick = () => {
    stop();
    panel.close();
  };
  return { stop };
}
