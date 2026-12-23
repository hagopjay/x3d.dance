// The capture-point witness the playbook asked for (W6). A dancer may lean, glide
// or fly, as long as the next foot can still catch them. XCoM = CoM + v / w0 (Hof
// 2005); a loop holds its balance if XCoM keeps coming back over the feet.
import { vSub, vAdd, vScale, vLen, clamp } from "../math.js";
const MASS = [["humanoid_root", "vl1", 0.5, 0.28], ["vt6", "vc4", 0.3, 0.27], ["skullbase", "skullbase", 0, 0.08], ...["l", "r"].flatMap((s) => [[`${s}_shoulder`, `${s}_elbow`, 0.44, 0.028], [`${s}_elbow`, `${s}_radiocarpal`, 0.6, 0.022], [`${s}_hip`, `${s}_knee`, 0.43, 0.1], [`${s}_knee`, `${s}_talocrural`, 0.43, 0.047], [`${s}_talocrural`, `${s}_toes`, 0.5, 0.014]])];
const segDist = (p, a, b) => { const x = b[0] - a[0], z = b[2] - a[2], t = clamp(((p[0] - a[0]) * x + (p[2] - a[2]) * z) / (x * x + z * z || 1), 0, 1); return Math.hypot(p[0] - a[0] - x * t, p[2] - a[2] - z * t); };
export function balance(body, clip, spb = 0.5) {
  const n = clip.frames.length, fps = clip.PB / spb, F = clip.frames.map((P) => body.fk(P));
  const com = F.map((f) => { let c = [0, 0, 0], m = 0; for (const [a, b, t, w] of MASS) { c = vAdd(c, vScale(vAdd(vScale(f.C[a], 1 - t), vScale(f.C[b], t)), w)); m += w; } c = vScale(c, 1 / m); return c; });
  // a foot that slides or pivots still holds you up, so support is judged by height alone
  const C = Object.fromEntries(["l", "r"].map((s) => [s, F.map((f) => Math.min(f.C[`${s}_toes`][1] - body.rest[`${s}_toes`][1], f.C[`${s}_talocrural`][1] - body.rest[`${s}_talocrural`][1]) < 0.04)]));
  const off = com.map((c, i) => { const v = vScale(vSub(com[(i + 1) % n], com[(i - 1 + n) % n]), fps / 2), w = Math.sqrt(9.81 / Math.max(0.4, c[1])), x = [c[0] + v[0] / w, 0, c[2] + v[2] / w], pts = ["l", "r"].filter((s) => C[s][i]).flatMap((s) => [F[i].C[`${s}_toes`], F[i].C[`${s}_talocrural`]]); if (!pts.length) return null; let d = Infinity; for (let a = 0; a < pts.length; a++) for (let b = a; b < pts.length; b++) d = Math.min(d, segDist(x, pts[a], pts[b])); return d; });
  // longest time the capture point stays more than a hand (12 cm) from the line of the feet
  let worst = 0, run = 0; for (let i = 0; i < 2 * n; i++) { const d = off[i % n]; run = d === null || d > 0.12 ? run + 1 : 0; worst = Math.max(worst, Math.min(run, n)); }
  const ok = off.filter((d) => d !== null); return { away_s: worst / fps, mean_cm: 100 * ok.reduce((s, v) => s + v, 0) / Math.max(1, ok.length), caught: ok.filter((d) => d <= 0.12).length / n };
}
