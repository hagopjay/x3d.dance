// Two ways to make a move that nobody wrote.
//   breed():    organic. One dancer's legs, another's arms, one spine between them.
//   robotize(): machine. Any move cut into hits, holds and pops on a grid.
import { qMul, qConj, qRot, qSlerp, vAdd, vSub, vScale, vLen, vNorm, clamp } from "../math.js";
import { JOINTS, I, at, qLog, qExp, qn, clone, mirror, axis } from "./body.js";
import { plantFeet, smooth } from "./feet.js";
const ARMS = /shoulder|elbow|radiocarpal|sternoclavicular/, SPINE = ["vl5", "vl1", "vt6"], HEAD = ["vc4", "skullbase"];
export const meanPose = (clip) => { const m = {}; for (const j of JOINTS) { const r = clip.frames[0].q[j] || I, a = [0, 0, 0, 0]; for (const f of clip.frames) { const q = f.q[j] || I, s = q[0] * r[0] + q[1] * r[1] + q[2] * r[2] + q[3] * r[3] < 0 ? -1 : 1; for (let k = 0; k < 4; k++) a[k] += s * q[k]; } m[j] = qn(a); } return m; };
/** Keep wrists and elbows out of the body: pushed to the surface of the torso and thighs. */
export function clearBody(body, frames) {
  const seg = [["sacroiliac", "vt6", 0.155], ["l_hip", "l_knee", 0.1], ["r_hip", "r_knee", 0.1], ["vc4", "skullbase", 0.15]]; let hits = 0; const n = frames.length;
  for (const s of ["l", "r"]) { const push = frames.map((P) => { const F = body.fk(P), w = F.C[`${s}_radiocarpal`]; let d = [0, 0, 0]; for (const [a, b, r] of seg) { const A = F.C[a], B = F.C[b], ab = vSub(B, A), t = clamp(((w[0] - A[0]) * ab[0] + (w[1] - A[1]) * ab[1] + (w[2] - A[2]) * ab[2]) / (vLen(ab) ** 2), -0.1, a === "vc4" ? 1.9 : 1.15), c = vAdd(A, vScale(ab, t)), v = vSub(w, c), l = vLen(v); if (l < r) { d = vAdd(d, vScale(l > 1e-3 ? vScale(v, 1 / l) : qRot(F.W[a], [0, 0, 1]), r - l)); } } return d; });
    if (!push.some((d) => vLen(d) > 0.004)) continue; hits += push.filter((d) => vLen(d) > 0.004).length; const sm = [0, 1, 2].map((k) => smooth(push.map((d) => d[k]), 3, true));
    for (let f = 0; f < n; f++) { const d = [0, 1, 2].map((k) => Math.abs(sm[k][f]) > Math.abs(push[f][k]) ? sm[k][f] : push[f][k] * 0.6 + sm[k][f] * 0.4); if (vLen(d) < 1e-4) continue; const P = frames[f], F = body.fk(P); body.limb(P, F, `${s}_shoulder`, `${s}_elbow`, `${s}_radiocarpal`, vAdd(F.C[`${s}_radiocarpal`], d)); } }
  return hits;
}
export const BREED = { mix: [0, 1], lag: [-0.12, 0.2], armAmp: [0.8, 1.35], hipAmp: [0.85, 1.3], legAmp: [0.9, 1.15] };
export function breed(body, legs, arms, g, { PB = 16, spb = 0.5 } = {}) {
  const N = Math.max(legs.beats, Math.min(16, arms.beats)), n = N * PB, A0 = g.mirrorLegs ? { ...legs, frames: legs.frames.map(mirror) } : legs, B0 = g.mirrorArms ? { ...arms, frames: arms.frames.map(mirror) } : arms, ma = meanPose(A0), mb = meanPose(B0), frames = [];
  const grow = (q, m, k) => k === 1 ? q : qMul(m, qExp(vScale(qLog(qMul(qConj(m), q)), k)));
  for (let f = 0; f < n; f++) { const t = f / PB, a = at(A0, t), b = at(B0, t + (g.shift || 0) - g.lag), P = { p: a.p.slice(), q: {} };
    for (const j of JOINTS) { const qa = a.q[j] || I, qb = b.q[j] || I; P.q[j] = ARMS.test(j) ? grow(qb, mb[j], g.armAmp) : SPINE.includes(j) ? grow(qSlerp(qa, qb, g.mix), qSlerp(ma[j], mb[j], g.mix), g.hipAmp) : HEAD.includes(j) ? qSlerp(qa, qb, 0.6) : /hip|knee/.test(j) ? grow(qa, ma[j], g.legAmp) : qa; }
    frames.push(P); }
  clearBody(body, frames); const r = plantFeet(body, frames, PB / spb); return { beats: N, PB, frames, contact: r.contact };
}
export const ROBOT = { grid: 0.5, snap: 0.16, pop: 0.16, ring: 7, stagger: 0.06, legs: 1 };
export function robotize(body, clip, o = {}, { PB = 24, spb = 0.5 } = {}) {
  const g = { ...ROBOT, ...o }, N = clip.beats, n = N * PB, frames = [], order = (j) => ARMS.test(j) ? (/shoulder|sterno/.test(j) ? 1 : /elbow/.test(j) ? 2 : 3) : HEAD.includes(j) ? 2 : SPINE.includes(j) ? 1 : 0;
  // each part arrives a hair after the one before it, then rings like a struck beam
  const sampleAt = (t, d, grid) => { const x = t - d, k = Math.floor(x / grid), into = x - k * grid, go = grid - g.snap, u = clamp((into - go) / g.snap, 0, 1), e = u * u * u; return { a: k * grid, b: (k + 1) * grid, e, since: into, prev: (k - 1) * grid }; };
  for (let f = 0; f < n; f++) { const t = f / PB, P = { p: [0, 0, 0], q: {} }, cache = {};
    for (const j of JOINTS) { const s = sampleAt(t, order(j) * g.stagger, g.grid), key = order(j); const C = (cache[key] ||= [at(clip, s.a), at(clip, s.b), at(clip, s.prev)]); let q = qSlerp(C[0].q[j] || I, C[1].q[j] || I, s.e);
      if (s.e === 0 && g.pop && !/hip|knee|talo|toes|humanoid/.test(j)) { const d = qLog(qMul(qConj(C[2].q[j] || I), C[0].q[j] || I)), k = g.pop * Math.exp(-g.ring * s.since) * Math.sin(2 * Math.PI * 3.2 * s.since); q = qMul(q, qExp(d.map((v) => clamp(v * k, -0.25, 0.25)))); }
      P.q[j] = q; }
    const s = sampleAt(t, 0, g.grid), a = at(clip, s.a).p, b = at(clip, s.b).p; P.p = a.map((v, i) => v + (b[i] - v) * s.e); P.e = s.e; frames.push(P); }
  for (const P of frames) if (P.e > 0 && P.e < 1) { const F = body.fk(P); for (const s of ["l", "r"]) { const c = F.C[`${s}_talocrural`]; body.limb(P, F, `${s}_hip`, `${s}_knee`, `${s}_talocrural`, [c[0], c[1] + 0.02 * Math.sin(Math.PI * P.e), c[2]]); } }
  const r = plantFeet(body, frames, PB / spb, { ease: 0.02 }); return { beats: N, PB, frames, contact: r.contact };
}
