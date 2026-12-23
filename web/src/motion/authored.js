// The hand-written moves, two ways: exactly as the reels bake them today, and rebuilt.
import { sample } from "../moves.js";
import { solveArms, applyReach } from "../ik.js";
import { weightShift, pocket, stabiliseHead } from "../style.js";
import { quatFromEuler, qMul, qConj, qSlerp, clamp } from "../math.js";
import { JOINTS, I, qLog, qExp, qn, mix, clone, at, axis, twistY } from "./body.js";
import { plantFeet } from "./feet.js";
const toQ = (pose, root) => { const q = {}; for (const n of JOINTS) { const e = pose[n]; if (e) q[n] = quatFromEuler(e[0], e[1], e[2]); } if (root[3]) q.humanoid_root = qMul(quatFromEuler(0, root[3], 0), q.humanoid_root || I); return { p: root.slice(0, 3), q }; };
/** Today's reel bake (moves.mjs): sample, clamp, reach, drop to the floor. Nothing else. */
export function asBaked(skel, lib, id, PB = 24, scale = 1.15) {
  const mv = lib.get(id), beats = mv.beats * 2, frames = [];
  for (let f = 0; f < beats * PB; f++) { const t = f / PB, s = sample(lib, mv, t % mv.beats, t >= mv.beats, scale), pose = { ...s.pose }, root = [...s.root]; skel.clampPose(pose);
    if (s.reach && s.reach.w > 0) applyReach(pose, solveArms(skel, pose, root, s.reach), Math.min(1, s.reach.w)); root[1] += skel.plant(pose, root).dy; frames.push(toQ(pose, root)); }
  return { beats, PB, frames };
}
// how far each part trails the hips, in units of the `overlap` gene
const LAG = { humanoid_root: 0, sacroiliac: 0, vl5: 0.4, vl1: 0.8, vt6: 1.2, vc4: 1.5, skullbase: 1.9, sternoclavicular: 1.4, shoulder: 1.6, elbow: 2.2, radiocarpal: 2.9, hip: 0, knee: 0, talocrural: 0 };
export const GENES = { // name: [low, high, start]
  overlap: [0, 0.1, 0.05], round: [0, 1, 0.7], amp: [0.8, 1.35, 1.1], armAmp: [0.7, 1.3, 1.05], stance: [6, 30, 16], pocket: [0, 26, 12], pocketAt: [0, 0.5, 0], sway: [0, 1.6, 0.8], counter: [0, 1.6, 0.8], hipDx: [0, 0.09, 0.04],
  spring: [0.7, 2.4, 1.3], damp: [0.45, 1, 0.65], twin: [0, 0.12, 0.05], donor: [0, 1.2, 0.6], donorHips: [0, 1.2, 0.6], donorArms: [0, 0.5, 0.15], head: [0, 0.9, 0.5] };
