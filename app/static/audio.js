export const errors = {
  NotAllowedError: "Нет доступа к микрофону. Разрешите его в браузере и настройках системы.",
  NotFoundError: "Микрофон не найден. Подключите устройство и обновите список.",
  NotReadableError: "Микрофон занят или недоступен. Проверьте подключение.",
  OverconstrainedError: "Выбранный микрофон недоступен. Проверьте подключение.",
  device: "Потерян выбранный микрофон. Подключите его снова или выберите другой.",
  input: "Не поступает звук с микрофона. Проверьте устройство.",
  link: "Связь с сервером прервана.",
  model: "Не найден файл модели Vosk. Проверьте каталог models и выбор модели.",
  stream_model:
    "Не найдены файлы Vosk 0.56. Выберите лёгкую модель или установите потоковую в разделе «Распознавание речи».",
  library: "Не удалось подключить библиотеку распознавания. Распакуйте полную сборку заново.",
  model_load: "Vosk не смог открыть русскую модель. Проверьте целостность файлов в папке models.",
  startup_timeout: "Истекло время запуска Vosk. Закройте лишние программы и нажмите «Переподключить».",
  startup: "Процесс распознавания завершился до сигнала готовности. Перезапустите start.cmd.",
  busy: "Распознавание занято. Закройте другую вкладку с лекцией.",
  overload: "Перегрузка распознавателя.",
  stalled: "Распознаватель не отвечает.",
  worker: "Обработчик речи остановился.",
  missing: "Пропущен пакет аудио.",
  protocol: "Ошибка передачи аудио.",
  unsupported: "Откройте приложение в Chrome или Edge на этом ПК.",
};

