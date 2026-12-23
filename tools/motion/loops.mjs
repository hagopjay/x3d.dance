// From a capture to a loop that sits on the beat: find the dancer's own pulse,
// find a stretch that returns to where it began, warp time so footfalls land on
// the grid, close the seam, take out the drift, then plant the feet again.
import { qMul, qRot, qConj, qSlerp, vAdd, vSub, vScale, vLen, clamp } from "../../web/src/math.js";
import { axis, JOINTS, I, mix, clone, qLog, qExp, yawOf, wrap } from "../../web/src/motion/body.js";
import { contacts, plantFeet, ground, smooth } from "../../web/src/motion/feet.js";
export function pulse(body, frames, fps, { lo = 0.36, hi = 0.68 } = {}) {
  const F = frames.map((P) => body.fk(P)), n = F.length, balls = { l: F.map((f) => f.C.l_toes), r: F.map((f) => f.C.r_toes) };
  const C = contacts(balls, fps, body.rest.l_toes[1], { loop: false, h: 0.05, v: 0.5 }), strikes = [];
  for (const s of ["l", "r"]) for (let i = 1; i < n; i++) if (C[s][i] && !C[s][i - 1]) { let v = 0; for (let k = 1; k < 8 && i - k >= 0; k++) v = Math.max(v, balls[s][i - k][1] - balls[s][i][1]); strikes.push({ t: i / fps, w: 0.4 + Math.min(1, v / 0.08), s }); }
  const y = smooth(F.map((f) => f.C.humanoid_root[1]), 3, false); for (let i = 2; i < n - 2; i++) if (y[i] < y[i - 1] && y[i] <= y[i + 1]) { const d = Math.max(...y.slice(Math.max(0, i - 12), i + 12)) - y[i]; if (d > 0.012) strikes.push({ t: i / fps, w: Math.min(1, d / 0.05) * 0.5, s: "y" }); }
  let best = { score: 0 }; const tot = strikes.reduce((s, x) => s + x.w, 0) || 1;
  for (let tau = lo; tau <= hi; tau *= 1.004) { let c = 0, s = 0; for (const x of strikes) { const a = 2 * Math.PI * x.t / tau; c += x.w * Math.cos(a); s += x.w * Math.sin(a); } const score = Math.hypot(c, s) / tot; if (score > best.score) best = { score, tau, phase: Math.atan2(s, c) / (2 * Math.PI) }; }
  return { ...best, strikes, F };
}
const KEY = ["skullbase", "l_shoulder", "r_shoulder", "l_elbow", "r_elbow", "l_radiocarpal", "r_radiocarpal", "l_knee", "r_knee", "l_toes", "r_toes"];
const feat = (F) => { const c = F.C.humanoid_root, q = axis([0, 1, 0], -yawOf(F.W.vl1)); return KEY.flatMap((k) => qRot(q, vSub(F.C[k], c))).concat([c[1]]); };
export function findLoops(FF, fps, tau, { beats = [4, 8, 16], tol = 0.07, from = 0, to = Infinity, top = 6 } = {}) {
  const n = FF[0].length, X = FF[0].map((_, i) => FF.flatMap((F) => feat(F[i]))), m = Math.round(fps * 0.06) || 1, out = [];
  const V = X.map((x, i) => { const a = X[Math.max(0, i - m)], b = X[Math.min(n - 1, i + m)], h = (Math.min(n - 1, i + m) - Math.max(0, i - m)) / fps; return x.map((_, k) => (b[k] - a[k]) / h); });
  const cost = (a, b) => { let s = 0; for (let k = 0; k < X[a].length; k++) s += (X[a][k] - X[b][k]) ** 2 + (0.09 * (V[a][k] - V[b][k])) ** 2; return Math.sqrt(s / (X[a].length / 3)); };
  // a loop must move: reward the energy inside it
  const e = X.map((_, i) => Math.sqrt(V[i].reduce((s, v) => s + v * v, 0) / (V[i].length / 3))), E = [0]; e.forEach((v, i) => E.push(E[i] + v));
  for (const N of beats) for (let a = Math.max(0, Math.round(from * fps)); a < Math.min(n, to * fps); a += 2) for (let k = -4; k <= 4; k++) { const b = Math.round(a + N * tau * (1 + tol * k / 4) * fps); if (b >= Math.min(n - 1, to * fps)) continue; const c = cost(a, b), en = (E[b] - E[a]) / (b - a); out.push({ a, b, N, c, en, s: c * (1 + Math.abs(k) * 0.05) / Math.min(1, en / 0.55) ** 0.7 / (N / 8) ** 0.35 }); }
  out.sort((p, q) => p.s - q.s); const keep = []; for (const o of out) if (!keep.some((k) => k.N === o.N && Math.abs(k.a - o.a) < fps * tau * 0.8)) { keep.push(o); if (keep.length >= top) break; } return keep;
}
const lerpAt = (fr, x) => { const i = clamp(Math.floor(x), 0, fr.length - 2); return mix(fr[i], fr[i + 1], clamp(x - i, 0, 1)); };
/** Build loops for one or more dancers captured together. bodies/tracks are parallel arrays. */
export function makeLoop(bodies, tracks, fps, loop, { PB = 24, snap = 0.75, spb = 0.5, face = 0, pre = null } = {}) {
  const { a, b, N } = loop, dur = b - a;
  // footfalls inside the loop, in beats, and the phase that puts most of them on the beat
  const st = []; tracks.forEach((T, d) => { for (const s of pulse(bodies[d], T.slice(Math.max(0, a - 10), Math.min(T.length, b + 10)), fps).strikes) { const f = s.t * fps + Math.max(0, a - 10) - a; if (f >= 0 && f < dur) st.push({ u: f / dur * N, w: s.w }); } });
  let ph = 0, bs = -1; for (let p = 0; p < 1; p += 0.01) { const s = st.reduce((q, x) => { const d = x.u + p - Math.round(x.u + p); return q + x.w * Math.exp(-((d / 0.12) ** 2)); }, 0); if (s > bs) { bs = s; ph = p; } }
  // warp: u (captured beat) -> v (played beat), footfalls pulled to the nearest half beat, never by more than a sixth of a beat
  const pts = []; for (const x of [...st].sort((p, q) => p.u - q.u)) { const v = x.u + ph, on = Math.round(v), g = Math.abs(v - on) < 0.27 ? on : Math.round(v * 2) / 2, d = clamp((g - v) * snap, -0.17, 0.17); const L = pts.at(-1); if (L && x.u - L.u < 0.3) { if (x.w > L.w) pts[pts.length - 1] = { u: x.u, d, w: x.w }; } else pts.push({ u: x.u, d, w: x.w }); }
  if (pts.length > 1 && pts[0].u + N - pts.at(-1).u < 0.3) pts.pop();
  // two corrections close together must not squeeze time: that plays as a jump. Neighbours,
  // the last and first included, may differ by at most 0.35 of the gap between them.
  for (let pass = 0; pass < 50; pass++) for (let i = 0; i < pts.length && pts.length > 1; i++) { const A = pts[i], B = pts[(i + 1) % pts.length], room = 0.35 * (B.u - A.u + (i + 1 === pts.length ? N : 0)), over = Math.abs(B.d - A.d) - room; if (over > 0) { const s = Math.sign(B.d - A.d) * over / 2; A.d += s; B.d -= s; } }
  const off = (u) => { if (!pts.length) return 0; const n = pts.length; let i = pts.findIndex((p) => p.u > u); const B = i < 0 ? { u: pts[0].u + N, d: pts[0].d } : pts[i], A = i > 0 ? pts[i - 1] : i < 0 ? pts[n - 1] : { u: pts[n - 1].u - N, d: pts[n - 1].d }; const t = clamp((u - A.u) / Math.max(1e-6, B.u - A.u), 0, 1); return A.d + (B.d - A.d) * t * t * (3 - 2 * t); };
  const map = []; for (let k = 0; k <= N * 200; k++) { const u = k / 200; map.push(u + ph + off(u)); } const inv = (v) => { while (v < map[0]) v += N; while (v >= map[0] + N) v -= N; let lo = 0, hi = map.length - 1; while (hi - lo > 1) { const m = (lo + hi) >> 1; if (map[m] <= v) lo = m; else hi = m; } return (lo + (v - map[lo]) / Math.max(1e-6, map[hi] - map[lo])) / 200; };
  const FN = N * PB, us = Array.from({ length: FN }, (_, i) => inv(i / PB));
  const mean = { yaw: 0, x: 0, z: 0 };
  const res = tracks.map((T, d) => {
    const A = T[a], B = T[b]; // seam: spread the mismatch over a beat on either side
    const dq = {}; for (const n of JOINTS) if (n !== "humanoid_root") dq[n] = qLog(qMul(qConj(B.q[n] || I), A.q[n] || I));
    const ya = yawOf(A.q.humanoid_root), dy = wrap(yawOf(B.q.humanoid_root) - ya), tilt = (P) => qMul(axis([0, 1, 0], -yawOf(P.q.humanoid_root)), P.q.humanoid_root), dt = qLog(qMul(qConj(tilt(B)), tilt(A))), dh = A.p[1] - B.p[1];
    const pts0 = us.map((u) => { const P = lerpAt(T, a + u / N * dur), w = (u < 1 ? -(1 - u) : u > N - 1 ? u - N + 1 : 0) * 0.5, s = Math.sign(w), m = Math.abs(w) * 2, k = s * m * m * (3 - 2 * m) * 0.5; return { P, u, k }; });
    return { pts0, dq, dy, dt, dh, ya, A, B };
  });
  // common heading and origin for everyone captured together
  const lead = res[0], drift = (r) => (P, u) => { const y = -r.dy * u / N; return y; };
  const path = res.map((r, d) => { const f = drift(r); // unwind yaw drift along the way, then remove the straight-line drift left
    const o = r.A.p, k = r.pts0.map(({ P, u }) => { const c = vSub(P.p, o); return qRot(axis([0, 1, 0], res[0] === r || res.length === 1 ? f(P, u) : drift(lead)(P, u)), c); }), e = qRot(axis([0, 1, 0], -(res.length > 1 ? lead.dy : r.dy)), vSub(r.B.p, o)); return k.map((c, i) => vAdd(vSub(c, vScale(e, r.pts0[i].u / N)), o)); });
  let cx = 0, cz = 0, m = 0; path.forEach((p) => p.forEach((c) => { cx += c[0]; cz += c[2]; m++; })); cx /= m; cz /= m;
  let sx = 0, sz = 0; lead.pts0.forEach(({ P, u }) => { const y = yawOf(P.q.vl1 ? qMul(P.q.humanoid_root, P.q.vl1) : P.q.humanoid_root) - lead.dy * u / N; sx += Math.sin(y); sz += Math.cos(y); }); const spun = Math.hypot(sx, sz) / lead.pts0.length < 0.25; const turn = axis([0, 1, 0], face - (res.length > 1 ? 0 : spun ? yawOf(lead.pts0[0].P.q.humanoid_root) : Math.atan2(sx, sz)));
  const clips = res.map((r, d) => { const dyy = res.length > 1 ? lead.dy : r.dy; const frames = r.pts0.map(({ P, u, k }, i) => { const q = {}; for (const n of JOINTS) if (n !== "humanoid_root") q[n] = qMul(P.q[n] || I, qExp(vScale(r.dq[n], k)));
      const y = yawOf(P.q.humanoid_root); q.humanoid_root = qMul(qMul(turn, axis([0, 1, 0], y - dyy * u / N - (r.dy - dyy) * k)), qMul(qMul(axis([0, 1, 0], -y), P.q.humanoid_root), qExp(vScale(r.dt, k))));
      const c = path[d][i], g = qRot(turn, [c[0] - cx, 0, c[2] - cz]); return { p: [g[0], P.p[1] - 0 + r.dh * k - 0, g[2]], q }; });
    return { beats: N, PB, frames }; });
  if (pre) pre(clips, us.map((u) => a + u / N * dur));
  clips.forEach((c, d) => { c.float = ground(bodies[d], c.frames, PB / spb); const r = plantFeet(bodies[d], c.frames, PB / spb); c.contact = r.contact; c.miss = r.miss; });
  const onb = st.reduce((s, x) => s + x.w * (Math.abs(((x.u + ph + off(x.u)) * 2) - Math.round((x.u + ph + off(x.u)) * 2)) < 0.24 ? 1 : 0), 0) / Math.max(1e-6, st.reduce((s, x) => s + x.w, 0));
  return { clips, seconds: dur / fps, bpm: 60 * N / (dur / fps), seam: loop.c, onBeat: onb };
}
