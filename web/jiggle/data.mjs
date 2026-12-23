// Reads the files export_lab.py writes.
const KIND = { f4: Float32Array, u4: Uint32Array, u1: Uint8Array };
export function readBody(buf) {
  const n = new DataView(buf).getUint32(0, true), head = JSON.parse(new TextDecoder().decode(new Uint8Array(buf, 4, n))), base = 4 + n;
  for (const [k, [t, at, size]] of Object.entries(head.arrays)) head[k] = new KIND[t](buf, base + at, size);
  return head;
}
export function readClip(buf, joints, move, sex) {
  let o = 0; const d = new DataView(buf);
  for (const who of ['female', 'male']) {
    const frames = d.getUint32(o, true), root = new Float32Array(buf, o + 4, 3 * frames), quats = new Float32Array(buf, o + 4 + 12 * frames, 4 * joints.length * frames);
    if (who === sex) return { joints, frames, root, quats, beats: move.beats };
    o += 4 + 12 * frames + 16 * joints.length * frames;
  }
}
