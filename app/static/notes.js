export const standard = () => ({ model: "qwen2.5:1.5b", detail: true, interval: 15, eco: false, key: "" });
export const cloud = "gpt-4.1-mini";
export class Notes {
  constructor(session, render, state, config = standard(), instant = () => {}) {
    this.session = session;
    this.render = render;
    this.state = state;
    this.instant = instant;
    this.pending = [];
    this.enabled = true;
    this.revision = 0;
    this.message = "";
    this.config = { ...config };
    this.next = this.delay;
  }
  get delay() {
    return Math.max(this.config.interval, this.config.eco ? 30 : 0) * 1000;
  }
  get local() {
    return this.config.model.startsWith("qwen");
  }
  push({ id, text, ms }) {
    if (!text || !this.enabled) return;
    this.pending.push({ id, text: text.slice(0, 700), ms });
    this.instant(text);
    if (this.pending.length > 80) {
      this.pending.shift();
      this.gap = true;
    }
  }
  async warmup() {
    if (!this.enabled || !this.local || this.config.eco || this.warmed || this.warming) return;
    this.warmed = true;
    const controller = (this.warming = new AbortController());
    const timer = setTimeout(() => controller.abort(), 46000);
    try {
      const r = await fetch(
        "/api/warm" +
          (this.config.model === standard().model ? "" : "?model=" + encodeURIComponent(this.config.model)),
        { method: "POST", signal: controller.signal },
      );
      if (!r.ok && !controller.signal.aborted) this.message = "Модель пока не готова";
    } catch {
    } finally {
      clearTimeout(timer);
      if (controller === this.warming) this.warming = null;
    }
  }
  stop() {
    if (this.warming) this.warmed = false;
    this.warming?.abort();
    this.warming = null;
    this.revision++;
    this.controller?.abort();
    this.controller = null;
  }
  release() {
    if (this.local && (this.warmed || this.controller || this.warming))
      fetch("/api/release?model=" + encodeURIComponent(this.config.model), {
        method: "POST",
        keepalive: true,
      }).catch(() => {});
  }
  change(config, ms) {
    const switched = this.config.model !== config.model || config.key !== this.config.key;
    this.release();
    this.stop();
    this.warmed = false;
    this.config = { ...config };
    this.message = "";
    this.retryAt = 0;
    // Consent is not retrospective. Never replay a previous local state to the cloud.
    if (switched && config.model === cloud) {
      this.pending.length = 0;
      this.previous = null;
      this.gap = false;
    }
    this.next = ms + this.delay;
  }
  toggle(value, ms) {
    this.release();
    this.stop();
    this.warmed = false;
    this.enabled = value;
    this.pending.length = 0;
    this.gap = true;
    this.next = ms + this.delay;
    this.message = "";
  }
  overload(ms) {
    this.stop();
    this.message = "Конспект приостановлен из-за нагрузки";
    this.next = Math.max(this.next, ms + 15000);
    this.retryAt = ms + 60000;
  }
  tick(ms) {
    const lag = this.pending.length && ms - this.pending[0].ms > Math.max(45000, this.delay * 1.6);
    this.state(
      [
        this.message || (this.warming ? "Загрузка модели…" : this.controller ? "Обновление…" : ""),
        lag ? "Конспект отстаёт" : "",
        this.gap ? "Возможны пропуски" : "",
      ]
        .filter(Boolean)
        .join(" · "),
    );
    if (this.enabled && !this.warming && !this.controller && ms >= this.next && this.pending.length)
      this.update(ms);
  }
  async update(ms) {
    this.next = ms + this.delay;
    const started = performance.now();
    const rev = ++this.revision,
      controller = (this.controller = new AbortController());
    let size = 0;
    const phrases = [];
    for (let i = this.pending.length - 1; i >= 0; i--) {
      const f = this.pending[i];
      if (size + f.text.length > 2300 || phrases.length === 32) break;
      size += f.text.length;
      phrases.unshift(f);
    }
    if (!phrases.length) {
      this.controller = null;
      return;
    }
    if (phrases.length < this.pending.length) this.gap = true;
    const { model, detail, eco, key } = this.config;
    const target = ms < this.retryAt ? "extract" : model;
    const send = async (engine) => {
      const headers = { "Content-Type": "application/json" };
      if (engine === cloud) {
        headers["X-Lecture-Key"] = key;
        headers["X-Online-Consent"] = "text-only";
      }
      const r = await fetch("/api/notes", {
        method: "POST",
        headers,
        signal: controller.signal,
        body: JSON.stringify({
          sid: this.session,
          phrases,
          previous: this.previous ?? null,
          model: engine,
          detail,
          eco,
        }),
      });
      if (!r.ok) throw Error(String(r.status));
      const result = await r.json();
      if (rev !== this.revision) return;
      if (result.sid !== this.session || result.last !== phrases.at(-1).id || !result.summary?.now)
        throw Error("502");
      this.previous = result.summary;
      this.pending = this.pending.filter((f) => f.id > result.last);
      const s = result.summary;
      if (engine === model) this.message = "";
      this.render(
        {
          topic: s.topic.text,
          now: s.now.text,
          past: s.past.map((p) => p.text),
          ms: s.ms,
          engine,
          claims: [s.topic, ...s.past, s.now],
        },
        phrases,
      );
      if (this.pending.length) this.instant(this.pending.at(-1).text);
    };
    let timer = setTimeout(() => controller.abort(), 27000);
    try {
      try {
        await send(target);
      } catch (e) {
        if (rev !== this.revision) return;
        if (target === "extract") throw e;
        clearTimeout(timer);
        this.retryAt = ms + 60000;
        this.message =
          (e.message === "401"
            ? "Проверьте ключ"
            : e.message === "504"
              ? "ИИ не успел"
              : model === cloud
                ? "Нет ответа из сети"
                : "Модель недоступна") + " · Ключевые фразы на ПК";
        if (controller.signal.aborted) {
          this.controller = null;
          this.next = ms;
          return;
        }
        timer = setTimeout(() => controller.abort(), 5000);
        await send("extract");
      }
    } catch (e) {
      if (rev === this.revision) this.message = "Не удалось обновить конспект. Субтитры продолжаются.";
    } finally {
      clearTimeout(timer);
      if (rev === this.revision) {
        this.controller = null;
        if (this.local)
          this.next = Math.max(this.next, ms + Math.min(60000, (performance.now() - started) * 2.5));
      }
    }
  }
  clear() {
    this.stop();
    this.pending.length = 0;
    this.previous = null;
    this.config.key = "";
  }
}
