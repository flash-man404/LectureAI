import { standard, cloud } from "./notes.js";
const $ = (id) => document.getElementById(id);
const names = {
  "qwen2.5:0.5b": "Qwen 0.5B",
  "qwen2.5:1.5b": "Qwen 1.5B",
  "qwen2.5:7b": "Qwen 7B",
  extract: "Ключевые фразы",
  [cloud]: "GPT-4.1 mini",
};
const storage = "lectureAI.localModel.v1";
export function brain(onChange) {
  let config = standard(),
    catalog = { installed: [], install: false },
    downloading = null;
  try {
    const opts = JSON.parse(localStorage.getItem(storage));
    if (
      opts &&
      Object.hasOwn(names, opts.model) &&
      opts.model !== cloud &&
      [10, 15, 30, 60].includes(opts.interval)
    )
      config = {
        model: opts.model,
        interval: opts.interval,
        detail: !!opts.detail,
        eco: !!opts.eco,
        key: "",
      };
  } catch {}
  const label = () => {
    $("aiLabel").textContent =
      names[config.model] +
      " · " +
      (config.detail ? "Подробно" : "Кратко") +
      " · " +
      Math.max(config.eco ? 30 : 0, config.interval) +
      " с";
    $("security").lastChild.textContent = config.model === cloud ? " Онлайн · текст" : " Локально";
    $("aiLive").classList.toggle("online", config.model === cloud);
    $("aiLive").querySelector("span").textContent = config.model === cloud ? "Онлайн" : "Конспект";
  };
  const form = $("brain"),
    channel = $("channel"),
    model = $("model");
  const update = () => {
    const online = channel.value === "online",
      eco = channel.value === "eco";
    $("cloudFields").hidden = !online;
    $("localFields").hidden = online || eco;
    const missing = !online && !eco && !catalog.installed.includes(model.value);
    $("installModel").hidden = !missing || !catalog.install || document.body.classList.contains("live");
    $("modelInfo").textContent = online
      ? "Только текст новых фраз и конспект. Звук остаётся на ПК. При потере связи — локальные ключевые фразы."
      : eco
        ? "Без языковой модели. Отбор важных фраз на ПК, не чаще раза в 30 секунд."
        : missing
          ? "Модель не найдена. Скачайте до лекции или выберите «Экономия»."
          : model.value === "qwen2.5:7b"
            ? "Требует больше памяти. На слабом ПК ответы могут запаздывать."
            : "Модель установлена. Для работы интернет не нужен.";
    $("applyAI").disabled = !!downloading || missing;
    for (const o of $("frequency").options) o.disabled = eco && +o.value < 30;
    if (eco && +$("frequency").value < 30) $("frequency").value = "30";
    for (const o of model.options)
      o.textContent = o.dataset.title + (catalog.installed.includes(o.value) ? "  ✓" : "");
  };
  async function refresh() {
    try {
      const r = await fetch("/api/models", { signal: AbortSignal.timeout(4500) });
      if (r.ok) catalog = await r.json();
    } catch {}
    if (form.open) update();
  }
  function open() {
    if (!downloading) {
      channel.value = config.model === cloud ? "online" : config.eco ? "eco" : "local";
      model.value = config.model.startsWith("qwen") ? config.model : standard().model;
      $("frequency").value = config.interval;
      $("detail").value = config.detail ? "long" : "short";
      $("key").value = "";
      $("key").placeholder = config.key ? "Ключ уже введён для этой лекции" : "Ключ API OpenAI";
      $("consent").checked = !!config.key;
      $("brainAlert").textContent = "";
    }
    update();
    form.showModal();
    refresh();
  }
  channel.onchange = model.onchange = update;
  $("installModel").onclick = async () => {
    if (downloading) {
      downloading.abort();
      return;
    }
    const abort = (downloading = new AbortController());
    const out = $("brainAlert");
    channel.disabled = model.disabled = $("start").disabled = $("test").disabled = $("demo").disabled = true;
    $("installModel").textContent = "Отменить загрузку";
    update();
    out.textContent = "Подключаемся к Ollama…";
    try {
      const r = await fetch("/api/install?model=" + encodeURIComponent(model.value), {
        method: "POST",
        signal: abort.signal,
        headers: { "X-Download": "confirm" },
      });
      if (!r.ok) throw Error();
      let buf = "",
        ok = false;
      const rd = r.body.pipeThrough(new TextDecoderStream()).getReader();
      while (true) {
        const { value, done } = await rd.read();
        if (done) break;
        const lines = (buf + value).split("\n");
        buf = lines.pop();
        for (const row of lines) {
          if (row === "done") ok = true;
          else if (/^\d+$/.test(row)) out.textContent = "Загружаем модель · " + row + "%";
        }
      }
      if (!ok) throw Error();
      await refresh();
      out.textContent = "Загрузка завершена";
    } catch {
      out.textContent = abort.signal.aborted
        ? "Загрузка остановлена."
        : "Не удалось загрузить. Проверьте интернет и свободное место.";
    } finally {
      downloading = null;
      channel.disabled =
        model.disabled =
        $("start").disabled =
        $("test").disabled =
        $("demo").disabled =
          false;
      $("installModel").textContent = "Скачать через интернет";
      update();
    }
  };
  form.onclose = () => {
    $("key").value = "";
    if (downloading) downloading.abort();
  };
  $("applyAI").onclick = () => {
    const online = channel.value === "online",
      eco = channel.value === "eco",
      key = online ? $("key").value.trim() || config.key : "";
    if (online && (!$("consent").checked || !/^[a-zA-Z0-9_.-]{16,512}$/.test(key))) {
      $("brainAlert").textContent = "Введите ключ и подтвердите разрешение на передачу текста.";
      return;
    }
    config = {
      model: online ? cloud : eco ? "extract" : model.value,
      detail: $("detail").value === "long",
      interval: +$("frequency").value,
      key,
      eco,
    };
    if (!online)
      try {
        const { key: unused, ...local } = config;
        localStorage.setItem(storage, JSON.stringify(local));
      } catch {}
    form.close();
    label();
    onChange(config);
  };
  $("aiSetup").onclick = $("aiLive").onclick = open;
  label();
  refresh().then(() => {
    if (
      !form.open &&
      !document.body.classList.contains("live") &&
      config.model.startsWith("qwen") &&
      !catalog.installed.includes(config.model)
    ) {
      config.model = catalog.installed.includes(standard().model)
        ? standard().model
        : catalog.installed[0] || "extract";
      config.eco = config.model === "extract";
      label();
    }
  });
  return {
    get: () => ({ ...config }),
    reset: () => {
      if (config.model === cloud) {
        config = standard();
        if (!catalog.installed.includes(config.model)) {
          config.model = "extract";
          config.eco = true;
        }
        label();
      }
      $("key").value = "";
      $("consent").checked = false;
    },
  };
}
