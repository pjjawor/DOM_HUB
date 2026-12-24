/* Nasluch "Hej Mochi" na telefonie: dzwiek z mikrofonu -> PCM 16 kHz, int16, mono, porcje po 100 ms.
   Porcje ida przez WebSocket /ws/wake do DomHuba, ktory szuka w nich slowa budzacego (Vosk). */
class DomHubPcm16 extends AudioWorkletProcessor {
  constructor() {
    super();
    this.ratio = sampleRate / 16000;   // np. 48000 -> 3 probki na jedna
    this.pos = 0; this.acc = 0; this.n = 0;
    this.out = new Int16Array(1600); this.k = 0;
  }
  process(inputs) {
    const ch = inputs[0] && inputs[0][0];
    if (!ch) return true;
    for (let i = 0; i < ch.length; i++) {
      this.acc += ch[i]; this.n++; this.pos += 1;
      if (this.pos >= this.ratio) {          // srednia z probek w przedziale = prosty filtr przed zmniejszeniem czestotliwosci
        this.pos -= this.ratio;
        const v = Math.max(-1, Math.min(1, this.acc / this.n));
        this.out[this.k++] = v < 0 ? v * 32768 : v * 32767;
        this.acc = 0; this.n = 0;
        if (this.k === this.out.length) {
          this.port.postMessage(this.out.buffer, [this.out.buffer]);
          this.out = new Int16Array(1600); this.k = 0;
        }
      }
    }
    return true;
  }
}
registerProcessor('domhub-pcm16', DomHubPcm16);
