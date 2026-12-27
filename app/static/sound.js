const $ = (id) => document.getElementById(id);
export function sound(getCapture, refresh, applyDevice, isDemo) {
  const dlg = $("sound");
  let gain = 100,
    clean = true,
    speech = "small",
    busy = false;
  const model = $("speechModel"),
    install = $("speechDownload"),
    info = $("downloadInfo");
  const descriptions = {
    stream: "Потоковые субтитры на русском языке. Подходит для большинства лекций и работает без интернета.",
    qwen: "Vosk сразу выводит субтитры. Qwen3-ASR уточняет короткие фразы после паузы. При высокой нагрузке остаётся текст Vosk. Требует больше памяти и энергии.",
    small:
      "Для слабых ПК и экономии заряда. Слова с низкой уверенностью можно подчеркнуть в настройках текста.",
    large:
      "Классическая русская модель для ПК с большим запасом памяти. Дольше запускается. Для установки нужно 7,5 ГБ свободного места.",
  };
  const names = {
    stream: "Vosk 0.56 · Потоковая",
    qwen: "Vosk 0.56 + Qwen3-ASR 0.6B",
    small: "Vosk 0.22 · Лёгкая",
    large: "Vosk 0.42 · Большая",
  };
  let available = { small: true },
    tabName,
    download = null;
  function configure(data) {
    available = {
      small: data.speech,
      large: data.large,
      stream: data.stream,
      qwen: data.qwen && data.stream,
    };
    let saved;
    try {
      saved = localStorage.getItem("lectureAI.speech");
    } catch {}
    if (!getCapture() && !document.body.classList.contains("live")) {
      speech =
        Object.hasOwn(available, saved) && available[saved]
          ? saved
          : available.stream
            ? "stream"
            : available.small
              ? "small"
              : available.large
                ? "large"
                : "stream";
    }
    $("speechLabel").textContent = names[speech];
    if (dlg.open && !download) renderModel();
  }
  function renderModel() {
    const key = model.value,
      ready = available[key];
    const live = !!getCapture() || document.body.classList.contains("live");
    const size =
      key === "qwen" ? (available.stream ? "987 МБ" : "1,06 ГБ") : key === "large" ? "1,94 ГБ" : "72 МБ";
    $("speechHint").textContent = descriptions[key];
    $("speechAvailability").textContent = ready
      ? "На этом ПК · Работает без интернета"
      : key === "small"
        ? "Файлы отсутствуют. Распакуйте сборку заново."
        : live
          ? "Для загрузки модели остановите проверку речи или завершите лекцию."
          : key === "large"
            ? "Модель с сайта Vosk. Интернет нужен только для установки."
            : "Файлы с Hugging Face. Интернет нужен только для установки.";
    $("speechPause").hidden = !live || key === speech || !ready;
    $("applySound").disabled = !!download || (tabName === "Speech" && !ready);
    install.hidden = ready || live || key === "small";
    if (!download) install.textContent = "Скачать · " + size;
  }
  model.onchange = () => {
    info.textContent = "";
    renderModel();
  };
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
  install.onclick = async () => {
    if (download) {
      download.abort();
      return;
    }
    const abort = (download = new AbortController()),
      key = model.value;
    const lock = [$("start"), $("test"), $("demo"), $("applySound"), $("sOutput"), $("sInput"), model];
    const progress = $("speechProgress");
    try {
      lock.forEach((b) => (b.disabled = true));
      progress.hidden = false;
      progress.removeAttribute("value");
      info.textContent = "Подключаемся…";
      install.textContent = "Отменить загрузку";
      const r = await fetch("/api/install-speech?model=" + key, {
        method: "POST",
        headers: { "X-Download": "confirm" },
        signal: abort.signal,
      });
      if (r.status === 409) {
        info.textContent = "Дождитесь окончания другой загрузки или остановите распознавание.";
        return;
      }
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
            info.textContent =
              "Недостаточно места. Освободите " +
              (key === "large" ? "7,5 ГБ." : key === "stream" ? "120 МБ." : "1,2 ГБ.");
            return;
          }
          if (row === "exists" || row === "invalid") {
            info.textContent =
              row === "exists"
                ? "В папке models есть неполная модель. Переместите её в другую папку и повторите загрузку."
                : "Файлы не прошли проверку. Повторите загрузку.";
            return;
          }
          if (row === "done") {
            available[key] = true;
            if (key === "qwen") available.stream = true;
            info.textContent = "Готово. Нажмите «Применить».";
            return;
          }
          if (row === "unpack") info.textContent = "Проверка пройдена. Распаковываем…";
          if (/^\d+$/.test(row)) {
            progress.value = Number(row);
            info.textContent = "Загружаем модель · " + row + "%";
          }
        }
      }
      throw Error();
    } catch {
      info.textContent = abort.signal.aborted
        ? "Загрузка отменена."
        : "Не удалось установить модель. Проверьте интернет и место на диске.";
    } finally {
      download = null;
      progress.hidden = true;
      lock.forEach((b) => (b.disabled = false));
      renderModel();
    }
  };
  function tab(name) {
    tabName = name;
    for (const key of ["Input", "Output", "Speech"]) {
      $(key.toLowerCase() + "Panel").hidden = key !== name;
      $("s" + key).setAttribute("aria-pressed", key === name);
    }
    $("applySound").hidden = $("applySound").previousElementSibling.hidden = name === "Output";
    $("doneSound").hidden = name !== "Output";
    $("applySound").textContent = name === "Input" ? "Применить вход" : "Применить";
    renderModel();
    dlg.querySelector(".prefs-body").scrollTop = 0;
  }
  $("sInput").onclick = () => tab("Input");
  $("sOutput").onclick = () => tab("Output");
  $("sSpeech").onclick = () => tab("Speech");
  async function open(event) {
    if (isDemo() || download) return;
    signal("");
    info.textContent = "";
    active();
    $("clean").checked = clean;
    model.value = speech;
    tab(
      event?.currentTarget === $("speechSetup")
        ? "Speech"
        : event?.target === $("switch")
          ? "Input"
          : "Output",
    );
    dlg.showModal();
    await Promise.all([updateOutputs(), refresh()]);
  }
  $("speechSetup").onclick = $("soundSetup").onclick = $("liveSound").onclick = open;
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
    if (tabName === "Speech") {
      if (!available[model.value]) return;
      const changed = model.value !== speech;
      speech = model.value;
      $("speechLabel").textContent = names[speech];
      try {
        localStorage.setItem("lectureAI.speech", speech);
      } catch {}
      dlg.close();
      if (changed) applyDevice(undefined, true);
    } else {
      const changed = $("clean").checked !== clean;
      clean = $("clean").checked;
      dlg.close();
      applyDevice($("replacement").value, changed);
    }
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
    configure,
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