export const START = Object.fromEntries(Object.entries(GENES).map(([k, v]) => [k, v[2]]));
/** Keys to a flowing curve: Hermite with zero slope only where the motion truly turns. */
function flow(lib, mv, t, mir, round) {
  const keys = mir ? lib.mirrored[mv.id] : mv.keys, L = mv.beats; const other = mir ? mv.keys : lib.mirrored[mv.id];
  let i = 0; while (i < keys.length - 2 && keys[i + 1].t <= t) i++;
  const a = keys[i], b = keys[i + 1] ?? keys[i], z = i > 0 ? keys[i - 1] : { ...other.at(-2), t: other.at(-2).t - L }, c = i + 2 < keys.length ? keys[i + 2] : { ...other[1], t: other[1].t + L };
  const h = b.t - a.t || 1, u = clamp((t - a.t) / h, 0, 1), names = new Set([a, b, z, c].flatMap((k) => Object.keys(k.pose))), out = {};
  const h00 = 2 * u ** 3 - 3 * u * u + 1, h10 = u ** 3 - 2 * u * u + u, h01 = 1 - h00, h11 = u ** 3 - u * u;
  for (const j of names) { const Z = [0, 0, 0, 0], g = (k) => k.pose[j] ?? Z, va = g(a); out[j] = Array.from({ length: j === "root" ? 4 : 3 }, (_, k) => { const p0 = g(z)[k], p1 = va[k] ?? 0, p2 = g(b)[k], p3 = g(c)[k], d0 = (p1 - p0) / Math.max(1e-6, a.t - z.t), d1 = (p2 - p1) / h, d2 = (p3 - p2) / Math.max(1e-6, c.t - b.t);
    const m = (x, y) => (x * y <= 0 ? 0 : (2 * x * y) / (x + y)) * round * 1.3; return h00 * p1 + h10 * h * m(d0, d1) + h01 * p2 + h11 * h * (b.hit ? 0 : m(d1, d2)); }); }
  return out;
}
/** Move the pelvis under feet that stay where the move put them: hips lead, legs answer. */
function hold(body, frames, raw) { frames.forEach((P, f) => { const l = raw[f].lift, bare = clone(P); bare.q.humanoid_root = raw[f].root0; const F0 = body.fk(bare), feet = ["l", "r"].map((s) => [F0.C[`${s}_talocrural`], F0.W[`${s}_talocrural`]]);
    P.p[0] += l[0]; P.p[2] += l[2]; P.p[1] += Math.min(0.01, l[1] - 0.02); const F = body.fk(P); ["l", "r"].forEach((s, i) => { F.W[`${s}_talocrural`] = feet[i][1]; body.limb(P, F, `${s}_hip`, `${s}_knee`, `${s}_talocrural`, feet[i][0]); }); }); }
