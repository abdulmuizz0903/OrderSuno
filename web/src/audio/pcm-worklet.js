// Runs on the browser's AUDIO THREAD, not the page. Plain JS on purpose:
// the browser loads this file directly as an AudioWorklet module.
//
// In:  mono float samples (-1..1) at the device rate, 128 at a time (44.1 or 48 kHz).
// Out: 20 ms frames of PCM16 at 16 kHz (320 samples = 640 bytes), as the contract says,
//      plus a loudness level for the waveform.

const TARGET_RATE = 16000
const FRAME_SAMPLES = 320 // 20 ms × 16 000 samples per second

class PcmProcessor extends AudioWorkletProcessor {
  constructor() {
    super()
    // `sampleRate` is a global inside a worklet: the device rate, e.g. 48000.
    this.ratio = sampleRate / TARGET_RATE // 48 kHz → 3 input samples per output sample
    this.progress = 0 // input samples gathered toward the next output sample (can be fractional)
    this.sum = 0
    this.count = 0
    this.frame = new Int16Array(FRAME_SAMPLES)
    this.filled = 0
    this.sumSquares = 0
  }

  process(inputs) {
    const input = inputs[0] && inputs[0][0]
    if (!input) return true // no mic data this round; keep running

    for (let i = 0; i < input.length; i++) {
      // Downsample by AVERAGING each small group of input samples into one.
      // Averaging also smooths away high squeaks that 16 kHz can't represent.
      this.sum += input[i]
      this.count++
      this.progress++
      if (this.progress < this.ratio) continue
      this.progress -= this.ratio // keep the fraction, so 44.1 kHz works too (groups of 2 or 3)

      const sample = Math.max(-1, Math.min(1, this.sum / this.count))
      this.sum = 0
      this.count = 0

      // Float (-1..1) → PCM16 whole number (-32768..32767)
      this.frame[this.filled++] = sample < 0 ? sample * 0x8000 : sample * 0x7fff
      this.sumSquares += sample * sample

      if (this.filled === FRAME_SAMPLES) {
        // Loudness = RMS (root mean square) of the frame
        const level = Math.sqrt(this.sumSquares / FRAME_SAMPLES)
        // Transfer the buffer (no copy) to the page, then start a fresh frame
        this.port.postMessage({ frame: this.frame.buffer, level }, [this.frame.buffer])
        this.frame = new Int16Array(FRAME_SAMPLES)
        this.filled = 0
        this.sumSquares = 0
      }
    }
    return true // keep this processor alive
  }
}

registerProcessor('pcm-processor', PcmProcessor)
