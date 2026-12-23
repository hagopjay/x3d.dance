// A compact body for motion work. The HAnim skeletons have 146 joints; dance uses
// about 23 of them. This keeps those, with every unposed joint folded into its
// nearest posed ancestor, so forward kinematics is exact and quick enough to
// evolve with. Pose = { p:[x,y,z], q:{joint:[x,y,z,w]} }: p is the pelvis offset
// from rest in metres; q are local rotations, so they drop straight into HAnimJoint.
import { qMul, qRot, qConj, qSlerp, vAdd, vSub, vScale, vDot, vCross, vLen, vNorm, clamp } from "../math.js";
export const JOINTS = ["humanoid_root", "sacroiliac", "vl5", "vl1", "vt6", "vc4", "skullbase",
  ...["l", "r"].flatMap((s) => ["sternoclavicular", "shoulder", "elbow", "radiocarpal", "hip", "knee", "talocrural"].map((j) => `${s}_${j}`)),
  "l_toes", "r_toes"];
export const I = [0, 0, 0, 1];
export const qn = (q) => { const l = Math.hypot(...q) || 1; return q.map((v) => v / l); };
export const axis = (a, ang) => { const s = Math.sin(ang / 2); return [a[0] * s, a[1] * s, a[2] * s, Math.cos(ang / 2)]; };
export const qLog = (q) => { let [x, y, z, w] = q; if (w < 0) { x = -x; y = -y; z = -z; w = -w; } const s = Math.hypot(x, y, z); if (s < 1e-9) return [2 * x, 2 * y, 2 * z]; const k = 2 * Math.atan2(s, w) / s; return [x * k, y * k, z * k]; };
export const qExp = (v) => { const a = vLen(v); if (a < 1e-9) return qn([v[0] / 2, v[1] / 2, v[2] / 2, 1]); return axis(vScale(v, 1 / a), a); };
export const between = (a, b) => { const u = vNorm(a), v = vNorm(b), d = vDot(u, v); if (d < -0.99999) { const x = Math.abs(u[0]) < 0.9 ? [1, 0, 0] : [0, 1, 0]; return axis(vNorm(vCross(u, x)), Math.PI); } const c = vCross(u, v); return qn([...c, 1 + d]); };
export const yawOf = (q) => { const f = qRot(q, [0, 0, 1]); return Math.atan2(f[0], f[2]); };
export const twistY = (q) => 2 * Math.atan2(q[1], q[3]);
const wrap = (a) => Math.atan2(Math.sin(a), Math.cos(a));
export { wrap };