export class Capture {
  constructor(callbacks) {
    this.cb = callbacks;
    this.seq = 0;
    this.ack = 0;
    this.closed = false;
  }
  async start(device, sid, next, terms) {
    this.config = this.cb.config?.() || { speech: "small", gain: 100, clean: true };
    try {
      if (!navigator.mediaDevices || !window.AudioWorkletNode) return this.fail("unsupported");
      const context = (this.context = new AudioContext({ latencyHint: "interactive" }));
      await context.resume();
      if (this.closed) return;
      const stream = await navigator.mediaDevices.getUserMedia({
        video: false,
        audio: {
          deviceId: device ? { exact: device } : undefined,
          channelCount: 1,
          autoGainControl: false,
          echoCancellation: false,
          noiseSuppression: this.config.clean,
        },
      });
      if (this.closed) return stream.getTracks().forEach((t) => t.stop());
      this.stream = stream;
      const track = stream.getAudioTracks()[0];
      track.onended = () => this.fail("device");
      const id = track.getSettings().deviceId;
      this.pinned = id;
      // Chrome's virtual default can switch physical devices. Pin the underlying endpoint.
      if (!id || id === "default" || id === "communications") {
        const devices = await navigator.mediaDevices.enumerateDevices();
        const matches = devices.filter(
          (d) =>
            d.kind === "audioinput" &&
            !["", "default", "communications"].includes(d.deviceId) &&
            d.groupId === track.getSettings().groupId,
        );
        if (this.closed) return;
        if (matches.length !== 1 || device) return this.fail("device");
        track.stop();
        await context.close();
        if (!this.closed) return this.start(matches[0].deviceId, sid, next, terms);
        return;
      }
      if (device && device !== id) return this.fail("device");
      this.cb.pinned(id);
      await context.audioWorklet.addModule("/pcm.js");
      if (this.closed) return;
      this.node = new AudioWorkletNode(context, "pcm", { numberOfOutputs: 0 });
      this.node.onprocessorerror = () => this.fail("input");
      this.node.port.onmessage = (event) => this.frame(event.data);
      this.source = context.createMediaStreamSource(stream);
      // Two independent paths. Speaker volume never changes samples supplied to Vosk.
      this.input = context.createGain();
      this.setInput(this.config.gain);
      this.source.connect(this.input).connect(this.node);
      this.cb.active?.(this);
      this.lastInput = this.opened = performance.now();
      this.health = setInterval(() => this.check(track), 300);
      this.link(sid, next, terms);
    } catch (e) {
      this.fail(errors[e.name] ? e.name : "input");
    }
  }
  link(sid, next, terms) {
    this.ready = false;
    this.refiner = null;
    this.seq = this.ack = 0;
    this.opened = performance.now();
    const socket = (this.socket = new WebSocket("ws://" + location.host + "/audio"));
    socket.onopen = () => {
      if (this.socket === socket)
        socket.send(JSON.stringify({ sid, next, terms, speech: this.config.speech }));
    };
    socket.onclose = () => {
      if (this.socket === socket) this.fail("link");
    };
    socket.onmessage = (event) => {
      if (this.closed || socket !== this.socket) return;
      const message = JSON.parse(event.data);
      if (message.type === "fault") return this.fail(message.reason);
      if (message.sid !== sid) return this.fail("protocol");
      if (message.type === "ready") {
        this.lastAck = this.lastVoice = this.lastWord = performance.now();
        this.ready = true;
        this.cb.ready();
      } else if (message.type === "ack" && message.seq > this.ack) {
        this.ack = message.seq;
        if (message.refiner !== this.refiner) {
          this.refiner = message.refiner;
          this.cb.refiner?.(message.refiner);
        }
        this.lastAck = performance.now();
        for (const item of message.fragments) {
          if (item.text) this.lastWord = this.lastAck;
          this.cb.fragment(item);
        }
      }
    };
  }
  setInput(percent) {
    if (this.input)
      this.input.gain.setTargetAtTime(
        Math.min(2, Math.max(0.25, percent / 100)),
        this.context.currentTime,
        0.015,
      );
  }
  mute() {
    this.outputEpoch = (this.outputEpoch || 0) + 1;
    if (this.out) {
      this.out.gain.value = 0;
      this.out.disconnect();
      this.source.disconnect(this.filter);
      this.filter.disconnect();
      this.compressor.disconnect();
      this.out = null;
    }
    this.cb.playing?.(false);
  }
  setVolume(volume) {
    if (this.out)
      this.out.gain.setTargetAtTime(
        Math.min(1.5, Math.max(0, volume / 100)),
        this.context.currentTime,
        0.035,
      );
  }
  async monitor(device, volume) {
    this.mute();
    const epoch = this.outputEpoch,
      ctx = this.context;
    if (!this.source || this.closed) throw Error();
    if (ctx.setSinkId) await ctx.setSinkId(device);
    else if (device) throw Error();
    await ctx.resume();
    if (epoch !== this.outputEpoch || this.closed) return;
    // Keep the output silent until the user expressly enables it. Avoid bass rumble and peak transients.
    const hp = (this.filter = ctx.createBiquadFilter());
    hp.type = "highpass";
    hp.frequency.value = 95;
    const dyn = (this.compressor = ctx.createDynamicsCompressor());
    dyn.threshold.value = -16;
    dyn.knee.value = 9;
    dyn.ratio.value = 5;
    dyn.attack.value = 0.003;
    dyn.release.value = 0.15;
    const out = (this.out = ctx.createGain());
    out.gain.value = 0;
    this.source.connect(hp).connect(dyn).connect(out).connect(ctx.destination);
    this.cb.playing?.(true);
    this.setVolume(volume);
  }
  frame(data) {
    if (this.closed) return;
    this.lastInput = performance.now();
    const pcm = new Int16Array(data, 8);
    let sum = 0;
    for (const x of pcm) sum += x * x;
    const rms = Math.sqrt(sum / pcm.length) / 32768;
    this.cb.level(Math.min(1, Math.sqrt(rms) * 2.1));
    if (!this.ready || this.socket.readyState !== WebSocket.OPEN) return;
    if (rms > 0.009) this.lastVoice = this.lastInput;
    if (this.socket.bufferedAmount > 32080) return this.fail("link");
    const header = new DataView(data);
    header.setUint32(0, ++this.seq);
    header.setUint32(4, this.cb.time());
    this.socket.send(data);
  }
  check(track) {
    const now = performance.now();
    if (track.readyState === "ended") return this.fail("device");
    if (track.muted) this.mutedAt ??= now;
    else this.mutedAt = null;
    if (now - this.lastInput > 3000 || (this.mutedAt && now - this.mutedAt > 3000)) return this.fail("input");
    if (!this.ready) {
      if (
        this.socket &&
        now - this.opened >
          (this.config.speech === "large" ? 93000 : this.config.speech === "small" ? 28000 : 63000)
      )
        this.fail("link");
      return;
    }
    if (this.seq > this.ack && now - this.lastAck > 3200) return this.fail("stalled");
    const busy = this.seq - this.ack > 4;
    if (busy) this.cb.overload();
    this.cb.signal(
      busy
        ? "Обработка задерживается"
        : now - this.lastVoice > 4000
          ? "Тишина"
          : now - this.lastWord > 12000
            ? "Звук есть, речь не распознана"
            : "",
    );
  }
  fail(reason) {
    if (this.closed) return;
    if (this.out && !["device", "input"].includes(reason)) {
      // A broken recognizer must not silence an otherwise healthy PA feed.
      this.ready = false;
      const socket = this.socket;
      this.socket = null;
      socket?.close();
    } else this.close();
    this.cb.error(reason);
  }
  close() {
    if (this.closed) return;
    this.mute();
    this.closed = true;
    clearInterval(this.health);
    this.stream?.getTracks().forEach((t) => t.stop());
    this.source?.disconnect();
    this.node?.disconnect();
    this.node?.port.close();
    this.context?.close().catch(() => {});
    this.socket?.close();
  }
}
