// "How human is it": fifteen plain measurements of a loop, compared with the
// spread the same measurements have across real captured dancers.
import { qMul, qConj, qRot, vSub, vLen, vDot, clamp } from "../math.js";
import { JOINTS, I, qLog, yawOf, wrap } from "./body.js";
import { contacts } from "./feet.js";
const rng = (a) => { const s = [...a].sort((x, y) => x - y); return s[Math.floor(0.95 * (s.length - 1))] - s[Math.floor(0.05 * (s.length - 1))]; }, avg = (a) => a.reduce((s, v) => s + v, 0) / a.length, D = 180 / Math.PI;
export function measure(body, clip, spb = 0.5) {
  const fr = clip.frames, n = fr.length, fps = clip.PB / spb, F = fr.map((P) => body.fk(P)), H = body.leg;
  const sp = {}; for (const j of JOINTS) sp[j] = fr.map((P, i) => vLen(qLog(qMul(qConj(P.q[j] || I), fr[(i + 1) % n].q[j] || I))) * fps * D);
  const grp = (js) => avg(js.map((j) => Math.sqrt(avg(sp[j].map((v) => Math.min(v, 1500) ** 2)))));
  const still = avg(fr.map((_, i) => { const M = JOINTS.filter((j) => !/toes|sacro/.test(j)); return M.filter((j) => sp[j][i] < 8).length / M.length >= 0.6 ? 1 : 0; }));
  const yawRel = F.map((f) => wrap(yawOf(f.W.vt6) - yawOf(f.W.humanoid_root)) * D), up = (q) => qRot(q, [0, 1, 0]);
  const roll = F.map((f) => { const x = qRot(f.W.sacroiliac, [1, 0, 0]); return Math.asin(clamp(x[1], -1, 1)) * D; }), lean = F.map((f) => Math.acos(clamp(up(f.W.vt6)[1], -1, 1)) * D);
  const y = F.map((f) => f.C.humanoid_root[1]), mx = avg(F.map((f) => f.C.humanoid_root[0])), mz = avg(F.map((f) => f.C.humanoid_root[2])), tr = Math.sqrt(avg(F.map((f) => (f.C.humanoid_root[0] - mx) ** 2 + (f.C.humanoid_root[2] - mz) ** 2)));
  const knee = avg(F.flatMap((f) => ["l", "r"].map((s) => { const a = vSub(f.C[`${s}_knee`], f.C[`${s}_hip`]), b = vSub(f.C[`${s}_talocrural`], f.C[`${s}_knee`]); return Math.acos(clamp(vDot(a, b) / vLen(a) / vLen(b), -1, 1)) * D; })));
  // jerk of the hands, dimensionless
  const jerk = avg(["l", "r"].map((s) => { const w = F.map((f) => vSub(f.C[`${s}_radiocarpal`], f.C.vt6)), v = [], j = []; for (let i = 0; i < n; i++) { const a = w[i], b = w[(i + 1) % n], c = w[(i + 2) % n], d = w[(i + 3) % n]; v.push(vLen(vSub(b, a)) * fps); j.push(Math.hypot(...[0, 1, 2].map((k) => d[k] - 3 * c[k] + 3 * b[k] - a[k])) * fps ** 3); } return Math.log10((avg(j.map((x) => x * x)) + 1) / (avg(v.map((x) => x * x)) + 0.02)); }));
  // twinning: do both arms do the same thing at the same time?
  const twin = (() => { const e = F.map((f) => { const g = (s, k) => { const q = qConj(f.W.vt6), v = qRot(q, vSub(f.C[`${s}_radiocarpal`], f.C[`${s}_shoulder`])); return k ? [-v[0], v[1], v[2]] : v; }; return [g("l", 0), g("r", 1)]; }); const ml = [0, 1, 2].map((k) => avg(e.map((x) => x[0][k]))), mr = [0, 1, 2].map((k) => avg(e.map((x) => x[1][k]))); let ab = 0, aa = 1e-4, bb = 1e-4; for (const [l, r] of e) for (let k = 0; k < 3; k++) { const a = l[k] - ml[k], b = r[k] - mr[k]; ab += a * b; aa += a * a; bb += b * b; } return ab / Math.sqrt(aa * bb); })();
  const balls = { l: F.map((f) => f.C.l_toes), r: F.map((f) => f.C.r_toes) }, C = contacts(balls, fps, body.rest.l_toes[1]); let sl = 0, sc = 0, air = 0;
  for (const s of ["l", "r"]) for (let i = 0; i < n; i++) if (C[s][i] && C[s][(i + 1) % n]) { sl += Math.hypot(balls[s][(i + 1) % n][0] - balls[s][i][0], balls[s][(i + 1) % n][2] - balls[s][i][2]) * 1000; sc++; }
  const heel = rng(F.flatMap((f) => ["l", "r"].map((s) => Math.asin(clamp(-qRot(f.W[`${s}_talocrural`], [0, 0, 1])[1], -1, 1)) * D)));
  return { hips: Math.log10(grp(["humanoid_root"]) + 5), spine: Math.log10(grp(["vl5", "vl1", "vt6"]) + 2), head: Math.log10(grp(["vc4", "skullbase"]) + 2), arms: Math.log10(grp(["l_shoulder", "r_shoulder", "l_elbow", "r_elbow"]) + 10), legs: Math.log10(grp(["l_hip", "r_hip", "l_knee", "r_knee"]) + 10),
    counter: rng(yawRel), roll: rng(roll), bounce: rng(y) / H, travel: tr / H, lean: avg(lean), knee, heel, twin, still, jerk, slide_mm: sc ? sl / sc : 0 };
}
const SKIP = new Set(["slide_mm"]);
export function reference(ms) { const o = {}; for (const k of Object.keys(ms[0])) { if (SKIP.has(k)) continue; const v = ms.map((m) => m[k]).sort((a, b) => a - b), med = v[v.length >> 1], mad = v.map((x) => Math.abs(x - med)).sort((a, b) => a - b)[v.length >> 1] * 1.4826; const sd = Math.sqrt(avg(v.map((x) => (x - avg(v)) ** 2))); o[k] = [med, Math.max(mad, sd * 0.6, 1e-3)]; } return o; }
/** Distance from real dancers: 0 is the middle of them, about 1 is an ordinary one, 3 is the cap. */
export const distance = (m, ref) => avg(Object.entries(ref).map(([k, [c, s]]) => Math.min(4, Math.abs(m[k] - c) / s)));
