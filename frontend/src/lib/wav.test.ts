import { describe, expect, it } from "vitest";
import { encodeWav, mergeChunks } from "./wav";

// jsdom's Blob has no arrayBuffer(), so read through FileReader.
function blobBytes(blob: Blob): Promise<DataView> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(new DataView(reader.result as ArrayBuffer));
    reader.onerror = () => reject(reader.error);
    reader.readAsArrayBuffer(blob);
  });
}

async function readHeader(blob: Blob) {
  const view = await blobBytes(blob);
  const text = (o: number, n: number) => String.fromCharCode(...Array.from({ length: n }, (_, i) => view.getUint8(o + i)));
  return {
    riff: text(0, 4),
    wave: text(8, 4),
    channels: view.getUint16(22, true),
    sampleRate: view.getUint32(24, true),
    bits: view.getUint16(34, true),
    dataSize: view.getUint32(40, true),
    length: view.byteLength,
  };
}

describe("encodeWav", () => {
  it("writes a valid 16-bit mono PCM header at the given rate", async () => {
    const blob = encodeWav(new Float32Array([0, 0.5, -0.5, 1, -1]), 16000);
    const h = await readHeader(blob);
    expect(h.riff).toBe("RIFF");
    expect(h.wave).toBe("WAVE");
    expect(h.channels).toBe(1);
    expect(h.sampleRate).toBe(16000);
    expect(h.bits).toBe(16);
    expect(h.dataSize).toBe(10);
    expect(h.length).toBe(44 + 10);
    expect(blob.type).toBe("audio/wav");
  });

  it("clamps out-of-range samples instead of overflowing", async () => {
    const view = await blobBytes(encodeWav(new Float32Array([2, -2]), 8000));
    expect(view.getInt16(44, true)).toBe(0x7fff);
    expect(view.getInt16(46, true)).toBe(-0x8000);
  });
});

describe("mergeChunks", () => {
  it("concatenates captured chunks in order", () => {
    const merged = mergeChunks([new Float32Array([1, 2]), new Float32Array([3]), new Float32Array([4, 5])]);
    expect(Array.from(merged)).toEqual([1, 2, 3, 4, 5]);
  });
});
