// Feet on the floor. Planted feet are found per frame, each plant is given one
// spot, and the leg is solved so the ball of the foot stays on that spot while
// the heel is free to peel and swivel, which is how dancers actually turn.
import { qMul, qRot, qConj, qSlerp, vAdd, vSub, vScale, vLen, clamp } from "../math.js";
import { axis, clone, between } from "./body.js";
const smooth = (a, r, loop) => { const n = a.length, o = new Array(n); for (let i = 0; i < n; i++) { let s = 0, w = 0; for (let k = -r; k <= r; k++) { let j = i + k; if (loop) j = (j + n) % n; else j = clamp(j, 0, n - 1); const g = Math.exp(-2 * (k / (r + 0.01)) ** 2); s += a[j] * g; w += g; } o[i] = s / w; } return o; };
export { smooth };
/** balls: {l:[[x,y,z]..], r:..}; returns {l:[0/1..], r}. fps is real frames per second. */
export function contacts(balls, fps, floor, { v = 0.35, h = 0.035, loop = true, minLen = 0.07 } = {}) {
  const out = {};
  for (const s of ["l", "r"]) {
    const B = balls[s], n = B.length, c = new Array(n), g = (i) => B[loop ? (i + n) % n : clamp(i, 0, n - 1)];
    for (let i = 0; i < n; i++) { const d = vLen(vSub(g(i + 1), g(i - 1))) * fps / 2; c[i] = d < v && B[i][1] - floor < h ? 1 : 0; }
    // drop blips, close pinholes
    const m = Math.max(1, Math.round(minLen * fps)), runs = (val) => { for (let i = 0; i < n; i++) if (c[i] === val && c[(i - 1 + n) % n] !== val) { let k = 0; while (k < n && c[(i + k) % n] === val) k++; if (k < m) for (let q = 0; q < k; q++) c[(i + q) % n] = 1 - val; } };
    runs(0); runs(1); out[s] = c;
  }
  return out;
}
/** Nobody hovers. A hop leaves the floor for a few tenths of a second; anything
 *  longer is a capture floating above its floor. Take out the slow part of the gap
 *  under the lowest point of the feet and keep the quick part. */
