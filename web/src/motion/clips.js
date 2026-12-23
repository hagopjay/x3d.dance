// Clips on disk: positions in tenths of a millimetre and quaternions as 16-bit
// integers, base64. One clip is { beats, PB (poses per beat), p, q }.
import { JOINTS } from "./body.js";
const enc = (a) => { const b = new Uint8Array(Int16Array.from(a).buffer); let s = ""; for (let i = 0; i < b.length; i += 8192) s += String.fromCharCode(...b.subarray(i, i + 8192)); return btoa(s); };
const dec = (s) => { const b = atob(s), u = new Uint8Array(b.length); for (let i = 0; i < b.length; i++) u[i] = b.charCodeAt(i); return new Int16Array(u.buffer); };
export const pack = (c) => ({ beats: c.beats, PB: c.PB, p: enc(c.frames.flatMap((f) => f.p.map((v) => Math.round(v * 10000)))), q: enc(c.frames.flatMap((f) => JOINTS.flatMap((n) => (f.q[n] || [0, 0, 0, 1]).map((v) => Math.round(v * 32767))))) });
export function unpack(c) { const p = dec(c.p), q = dec(c.q), k = JOINTS.length, frames = []; for (let i = 0; i < p.length / 3; i++) { const Q = {}; JOINTS.forEach((n, m) => { const o = (i * k + m) * 4; Q[n] = [q[o] / 32767, q[o + 1] / 32767, q[o + 2] / 32767, q[o + 3] / 32767]; }); frames.push({ p: [p[i * 3] / 1e4, p[i * 3 + 1] / 1e4, p[i * 3 + 2] / 1e4], q: Q }); } return { beats: c.beats, PB: c.PB, frames }; }
