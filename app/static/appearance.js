const $ = (id) => document.getElementById(id);
const DB = "lectureAI.appearance.v1";
const defaults = {
  captionScale: 100,
  tracking: -2,
  spacing: 0,
  noteLeading: 140,
  leading: 135,
  noteScale: 100,
  bold: false,
  stamps: true,
  uncertain: true,
  family: "onest",
  layout: "right",
  width: 35,
  focus: "ink",
};
const themes = {
  air: { ...defaults, accent: "#5842d9" },
  cinema: {
    ...defaults,
    accent: "#ffcf65",
    focus: "block",
    bold: true,
    stamps: false,
    width: 32,
    leading: 130,
  },
  paper: {
    ...defaults,
    accent: "#14634e",
    family: "lora",
    layout: "below",
    width: 36,
    focus: "line",
    leading: 135,
  },
};
const choices = {
  family: ["onest", "arial", "lora"],
  layout: ["left", "right", "below"],
  focus: ["ink", "block", "line"],
};
const ranges = ["captionScale", "leading", "width", "noteScale", "tracking", "spacing", "noteLeading"];
const toggles = ["bold", "stamps", "uncertain"];
const palette = {
  air: ["#5842d9", "#145dd5", "#007265", "#ad3762", "#9c5010"],
  cinema: ["#ffcf65", "#a1ec90", "#7ae7d7", "#a3c4ff", "#e3b4ff"],
  paper: ["#14634e", "#23425f", "#934527", "#514984", "#822c44"],
};
const copy = (o) => JSON.parse(JSON.stringify(o));
const valid = (c) => /^#[0-9a-f]{6}$/i.test(c);
function read() {
  const data = { theme: "air", profiles: copy(themes) };
  try {
    const saved = JSON.parse(localStorage.getItem(DB) || "null");
    if (!saved) return data;
    if (Object.hasOwn(themes, saved.theme)) data.theme = saved.theme;
    for (const [key, p] of Object.entries(data.profiles)) {
      const a = saved.profiles?.[key];
      if (!a) continue;
      if (valid(a.accent)) p.accent = a.accent;
      for (const k of ranges)
        if (Number.isInteger(a[k]) && a[k] >= +$(k).min && a[k] <= +$(k).max) p[k] = a[k];
      for (const k of toggles) if (typeof a[k] === "boolean") p[k] = a[k];
      for (const k in choices) if (choices[k].includes(a[k])) p[k] = a[k];
    }
  } catch {}
  return data;
}
// Match a user-selected hue to the surfaces on which the captions appear.
function contrast(hex, dark) {
  let rgb = hex
    .slice(1)
    .match(/../g)
    .map((s) => parseInt(s, 16));
  const luminance = () =>
    rgb
      .map((n) => n / 255)
      .map((t) => (t <= 0.04045 ? t / 12.92 : ((t + 0.055) / 1.055) ** 2.4))
      .reduce((acc, v, i) => acc + v * [0.2126, 0.7152, 0.0722][i], 0);
  for (let i = 0; i < 32 && (dark ? luminance() < 0.42 : luminance() > 0.135); i++)
    rgb = rgb.map((v) => Math.round(dark ? v * 0.92 + 20.4 : v * 0.92));
  return "#" + rgb.map((v) => v.toString(16).padStart(2, "0")).join("");
}
function drawArt() {
  const el = document.querySelector(".art");
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  svg.setAttribute("viewBox", "0 -82 640 510");
  svg.setAttribute("preserveAspectRatio", "none");
  for (let i = 0; i < 84; i++) {
    const t = i / 83;
    const line = document.createElementNS(svg.namespaceURI, "path");
    line.setAttribute(
      "d",
      "M-60 " +
        (192 - 78 * t) +
        "C90 " +
        (450 - 580 * t) +
        " 144 " +
        (-214 + 625 * t) +
        " 303 " +
        (161 + 50 * t) +
        "S484 " +
        (461 - 604 * t) +
        " 710 " +
        (40 + 140 * t),
    );
    line.setAttribute("opacity", String(0.26 + 0.7 * Math.sin(Math.PI * t)));
    line.setAttribute("stroke-width", String(1.05 + 0.55 * Math.cos(t * 7)));
    svg.append(line);
  }
  el.replaceChildren(svg);
}
export function appearance(redraw) {
  let model = read(),
    snapshot = null;
  let timer;
  const current = () => model.profiles[model.theme];
  const baseSize = () => (innerWidth <= 670 ? 26 : Math.max(34, Math.round(innerWidth / 40)));
  const size = () => Math.round((baseSize() * current().captionScale) / 100);
  const panel = $("looks");
  function persist() {
    try {
      localStorage.setItem(DB, JSON.stringify(model));
      return true;
    } catch {
      return false;
    }
  }
  function toast(label) {
    $("toast").textContent = label;
    $("toast").hidden = false;
    clearTimeout(timer);
    timer = setTimeout(() => ($("toast").hidden = true), 2400);
  }
  function apply() {
    const p = current(),
      r = document.documentElement;
    r.dataset.theme = model.theme;
    r.dataset.layout = p.layout;
    r.dataset.family = p.family;
    r.dataset.focus = p.focus;
    r.dataset.uncertain = String(p.uncertain);
    r.dataset.stamps = String(p.stamps);
    r.dataset.bold = String(p.bold);
    const accent = contrast(p.accent, model.theme === "cinema");
    for (const [k, v] of Object.entries({
      accent,
      caption: size() + "px",
      leading: p.leading / 100,
      tracking: p.tracking / 100 + "em",
      spacing: p.spacing / 100 + "em",
      "note-leading": p.noteLeading / 100,
      "notes-width": p.width + "%",
      "note-scale": p.noteScale / 100,
    }))
      r.style.setProperty("--" + k, v);
    $("size").textContent = size() + " px";
    $("minus").disabled = p.captionScale <= 70;
    $("plus").disabled = p.captionScale >= 200;
    for (const b of document.querySelectorAll("[data-pick]"))
      b.setAttribute("aria-pressed", b.dataset.pick === model.theme);
    for (const k of ranges) {
      $(k).value = p[k];
      const label =
        k === "captionScale"
          ? size() + " px"
          : k === "leading" || k === "noteLeading"
            ? (p[k] / 100).toFixed(2).replace(".", ",")
            : p[k] + "%";
      $(k).setAttribute("aria-valuetext", label);
      document.querySelector('output[for="' + k + '"]').textContent = label;
    }
    $("widthTitle").textContent =
      innerWidth <= 670 || p.layout === "below" ? "Высота панели" : "Ширина панели";
    for (const k of toggles) $(k).checked = p[k];
    for (const k in choices)
      for (const b of $(k).children) b.setAttribute("aria-pressed", b.dataset.value === p[k]);
    for (const b of $("swatches").querySelectorAll("button")) {
      b.setAttribute("aria-pressed", b.dataset.color === p.accent);
    }
    $("custom").value = p.accent;
    $("custom").parentElement.classList.toggle("customized", !palette[model.theme].includes(p.accent));
    redraw();
  }
  function swatches() {
    const fields = palette[model.theme].map((c, i) => {
      const b = document.createElement("button");
      b.style.setProperty("--swatch", c);
      b.dataset.color = c;
      b.setAttribute("aria-label", ["Фиолетовый", "Синий", "Бирюзовый", "Розовый", "Охра"][i]);
      if (model.theme === "cinema")
        b.setAttribute("aria-label", ["Золотой", "Салатовый", "Бирюзовый", "Голубой", "Сиреневый"][i]);
      if (model.theme === "paper")
        b.setAttribute("aria-label", ["Зелёный", "Тёмно-синий", "Терракотовый", "Фиолетовый", "Бордовый"][i]);
      b.innerHTML = '<svg><use href="#check"/></svg>';
      b.onclick = () => {
        current().accent = c;
        apply();
      };
      return b;
    });
    const label = document.createElement("label");
    label.title = "Свой оттенок с коррекцией контраста";
    label.innerHTML =
      '<svg><use href="#palette"/></svg><input id="custom" aria-label="Свой оттенок с коррекцией контраста" type="color">';
    label.querySelector("input").oninput = (e) => {
      current().accent = e.target.value;
      apply();
    };
    $("swatches").replaceChildren(...fields, label);
  }
  function choose(key) {
    if (!Object.hasOwn(themes, key)) return;
    model.theme = key;
    swatches();
    apply();
    if (!snapshot) persist();
  }
  for (const b of document.querySelectorAll("[data-pick]")) b.onclick = () => choose(b.dataset.pick);
  for (const k of ranges)
    $(k).oninput = () => {
      current()[k] = +$(k).value;
      apply();
    };
  for (const k of toggles)
    $(k).onchange = () => {
      current()[k] = $(k).checked;
      apply();
    };
  for (const k in choices)
    for (const b of $(k).children)
      b.onclick = () => {
        current()[k] = b.dataset.value;
        apply();
      };
  const preview = (on) => {
    panel.classList.toggle("preview", on);
    $("previewLooks").textContent = on ? "К настройкам" : "Просмотр";
    $("previewLooks").setAttribute("aria-pressed", on);
  };
  $("previewLooks").onclick = () => preview(!panel.classList.contains("preview"));
  $("settings").onclick = () => {
    snapshot = copy(model);
    preview(false);
    panel.showModal();
    panel.querySelector(".prefs-body").scrollTop = 0;
  };
  const cancel = () => {
    if (!snapshot) return;
    model = snapshot;
    snapshot = null;
    panel.close();
    swatches();
    apply();
  };
  $("discard").onclick = $("cancelLooks").onclick = cancel;
  const back = () => (panel.classList.contains("preview") ? preview(false) : cancel());
  panel.oncancel = (e) => {
    e.preventDefault();
    back();
  };
  panel.onclick = (e) => {
    if (e.target !== panel) return;
    const box = panel.getBoundingClientRect();
    if (e.clientX < box.left || e.clientX > box.right || e.clientY < box.top || e.clientY > box.bottom)
      back();
  };
  $("saveLooks").onclick = () => {
    snapshot = null;
    panel.close();
    toast(persist() ? "Оформление сохранено" : "Оформление действует до закрытия страницы");
  };
  $("reset").onclick = () => {
    model.profiles[model.theme] = copy(themes[model.theme]);
    apply();
  };
  const zoom = (delta) => {
    const base = baseSize();
    current().captionScale = Math.max(70, Math.min(200, Math.round(((size() + delta) * 100) / base)));
    apply();
    if (!snapshot) persist();
  };
  drawArt();
  swatches();
  apply();
  window.addEventListener("resize", apply);
  document.fonts.addEventListener("loadingdone", redraw);
  return { choose, zoom, apply };
}