export class Body {
  constructor(skel) { // skel: web/data/skeleton_*.json
    this.name = skel.name; const J = Object.fromEntries(skel.joints.map((j) => [j.name, j])); this.J = J;
    const real = (n) => n.endsWith("_toes") ? n[0] + "_metatarsophalangeal_2" : n;
    this.rest = {}; this.par = {};
    const set = new Set(JOINTS.filter((n) => !n.endsWith("_toes")));
    for (const n of JOINTS) { this.rest[n] = J[real(n)].center; let p = J[real(n)].parent; while (p && !set.has(p)) p = J[p].parent; this.par[n] = p || null; }
    const R = this.rest, L = (a, b) => vLen(vSub(R[a], R[b]));
    this.leg = L("l_hip", "l_knee") + L("l_knee", "l_talocrural"); this.arm = L("l_shoulder", "l_elbow") + L("l_elbow", "l_radiocarpal");
    this.height = R.skullbase[1] * 1.12;
    this.tip = {}; for (const s of ["l", "r"]) { this.tip[s] = (J[`${s}_tarsal_distal_interphalangeal_2`] || J[real(s + "_toes")]).center; }
    this.lim = {}; for (const n of JOINTS) if (J[n]?.llimit) this.lim[n] = [J[n].llimit, J[n].ulimit];
    // where the floor is under each foot: heel sits behind the ankle at the sole
    this.sole = Math.min(this.tip.l[1], R.l_toes[1]);
  }
  fk(P) {
    const W = {}, C = {}, R = this.rest;
    for (const n of JOINTS) { const p = this.par[n], q = P.q[n] || I; if (!p) { W[n] = q; C[n] = vAdd(R[n], P.p); } else { W[n] = q === I ? W[p] : qMul(W[p], q); C[n] = vAdd(C[p], qRot(W[p], vSub(R[n], R[p]))); } }
    return { W, C };
  }
  at(F, joint, restPoint) { return vAdd(F.C[joint], qRot(F.W[joint], vSub(restPoint, this.rest[joint]))); }
  /** Two-bone IK that keeps the bend plane the pose already has. swivel (rad) turns the bend about the limb. */
  limb(P, F, a, b, c, target, { keepEnd = true, swivel = 0, stretch = 0.999 } = {}) {
    const R = this.rest, S = F.C[a], pw = F.W[this.par[a]];
    const L1 = vLen(vSub(R[b], R[a])), L2 = vLen(vSub(R[c], R[b]));
    let dv = vSub(target, S); const d = clamp(vLen(dv), Math.abs(L1 - L2) + 0.02, (L1 + L2) * stretch), u = vNorm(dv);
    const oldU = vNorm(vSub(F.C[c], S)); let pole = vSub(F.C[b], S); pole = vSub(pole, vScale(oldU, vDot(pole, oldU)));
    if (vLen(pole) < 0.012) pole = vAdd(vScale(pole, 1), vScale(qRot(pw, a.endsWith("hip") ? [0, 0, 1] : [0, -0.3, -1]), 0.012 - vLen(pole)));
    pole = qRot(between(oldU, u), pole); if (swivel) pole = qRot(axis(u, swivel), pole);
    pole = vNorm(vSub(pole, vScale(u, vDot(pole, u))));
    const x = (L1 * L1 - L2 * L2 + d * d) / (2 * d), h = Math.sqrt(Math.max(0, L1 * L1 - x * x));
    const E = vAdd(vAdd(S, vScale(u, x)), vScale(pole, h)), T = vAdd(S, vScale(u, d)), end = F.W[c];
    // swing each bone the short way onto its new direction: twist (and so the hinge) is carried along
    const wa = qMul(between(vSub(F.C[b], S), vSub(E, S)), F.W[a]);
    const wb0 = qMul(wa, P.q[b] || I), wb = qMul(between(qRot(wb0, vSub(R[c], R[b])), vSub(T, E)), wb0);
    P.q[a] = qMul(qConj(pw), wa); P.q[b] = qMul(qConj(wa), wb); if (keepEnd) P.q[c] = qMul(qConj(wb), end);
    F.W[a] = wa; F.W[b] = wb; F.C[b] = E; F.C[c] = T; if (!keepEnd) F.W[c] = qMul(wb, P.q[c] || I);
    return vLen(vSub(target, T));
  }
}
export const clone = (P) => ({ p: P.p.slice(), q: Object.fromEntries(Object.entries(P.q).map(([k, v]) => [k, v.slice()])) });
export const mix = (A, B, t) => { const o = { p: A.p.map((v, i) => v + (B.p[i] - v) * t), q: {} }; for (const n of JOINTS) if (A.q[n] || B.q[n]) o.q[n] = qSlerp(A.q[n] || I, B.q[n] || I, t); return o; };
const swap = (n) => n.startsWith("l_") ? "r_" + n.slice(2) : n.startsWith("r_") ? "l_" + n.slice(2) : n;
export const mirror = (P) => ({ p: [-P.p[0], P.p[1], P.p[2]], q: Object.fromEntries(Object.entries(P.q).map(([n, q]) => [swap(n), [q[0], -q[1], -q[2], q[3]]])) });
/** A clip is F poses over `beats` beats, looping: frame F is frame 0 again. */
export function at(clip, beat) { const F = clip.frames.length; let x = (((beat / clip.beats) % 1) + 1) % 1 * F; const i = Math.floor(x); return mix(clip.frames[i % F], clip.frames[(i + 1) % F], x - i); }
