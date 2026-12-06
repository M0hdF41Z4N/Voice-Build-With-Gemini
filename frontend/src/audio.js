// Mic capture (PCM16 16 kHz mono) and playback (PCM16 24 kHz mono) with the Web Audio API.
let mic = null // { ctx, stream }
let micRun = 0 // bumped by every stopMic(): a start still awaiting permission or the worklet sees it and shuts itself down
let playCtx = null
let nextTime = 0
const playing = new Set()

function release({ ctx, stream }) {
  stream.getTracks().forEach((t) => t.stop())
  ctx.close()
}

// Resolves true once capturing, false if stopMic() or another startMic() ran while it was starting.
export async function startMic(onChunk) {
  stopMic() // two captures at once would orphan the first, which keeps streaming after "stop"
  const run = micRun
  const stream = await navigator.mediaDevices.getUserMedia({
    audio: { channelCount: 1, echoCancellation: true, noiseSuppression: true, autoGainControl: true },
  })
  const ctx = new AudioContext({ sampleRate: 16000 })
  try {
    await ctx.audioWorklet.addModule(new URL('./pcm-worklet.js', import.meta.url))
  } catch (err) {
    release({ ctx, stream })
    throw err
  }
  if (run !== micRun) {
    release({ ctx, stream })
    return false
  }
  const node = new AudioWorkletNode(ctx, 'pcm-capture')
  node.port.onmessage = (e) => {
    const f32 = e.data
    const out = new DataView(new ArrayBuffer(f32.length * 2))
    for (let i = 0; i < f32.length; i++) {
      const s = Math.max(-1, Math.min(1, f32[i]))
      out.setInt16(i * 2, s < 0 ? s * 0x8000 : s * 0x7fff, true)
    }
    onChunk(out.buffer)
  }
  ctx.createMediaStreamSource(stream).connect(node)
  mic = { ctx, stream }
  return true
}

export function stopMic() {
  micRun++
  if (mic) release(mic)
  mic = null
}

export function play(pcm) {
  playCtx ??= new AudioContext({ sampleRate: 24000 })
  if (playCtx.state === 'suspended') playCtx.resume()
  const view = new DataView(pcm)
  const n = pcm.byteLength >> 1
  if (!n) return
  const buffer = playCtx.createBuffer(1, n, 24000)
  const ch = buffer.getChannelData(0)
  for (let i = 0; i < n; i++) ch[i] = view.getInt16(i * 2, true) / 0x8000
  const src = playCtx.createBufferSource()
  src.buffer = buffer
  src.connect(playCtx.destination)
  nextTime = Math.max(nextTime, playCtx.currentTime)
  src.start(nextTime)
  nextTime += buffer.duration
  playing.add(src)
  src.onended = () => playing.delete(src)
}

export function stopAll() {
  playing.forEach((src) => src.stop())
  playing.clear()
  nextTime = 0
}