const lcm = (a, b) => { let x = a, y = b; while (y) [x, y] = [y, x % y]; return a * b / x; };
/** The rebuilt move. donor: a captured clip on this body whose hips, spine and shoulders lend their life. */
export function rebuilt(body, skel, lib, id, g, donor = null, PB = 24, spb = 0.5) {
  const mv = lib.get(id), L = mv.beats, own = Math.max(4, L * 2), beats = donor ? lcm(own, donor.beats) : own, n = beats * PB, // long enough for the donor to come round too
    turn = mv.family === "turn", raw = [];
  const jointAt = (t, lag) => { let x = ((t - lag) % (L * 2) + L * 2) % (L * 2); return flow(lib, mv, x % L, x >= L, g.round); };
  const full = !["groove"].includes(mv.family), arms = /shoulder|elbow|radiocarpal|sterno/;
  let yawBase = 0;
  for (let f = 0; f < n; f++) {
    const t = f / PB, base = jointAt(t, 0), pose = {}, cache = new Map();
    for (const j of JOINTS) { const s = j.replace(/^[lr]_/, ""), side = j[0] === "r" && j[1] === "_" ? g.twin : 0, lag = (LAG[s] ?? 0) * g.overlap + (arms.test(j) ? side : 0), k = Math.round(lag * 200); if (!cache.has(k)) cache.set(k, k ? jointAt(t, k / 200) : base); const v = cache.get(k)[j]; if (v) pose[j] = v.map((x) => x * (arms.test(j) ? g.armAmp : g.amp)); }
    const root = (base.root || [0, 0, 0, 0]).slice(); const add = (l) => { for (const [j, v] of Object.entries(l.pose)) { const o = (pose[j] ||= [0, 0, 0]); for (let k = 0; k < 3; k++) o[k] += v[k]; } for (let k = 0; k < 3; k++) root[k] += l.root[k]; };
    const st = g.stance; add({ pose: { l_hip: [-st / 2, 0, 0], r_hip: [-st / 2, 0, 0], l_knee: [st, 0, 0], r_knee: [st, 0, 0], l_talocrural: [-st * 0.5, 0, 0], r_talocrural: [-st * 0.5, 0, 0], vl5: [st * 0.2, 0, 0] }, root: [0, 0, 0] });
    if (!turn) add(weightShift(t, g.sway * (full ? 1 : 0.6), g.counter, 0.5, g.hipDx)); add(pocket(t, g.pocket * (full ? 1 : 0.5), g.pocketAt, 1.5));
    if (g.head) stabiliseHead(pose, g.head); skel.clampPose(pose);
    const s0 = sample(lib, mv, t % L, t % (2 * L) >= L, 1); if (s0.reach && s0.reach.w > 0) applyReach(pose, solveArms(skel, pose, root, s0.reach), Math.min(1, s0.reach.w));
    const P = toQ(pose, root); P.root0 = P.q.humanoid_root || I; if (turn && root[3]) P.yaw = root[3]; raw.push(P);
  }
  // life from a real dancer: their departure from their own average pose, added on top
  if (donor && !turn && (g.donor || g.donorArms || g.donorHips)) { const mean = {}, D = Array.from({ length: n }, (_, f) => at(donor, f / PB)); for (const j of JOINTS) { let r = D[0].q[j] || I, acc = [0, 0, 0, 0]; for (const d of D) { const q = d.q[j] || I, s = q[0] * r[0] + q[1] * r[1] + q[2] * r[2] + q[3] * r[3] < 0 ? -1 : 1; for (let k = 0; k < 4; k++) acc[k] += s * q[k]; } mean[j] = qn(acc); }
    const w = { vl5: 1, vl1: 1, vt6: 1, vc4: 0.7, skullbase: 0.7, l_sternoclavicular: 0.8, r_sternoclavicular: 0.8 }; const mp = [0, 1, 2].map((k) => D.reduce((s, d) => s + d.p[k], 0) / n), cap = (v, m) => v / Math.max(1, Math.abs(v) / m);
    raw.forEach((P, f) => { for (let k = 0; k < 3; k++) P.lift = P.lift || [0, 0, 0], P.lift[k] = cap((D[f].p[k] - mp[k]) * g.donorHips, k === 1 ? 0.12 : 0.1); for (const j of JOINTS) { const a = j === "humanoid_root" ? g.donorHips : w[j] ? w[j] * g.donor : /shoulder|elbow|radiocarpal/.test(j) ? g.donorArms : 0; if (a) P.q[j] = qMul(P.q[j] || I, qExp(qLog(qMul(qConj(mean[j]), D[f].q[j] || I)).map((v) => cap(v * a, 0.6)))); } }); }
  // springs in rotation space, run round the loop until it repeats exactly
  const dt = spb / PB, S = {}; const F0 = { vl5: 5, vl1: 4.4, vt6: 4, vc4: 3.6, skullbase: 3.2, sternoclavicular: 4.2, shoulder: 3.6, elbow: 3.2, radiocarpal: 2.7 };
  const frames = raw.map(clone); for (const j of JOINTS) { const f0 = F0[j.replace(/^[lr]_/, "")]; if (!f0) continue; const w = 2 * Math.PI * f0 * g.spring, z = g.damp; let q = raw[0].q[j] || I, v = [0, 0, 0]; const sub = 3, h = dt / sub; for (let lap = 0; lap < 3; lap++) for (let f = 0; f < n; f++) { const T = raw[f].q[j] || I; for (let k = 0; k < sub; k++) { const e = qLog(qMul(qConj(q), T)); for (let i = 0; i < 3; i++) v[i] += h * (w * w * e[i] - 2 * z * w * v[i]); q = qn(qMul(q, qExp(v.map((x) => x * h)))); } if (lap === 2) frames[f].q[j] = q; } }
  // stand on the floor, then plant
  for (const P of frames) { const F = body.fk(P), low = Math.min(F.C.l_toes[1], F.C.r_toes[1]); P.p[1] += body.rest.l_toes[1] - low; }
  if (raw[0].lift) hold(body, frames, raw);
  // keep some of the drop: average height would otherwise follow the straighter leg only
  const r = plantFeet(body, frames, PB / spb, { flat: 0.4 }); return { beats, PB, frames, contact: r.contact };
}
