// In-browser cough capture. Samples are captured with Web Audio and encoded as 16-bit
// mono WAV here, so the server never needs a transcoder (SPEC §5.1).
//
// Note: ScriptProcessorNode is deprecated in favour of AudioWorklet. It still works in
// every browser we target for the pilot; replace it when a worklet module is added.

export function mergeChunks(chunks: Float32Array[]): Float32Array {
  const total = chunks.reduce((n, c) => n + c.length, 0);
  const out = new Float32Array(total);
  let offset = 0;
  for (const c of chunks) {
    out.set(c, offset);
    offset += c.length;
  }
  return out;
}

export function encodeWav(samples: Float32Array, sampleRate: number): Blob {
  const bytesPerSample = 2;
  const dataSize = samples.length * bytesPerSample;
  const buffer = new ArrayBuffer(44 + dataSize);
  const view = new DataView(buffer);

  const writeString = (offset: number, s: string) => {
    for (let i = 0; i < s.length; i++) view.setUint8(offset + i, s.charCodeAt(i));
  };

  writeString(0, "RIFF");
  view.setUint32(4, 36 + dataSize, true);
  writeString(8, "WAVE");
  writeString(12, "fmt ");
  view.setUint32(16, 16, true); // PCM chunk size
  view.setUint16(20, 1, true); // PCM format
  view.setUint16(22, 1, true); // mono
  view.setUint32(24, sampleRate, true);
  view.setUint32(28, sampleRate * bytesPerSample, true);
  view.setUint16(32, bytesPerSample, true);
  view.setUint16(34, 16, true);
  writeString(36, "data");
  view.setUint32(40, dataSize, true);

  let offset = 44;
  for (let i = 0; i < samples.length; i++, offset += 2) {
    const s = Math.max(-1, Math.min(1, samples[i]));
    view.setInt16(offset, s < 0 ? s * 0x8000 : s * 0x7fff, true);
  }
  return new Blob([buffer], { type: "audio/wav" });
}

export interface ActiveRecording {
  stop: () => Promise<Blob>;
  cancel: () => void;
}

// Root-mean-square loudness of a block of samples, scaled to 0..1 for display.
// Speech and coughs sit well below full scale, so the gain makes small sounds visible.
export function rmsLevel(samples: Float32Array): number {
  if (samples.length === 0) return 0;
  let sum = 0;
  for (let i = 0; i < samples.length; i++) sum += samples[i] * samples[i];
  const rms = Math.sqrt(sum / samples.length);
  return Math.min(1, rms * 4);
}

export interface RecordingOptions {
  onTick?: (elapsedSeconds: number) => void;
  onAutoStop?: (blob: Blob) => void;
  onLevel?: (level: number) => void;
}

export async function startRecording(
  maxSeconds: number,
  { onTick, onAutoStop, onLevel }: RecordingOptions = {},
): Promise<ActiveRecording> {
  const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
  const ctx = new AudioContext();
  const source = ctx.createMediaStreamSource(stream);
  const processor = ctx.createScriptProcessor(4096, 1, 1);
  const analyser = ctx.createAnalyser();
  analyser.fftSize = 1024;
  const chunks: Float32Array[] = [];
  processor.onaudioprocess = (event) => {
    chunks.push(new Float32Array(event.inputBuffer.getChannelData(0)));
  };
  source.connect(processor);
  source.connect(analyser); // analyser only reads the signal; it does not feed the speakers
  processor.connect(ctx.destination);
  const levelBuffer = new Float32Array(analyser.fftSize);

  const started = Date.now();
  let result: Promise<Blob> | null = null;
  let timer = 0;

  const finish = (): Promise<Blob> => {
    if (!result) {
      const rate = ctx.sampleRate;
      window.clearInterval(timer);
      processor.disconnect();
      analyser.disconnect();
      source.disconnect();
      stream.getTracks().forEach((t) => t.stop());
      result = ctx.close().then(() => encodeWav(mergeChunks(chunks), rate));
    }
    return result;
  };

  timer = window.setInterval(() => {
    const elapsed = (Date.now() - started) / 1000;
    analyser.getFloatTimeDomainData(levelBuffer);
    onLevel?.(rmsLevel(levelBuffer));
    onTick?.(elapsed);
    if (elapsed >= maxSeconds) {
      finish().then((blob) => onAutoStop?.(blob));
    }
  }, 200);

  return {
    stop: finish,
    cancel: () => {
      void finish();
    },
  };
}
