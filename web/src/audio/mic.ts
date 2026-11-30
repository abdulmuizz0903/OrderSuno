// ?url: Vite gives us the worklet file's address instead of bundling it,
// because the browser must load an AudioWorklet module by URL.
// &no-inline: keep it a real file; Vite would otherwise squeeze a small file into the bundle.
import workletUrl from './pcm-worklet.js?url&no-inline'

export interface MicHandle {
  stop: () => void
}

// mic → AudioWorklet (16 kHz PCM16, 20 ms frames) → onFrame / onLevel
export async function openMic(
  onFrame: (frame: ArrayBuffer) => void,
  onLevel: (rms: number) => void,
): Promise<MicHandle> {
  const stream = await navigator.mediaDevices.getUserMedia({
    audio: {
      channelCount: 1,
      echoCancellation: true, // don't hear the read-back speaker as a customer
      noiseSuppression: false, // the server's VAD wants real noise to judge it
      autoGainControl: true, // near and far customers end up at a similar loudness
    },
  })

  const context = new AudioContext()
  await context.audioWorklet.addModule(workletUrl)

  const source = context.createMediaStreamSource(stream)
  const worklet = new AudioWorkletNode(context, 'pcm-processor')

  let n = 0
  worklet.port.onmessage = (e: MessageEvent<{ frame: ArrayBuffer; level: number }>) => {
    onFrame(e.data.frame) // 50 per second
    if (n++ % 2 === 0) onLevel(e.data.level) // 25 per second is plenty for the bars
  }

  // The worklet must be part of a graph that reaches the speakers to keep running,
  // but we don't want to hear ourselves: route it through a gain of 0.
  const mute = context.createGain()
  mute.gain.value = 0
  source.connect(worklet).connect(mute).connect(context.destination)

  await context.resume() // allowed because this runs after the operator's tap

  return {
    stop() {
      source.disconnect()
      worklet.disconnect()
      stream.getTracks().forEach((t) => t.stop())
      void context.close()
    },
  }
}
