const $ = (id) => document.getElementById(id);
export function sound(getCapture, refresh, applyDevice, isDemo) {
  const dlg = $("sound");
  let gain = 100,
    clean = true,
    speech = "small",
    busy = false;
  try {
    if (localStorage.getItem("lectureAI.speech") === "large" && !$("speechModel").options[1].disabled)
      speech = "large";
  } catch {}
  function largeReady() {
    $("speechDownload").hidden = $("downloadInfo").hidden = true;
    const large = $("speechModel").options[1];
    large.disabled = false;
    large.textContent = "Vosk · Русский 0.42, больше памяти";
    try {
      if (localStorage.getItem("lectureAI.speech") === "large" && !getCapture()) speech = "large";
    } catch {}
  }
  const signal = (txt) => {
    $("soundMessage").textContent = txt;
  };
  const outputs = $("speakers"),
    level = $("volume");
  const canSelect = typeof window.AudioContext?.prototype.setSinkId === "function";
  function playing(on) {
    $("speakerToggle").textContent = on ? "Отключить звук" : "Включить колонки";
    $("speakerToggle").classList.toggle("danger", on);
    $("speakerToggle").setAttribute("aria-pressed", on);
    $("killSound").hidden = !on;
    $("audioLabel").textContent = on ? "Колонки включены · " + level.value + "%" : "Вывод через ПК выключен";
    $("liveSound").classList.toggle("playing", on);
    if (!on) {
      level.value = "15";
      $("volValue").textContent = "15%";
    }
  }
  function mute() {
    getCapture()?.mute();
    playing(false);
  }
  async function updateOutputs(lost = false) {
    let list = [];
    if (canSelect)
      try {
        list = (await navigator.mediaDevices.enumerateDevices()).filter(
          (d) =>
            d.kind === "audiooutput" && d.deviceId && !["default", "communications"].includes(d.deviceId),
        );
      } catch {}
    const id = outputs.value;
    if (lost && getCapture()?.out && (!id || !list.some((d) => d.deviceId === id))) {
      mute();
      signal("Изменились устройства. Проверьте колонки и включите их заново.");
    }
    const items = [
      new Option("Системный выход", ""),
      ...list.map((d, i) => new Option(d.label || "Выход " + (i + 1), d.deviceId)),
    ];
    outputs.replaceChildren(...items);
    outputs.value = list.some((d) => d.deviceId === id) ? id : "";
    outputs.disabled = !canSelect || busy;
  }
  function active() {
    const available = !!getCapture()?.source && !getCapture()?.closed;
    $("speakerToggle").disabled = !available || busy;
    $("micHint").hidden = available;
  }
  let download = null;
  $("speechDownload").onclick = async () => {
    if (download) {
      download.abort();
      return;
    }
    const abort = (download = new AbortController());
    const label = $("downloadInfo"),
      btn = $("speechDownload");
    const lock = [$("start"), $("test"), $("demo"), $("applySound"), $("sOutput")];
    try {
      lock.forEach((b) => (b.disabled = true));
      label.textContent = "Подключаемся к сайту Vosk…";
      btn.textContent = "Отменить загрузку";
      const r = await fetch("/api/install-speech", {
        method: "POST",
        headers: { "X-Download": "confirm" },
        signal: abort.signal,
      });
      if (!r.ok) throw Error();
      const reader = r.body.pipeThrough(new TextDecoderStream()).getReader();
      let buf = "";
      while (true) {
        const { value, done } = await reader.read();
        if (done) break;
        const rows = (buf + value).split("\n");
        buf = rows.pop();
        for (const row of rows) {
          if (row === "space") {
            label.textContent = "Недостаточно места. Освободите 7,5 ГБ.";
            return;
          }
          if (row === "exists") {
            label.textContent = "Каталог модели уже есть. Проверьте установку.";
            return;
          }
          if (row === "done") {
            btn.hidden = true;
            const option = $("speechModel").options[1];
            option.disabled = false;
            option.textContent = "Vosk · Русский 0.42, больше памяти";
            label.textContent = "Модель готова. Выберите её в списке выше.";
            return;
          }
          if (row === "unpack") label.textContent = "Проверка пройдена. Распаковываем…";
          if (/^\d+$/.test(row)) label.textContent = "Загружаем Vosk · " + row + "%";
        }
      }
      throw Error();
    } catch {
      label.textContent = abort.signal.aborted
        ? "Загрузка отменена."
        : "Не удалось установить модель. Проверьте интернет и место на диске.";
    } finally {
      download = null;
      btn.textContent = "Скачать Vosk 0.42 · 1,94 ГБ";
      lock.forEach((b) => (b.disabled = false));
    }
  };
  function tab(input) {
    $("inputPanel").hidden = $("applySound").hidden = !input;
    $("outputPanel").hidden = $("doneSound").hidden = input;
    $("sInput").setAttribute("aria-pressed", input);
    $("sOutput").setAttribute("aria-pressed", !input);
    $("applySound").previousElementSibling.hidden = !input;
    dlg.querySelector(".prefs-body").scrollTop = 0;
  }
  $("sInput").onclick = () => tab(true);
  $("sOutput").onclick = () => tab(false);
  async function open(event) {
    $("speechDownload").hidden = $("downloadInfo").hidden =
      !!getCapture() || document.body.classList.contains("live") || !$("speechModel").options[1].disabled;
    tab(event?.target === $("switch"));
    if (isDemo()) return;
    signal("");
    active();
    $("clean").checked = clean;
    $("speechModel").value = speech;
    dlg.showModal();
    await Promise.all([updateOutputs(), refresh()]);
  }
  $("soundSetup").onclick = $("liveSound").onclick = open;
  $("volume").oninput = () => {
    $("volValue").textContent = level.value + "%";
    getCapture()?.setVolume(+level.value);
    if (getCapture()?.out) playing(true);
  };
  $("inGain").oninput = (e) => {
    gain = +e.target.value;
    $("gainValue").textContent = gain + "%";
    getCapture()?.setInput(gain);
  };
  outputs.onchange = () => {
    mute();
    signal("Выход изменён. Проверьте громкость перед включением.");
  };
  $("speakerToggle").onclick = async () => {
    const cap = getCapture();
    if (cap?.out) {
      mute();
      signal("Колонки выключены");
      return;
    }
    if (!cap?.source || cap.closed || busy) return;
    const init = Math.min(+level.value, 15);
    busy = true;
    active();
    outputs.disabled = true;
    try {
      await cap.monitor(outputs.value, init);
      if (cap.out) {
        level.value = String(init);
        $("volValue").textContent = init + "%";
        playing(true);
        signal("Звук включён. Клавиша M мгновенно отключает колонки.");
      }
    } catch {
      mute();
      signal("Не удалось включить выход. Проверьте устройство в настройках ОС.");
    } finally {
      busy = false;
      active();
      outputs.disabled = !canSelect;
    }
  };
  $("killSound").onclick = mute;
  $("applySound").onclick = () => {
    const changed = $("clean").checked !== clean || $("speechModel").value !== speech;
    clean = $("clean").checked;
    speech = $("speechModel").value;
    try {
      localStorage.setItem("lectureAI.speech", speech);
    } catch {}
    dlg.close();
    applyDevice($("replacement").value, changed);
  };
  dlg.onclose = () => {
    download?.abort();
    if (busy) mute();
  };
  navigator.mediaDevices?.addEventListener("devicechange", () => updateOutputs(true));
  document.addEventListener(
    "keydown",
    (e) => {
      if (
        e.code === "KeyM" &&
        !e.target?.matches?.("input[type=password],textarea") &&
        !e.ctrlKey &&
        !e.metaKey &&
        !e.altKey &&
        (getCapture()?.out || busy)
      ) {
        e.preventDefault();
        mute();
        signal("Колонки выключены");
      }
    },
    true,
  );
  return {
    largeReady,
    config: () => ({ gain, clean, speech }),
    playing,
    active: () => {
      active();
      updateOutputs();
    },
    mute,
    open,
  };
}