export function ground(body, frames, fps, { hop = 0.22, loop = true } = {}) {
  const n = frames.length, R = body.rest, w = Math.round(hop * fps), at = (i) => loop ? (i + n) % n : clamp(i, 0, n - 1);
  const low = frames.map((P) => { const F = body.fk(P); let m = Infinity; for (const s of ["l", "r"]) { const a = `${s}_talocrural`, heel = vAdd(F.C[a], qRot(F.W[a], [0, -R[a][1], -0.045])); m = Math.min(m, F.C[`${s}_toes`][1] - R[`${s}_toes`][1], heel[1]); } const hand = Math.min(F.C.l_radiocarpal[1], F.C.r_radiocarpal[1]); return hand < 0.2 ? Math.min(m, 0) : m; });
  let env = low.map((_, i) => { let m = Infinity; for (let k = -w; k <= w; k++) m = Math.min(m, low[at(i + k)]); return m; });
  env = smooth(env, w, loop); frames.forEach((P, i) => { P.p[1] -= env[i]; }); return Math.max(...env.map(Math.abs));
}
/** Solve the legs of a clip so planted balls stay put. Mutates and returns clip.frames. */
export function plantFeet(body, frames, fps, { loop = true, want = null, contact = null, flat = 0.5, ease = 0.06 } = {}) {
  const n = frames.length, R = body.rest, F = frames.map((P) => body.fk(P));
  const balls = { l: F.map((f) => f.C.l_toes), r: F.map((f) => f.C.r_toes) }, floor = R.l_toes[1];
  const C = contact || contacts(balls, fps, floor, { loop });
  const T = {}, W = {};
  for (const s of ["l", "r"]) {
    const c = C[s], B = balls[s], spot = new Array(n).fill(null);
    for (let i = 0; i < n; i++) if (c[i] && (!c[(i - 1 + n) % n] || (!loop && i === 0) || (i === 0 && c.every(Boolean)))) {
      let k = 0, x = 0, z = 0; while (k < n && c[(i + k) % n] && (loop || i + k < n)) { const b = B[(i + k) % n]; x += b[0]; z += b[2]; k++; }
      for (let q = 0; q < k; q++) spot[(i + q) % n] = [x / k, floor, z / k];
    }
    const w = smooth(c, Math.max(1, Math.round(ease * fps)), loop).map((v, i) => c[i] ? 1 : v * v);
    // ease toward the nearest plant on either side of a step
    const near = (i, d) => { for (let k = 1; k < n; k++) { const j = i + d * k; if (!loop && (j < 0 || j >= n)) return null; const q = spot[(j + n) % n]; if (q) return [q, k]; } return null; };
    T[s] = B.map((b, i) => {
      let t; if (spot[i]) t = spot[i]; else { // carry each plant's correction through the swing, fading across it
        const a = near(i, -1), z = near(i, 1), cor = (e, d) => { const j = (i + d * e[1] + n) % n; return vSub(e[0], B[j]); };
        if (a && z) { const u = a[1] / (a[1] + z[1]), m = u * u * (3 - 2 * u); t = vAdd(b, vAdd(vScale(cor(a, -1), 1 - m), vScale(cor(z, 1), m))); }
        else if (a || z) t = vAdd(b, cor(a || z, a ? -1 : 1)); else t = b.slice();
        t = [t[0], Math.max(t[1], floor), t[2]]; }
      return t; }); W[s] = w;
  }
  // pelvis comes down just enough for both feet to reach, smoothly
  const drop = new Array(n).fill(0);
  const ankleGoal = (i, s, fw) => vSub(T[s][i], qRot(fw, vSub(R[`${s}_toes`], R[`${s}_talocrural`])));
  const foot = [];
  for (let i = 0; i < n; i++) {
    const o = {}; for (const s of ["l", "r"]) {
      let q = F[i].W[`${s}_talocrural`]; const fwd = qRot(q, [0, 0, 1]), level = qMul(between(fwd, vLen([fwd[0], 0, fwd[2]]) > 1e-3 ? [fwd[0], 0, fwd[2]] : fwd), q); // sole level, same heading
      const side = qRot(level, [1, 0, 0]), lv = qMul(between(side, [side[0], 0, side[2]]), level);
      const pitch = Math.asin(clamp(-fwd[1], -1, 1)), w = W[s][i]; // + = toes down, heel up
      const p = w > 0 ? pitch * (1 - w) + w * clamp((pitch - 0.12) * (1 - flat) * 1.4, 0, 0.75) : pitch; // planted: the heel may peel, the toes may not dig
      o[s] = qMul(axis(qRot(lv, [1, 0, 0]), p), qSlerp(lv, qMul(axis(qRot(lv, [1, 0, 0]), -pitch), q), 1 - w)); }
    foot.push(o);
    for (const s of ["l", "r"]) { if (W[s][i] < 0.5) continue; const g = ankleGoal(i, s, o[s]), H = F[i].C[`${s}_hip`], r = body.leg * 0.992, dx = g[0] - H[0], dz = g[2] - H[2]; drop[i] = Math.max(drop[i], H[1] - g[1] - Math.sqrt(Math.max(0.01, r * r - dx * dx - dz * dz))); }
  }
  let sd = smooth(drop, Math.round(0.08 * fps) || 1, loop); sd = sd.map((v, i) => Math.max(v, drop[i] * 0.999)); sd = smooth(sd, 1, loop);
  let miss = 0;
  for (let i = 0; i < n; i++) {
    const P = frames[i]; P.p[1] -= sd[i]; const f = body.fk(P);
    for (const s of ["l", "r"]) { f.W[`${s}_talocrural`] = foot[i][s]; miss = Math.max(miss, W[s][i] > 0.9 ? body.limb(P, f, `${s}_hip`, `${s}_knee`, `${s}_talocrural`, ankleGoal(i, s, foot[i][s])) : body.limb(P, f, `${s}_hip`, `${s}_knee`, `${s}_talocrural`, ankleGoal(i, s, foot[i][s])) * 0);
      const down = -qRot(foot[i][s], [0, 0, 1])[1]; P.q[`${s}_toes`] = axis([1, 0, 0], -Math.asin(clamp(down, 0, 1)) * W[s][i]); } // toes stay flat as the heel lifts
  }
  return { frames, contact: C, miss };
}
