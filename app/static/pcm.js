// Integrate samples over 16 kHz intervals, retaining fractional overlaps across blocks.
class PCM extends AudioWorkletProcessor {
  constructor() {
    super();
    this.ratio = sampleRate / 16000;
    this.left = this.ratio;
    this.sum = 0;
    this.pos = 0;
    this.buffer = new ArrayBuffer(3208);
    this.pcm = new DataView(this.buffer);
  }
  process(inputs) {
    const samples = inputs[0][0];
    if (!samples) return true;
    for (const x of samples) {
      let remaining = 1;
      while (remaining > 1e-8) {
        const part = Math.min(remaining, this.left);
        this.sum += part * x;
        this.left -= part;
        remaining -= part;
        if (this.left < 1e-8) {
          this.pcm.setInt16(
            8 + this.pos * 2,
            Math.min(32767, Math.max(-32768, Math.round((this.sum / this.ratio) * 32768))),
            true,
          );
          this.sum = 0;
          this.left = this.ratio;
          if (++this.pos === 1600) {
            this.port.postMessage(this.buffer, [this.buffer]);
            this.buffer = new ArrayBuffer(3208);
            this.pcm = new DataView(this.buffer);
            this.pos = 0;
          }
        }
      }
    }
    return true;
  }
}
registerProcessor("pcm", PCM);
