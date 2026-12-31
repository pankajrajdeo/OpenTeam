// Runs where the browser handles sound: turns the microphone's rate into the 16 kHz that the model expects, and measures loudness.
registerProcessor(
  'mic',
  class extends AudioWorkletProcessor {
    constructor() {
      super();
      Object.assign(this, { ratio: sampleRate / 16000, at: 0, last: 0, before: 0, out: [], sum: 0 });
    }

    process([[sound]]) {
      if (!sound) return true;
      const n = sound.length;
      const smooth = new Float32Array(n);
      for (let i = 0; i < n; i++) {
        const [left, here, right] = [i ? sound[i - 1] : this.last, sound[i], i + 1 < n ? sound[i + 1] : sound[i]];
        smooth[i] = this.ratio >= 2 ? (left + here + right) / 3 : here;
        this.sum += here * here;
      }
      for (; this.at < n - 1; this.at += this.ratio) {
        const i = Math.floor(this.at);
        const from = i < 0 ? this.before : smooth[i];
        this.out.push(from + (smooth[i + 1] - from) * (this.at - i));
      }
      this.at -= n;
      this.last = sound[n - 1];
      this.before = smooth[n - 1];
      if (this.out.length >= 1280) {
        // 80 ms
        const piece = Float32Array.from(this.out);
        const level = Math.sqrt(this.sum / (piece.length * this.ratio));
        this.out = [];
        this.sum = 0;
        this.port.postMessage({ piece, level }, [piece.buffer]);
      }
      return true;
    }
  },
);
