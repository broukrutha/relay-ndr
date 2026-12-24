/* The microphone for a voice call: 16 kHz sound in pieces of 20 ms, each with
   its loudness. It runs beside the page, so drawing never disturbs it. */
const RATE = 16000, PIECE = 320, TAPS = 48;

class Ears extends AudioWorkletProcessor {
  constructor() {
    super();
    this.step = sampleRate / RATE;
    // A low-pass filter: what 16 kHz cannot carry would come back as noise.
    const cut = Math.min(1, RATE / sampleRate) * 0.9;
    const half = (TAPS - 1) / 2;
    const taps = Array.from({ length: TAPS }, (_, i) => {
      const x = Math.PI * cut * (i - half);
      return (x ? Math.sin(x) / x : 1) * (0.54 - 0.46 * Math.cos((2 * Math.PI * i) / (TAPS - 1)));
    });
    const sum = taps.reduce((a, b) => a + b, 0);
    this.taps = Float32Array.from(taps, (x) => x / sum);
    this.past = new Float32Array(TAPS); // a ring of the last samples
    this.at = 0;
    this.due = 0;
    this.piece = new Int16Array(PIECE);
    this.filled = 0;
    this.power = 0;
  }
  process([input]) {
    for (const sample of input[0] || []) {
      this.past[this.at] = sample;
      this.at = (this.at + 1) % TAPS;
      if (++this.due < this.step) continue;
      this.due -= this.step;
      let value = 0;
      for (let i = 0; i < TAPS; i++) value += this.past[(this.at + i) % TAPS] * this.taps[i];
      value = Math.max(-1, Math.min(1, value));
      this.power += value * value;
      this.piece[this.filled++] = value * 32767;
      if (this.filled < PIECE) continue;
      this.port.postMessage({ sound: this.piece, level: Math.sqrt(this.power / PIECE) }, [this.piece.buffer]);
      this.piece = new Int16Array(PIECE);
      this.filled = this.power = 0;
    }
    return true;
  }
}
registerProcessor("ears", Ears);
