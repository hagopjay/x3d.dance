// The spring solver of solver.py, exactmath.py and jiggle.py's Run, operation for operation, so both give the same bits.
// Only + - * / and Math.sqrt touch the numbers: those are rounded the same way everywhere, and Math.exp, sin and cos are not.
// Keep the order of every sum and product in step with the Python.
export const REGIONS = ['breast_L', 'breast_R', 'glute_L', 'glute_R'];
export const TIPS = REGIONS.map((r) => r + '_tip'), ALL = [...REGIONS, ...TIPS];     // the ripple on the round of each region
export const TIP_LIMIT = 0.014;
export const METHODS = ['EXACT', 'IMPLICIT', 'SYMPLECTIC', 'EXPLICIT', 'XPBD'];
export const TAU = 2 * Math.PI, G = 9.81;
const MIRROR = { breast_L: 'breast_R', breast_R: 'breast_L', glute_L: 'glute_R', glute_R: 'glute_L' };
const { sqrt, floor, ceil, min, max, abs } = Math;

// ------------------------------------------------------------------------------------------------ exactmath.py
const LN2_HI = 0.6931471803691238, LN2_LO = 1.9082149292705877e-10, LOG2E = 1.4426950408889634;
const P2_HI = 1.5707963267341256, P2_LO = 6.077100506506192e-11, TWO_PI_INV = 0.6366197723675814;
const EXP = [1 / 6227020800, 1 / 479001600, 1 / 39916800, 1 / 3628800, 1 / 362880, 1 / 40320, 1 / 5040, 1 / 720, 1 / 120, 1 / 24, 1 / 6, 0.5];
const SIN = [1 / 355687428096000, -1 / 1307674368000, 1 / 6227020800, -1 / 39916800, 1 / 362880, -1 / 5040, 1 / 120, -1 / 6];
const COS = [1 / 20922789888000, -1 / 87178291200, 1 / 479001600, -1 / 3628800, 1 / 40320, -1 / 720, 1 / 24];
const ATAN = [1 / 25, -1 / 23, 1 / 21, -1 / 19, 1 / 17, -1 / 15, 1 / 13, -1 / 11, 1 / 9, -1 / 7, 1 / 5, -1 / 3];

export function exp(x) {
  if (x < -700) return 0;
  if (x > 700) return Infinity;
  const k = floor(x * LOG2E + 0.5), r = (x - k * LN2_HI) - k * LN2_LO; let p = 0;
  for (const c of EXP) p = p * r + c;
  let y = 1 + (r + r * r * p); const f = k > 0 ? 2 : 0.5;
  for (let i = abs(k); i > 0; i--) y *= f;
  return y;
}
function sinR(r) { const z = r * r; let p = 0; for (const c of SIN) p = p * z + c; return r + r * z * p; }
function cosR(r) { const z = r * r; let p = 0; for (const c of COS) p = p * z + c; const h = 0.5 * z, w = 1 - h; return w + (((1 - w) - h) + z * z * p); }
export function sin(x) {
  const k = floor(x * TWO_PI_INV + 0.5), r = (x - k * P2_HI) - k * P2_LO, q = k & 3;
  return q === 0 ? sinR(r) : q === 1 ? cosR(r) : q === 2 ? -sinR(r) : -cosR(r);
}
export function cos(x) {
  const k = floor(x * TWO_PI_INV + 0.5), r = (x - k * P2_HI) - k * P2_LO, q = k & 3;
  return q === 0 ? cosR(r) : q === 1 ? -sinR(r) : q === 2 ? -cosR(r) : sinR(r);
}
export function atan2(y, x) {                                   // for y >= 0
  if (y === 0 && x >= 0) return 0;
  let t = y / (sqrt(x * x + y * y) + abs(x));
  t = t / (1 + sqrt(1 + t * t)); t = t / (1 + sqrt(1 + t * t));
  const z = t * t; let p = 0;
  for (const c of ATAN) p = p * z + c;
  const a = 8 * (t + t * z * p);
  return x >= 0 ? a : 3.141592653589793 - a;
}

// ------------------------------------------------------------------------------------------------ solver.py
const add = (a, b) => [a[0] + b[0], a[1] + b[1], a[2] + b[2]], sub = (a, b) => [a[0] - b[0], a[1] - b[1], a[2] - b[2]];
const mul = (a, s) => [a[0] * s, a[1] * s, a[2] * s], dot = (a, b) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
export const length = (a) => sqrt(dot(a, a));
const matT = (R, v) => [dot(R[0], v), dot(R[1], v), dot(R[2], v)];            // R^T v, R given as its three columns
const mat = (R, v) => [R[0][0] * v[0] + R[1][0] * v[1] + R[2][0] * v[2], R[0][1] * v[0] + R[1][1] * v[1] + R[2][1] * v[2],
  R[0][2] * v[0] + R[1][2] * v[1] + R[2][2] * v[2]];
const cross = (a, b) => [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]];
const ZERO = [0, 0, 0];

// One axis of y'' + 2 z w y' + w^2 y = f, advanced by h.  EXACT has no time-step error of its own; the others do, to compare.
export function stepAxis(method, y, u, w, z, f, h) {
  const w2 = w * w;
  if (method === 'EXACT') {
    const ys = w2 > 0 ? f / w2 : 0, e0 = y - ys, v0 = u; let e1, v1;
    if (w2 <= 0) return [y + u * h + 0.5 * f * h * h, u + f * h];
    if (z < 1 - 1e-9) {
      const wd = w * sqrt(1 - z * z), ex = exp(-z * w * h), c = cos(wd * h), s = sin(wd * h), A = e0, B = (v0 + z * w * e0) / wd;
      e1 = ex * (A * c + B * s); v1 = ex * ((-z * w) * (A * c + B * s) + (-A * wd * s + B * wd * c));
    } else if (z > 1 + 1e-9) {
      const r = w * sqrt(z * z - 1), s1 = -z * w + r, s2 = -z * w - r, c2 = (v0 - s1 * e0) / (s2 - s1), c1 = e0 - c2;
      e1 = c1 * exp(s1 * h) + c2 * exp(s2 * h); v1 = c1 * s1 * exp(s1 * h) + c2 * s2 * exp(s2 * h);
    } else { const ex = exp(-w * h), B = v0 + w * e0; e1 = (e0 + B * h) * ex; v1 = (B - w * (e0 + B * h)) * ex; }
    return [ys + e1, v1];
  }
  if (method === 'IMPLICIT') { const un = (u + h * f - h * w2 * y) / (1 + 2 * z * w * h + h * h * w2); return [y + h * un, un]; }
  if (method === 'SYMPLECTIC') { const un = u + h * (f - w2 * y - 2 * z * w * u); return [y + h * un, un]; }
  if (method === 'EXPLICIT') return [y + h * u, u + h * (f - w2 * y - 2 * z * w * u)];
  if (method === 'XPBD') {
    const yp = y + h * u + h * h * f, at = w2 > 0 ? 1 / (w2 * h * h) : 1e30, g = w > 0 ? 2 * z / (w * h) : 0;
    const dy = (-yp - g * (yp - y)) / (1 + g + at), yn = yp + dy; return [yn, (yn - y) / h];
  }
  throw new Error(method);
}

const KNEE = 0.55, STOP_LOSS = 0.7, CONTACT_TAU = 0.008, MAX_MICRO = 12;
export const knee = KNEE;

export class Region {
  constructor(name, o) {
    Object.assign(this, { name, freq: [4, 4, 4], zeta: 0.25, beta: 1, taut: 1, maxDisp: 0.03, stopSpeed: 3, radius: 0.02, wall: 0.01, fCouple: 0, gRest: ZERO, partner: null }, o);
    this.y = [0, 0, 0]; this.u = [0, 0, 0]; this.tPrev = this.vtPrev = this.RPrev = null; this.contact = this.blown = false; this.clamped = 0;
  }
  get linked() { return this.fCouple > 0 && this.partner !== null; }
}
const stop = (g) => { const d = (1 - KNEE) * g.maxDisp; return [KNEE * g.maxDisp, d, 1.5 * (g.stopSpeed * g.stopSpeed) / d]; };

function stiffest(g, w) {
  const top = max(w[0], w[1], w[2]), wc = TAU * g.fCouple;
  let k = top * top * (3 * g.beta + max(g.taut - 1, 0)) + 2 * (g.linked ? 1 : 0) * (wc * wc);
  if (g.maxDisp > 0) { const [, d, A] = stop(g); k += 2 * A / d; }
  return sqrt(k);
}
function nonlinear(g, R, w) {                                   // stiffening, taut side, coupling, soft stop
  const yl = matT(R, g.y), L = length(g.y), q = g.maxDisp > 0 ? L / g.maxDisp : 0, s = g.beta > 0 ? g.beta * (q * q) : 0;
  let a = [-w[0] * w[0] * s * yl[0], -w[1] * w[1] * s * yl[1], -w[2] * w[2] * s * yl[2]];
  if (yl[2] < 0) a[2] -= w[2] * w[2] * (g.taut - 1) * yl[2];
  if (g.maxDisp > 0) {
    const [kn, d, A] = stop(g);
    if (L > kn) { const p = (L - kn) / d, k = -A * (p * p) / L; a = [a[0] + k * yl[0], a[1] + k * yl[1], a[2] + k * yl[2]]; }
  }
  a = mat(R, a);
  if (g.linked) { const wc = TAU * g.fCouple; a = sub(a, mul(sub(g.y, g.partner.y), wc * wc)); }
  return a;
}
function stopLoss(g, y) {
  const L = length(y);
  if (g.maxDisp <= 0) return 0;
  const [kn, d, A] = stop(g);
  return L > kn ? STOP_LOSS * sqrt(2 * A / d * min((L - kn) / d, 1)) : 0;
}
function bounce(u, vrel, n, restitution, friction) {
  const vn = dot(vrel, n); if (vn >= 0) return u;
  const jn = -(1 + restitution) * vn, vt = sub(vrel, mul(n, vn)), s = length(vt); u = add(u, mul(n, jn));
  return s > 1e-12 ? sub(u, mul(vt, min(friction * jn / s, 1))) : u;
}
function halfTurn(R0, R1, h) {
  const c = [matT(R0, R1[0]), matT(R0, R1[1]), matT(R0, R1[2])], w = 0.5 * sqrt(max(1 + c[0][0] + c[1][1] + c[2][2], 1e-12));
  const v = [(c[1][2] - c[2][1]) / (4 * w), (c[2][0] - c[0][2]) / (4 * w), (c[0][1] - c[1][0]) / (4 * w)], om = mul(v, 4 * w / (2 * h));
  const n = 1 / sqrt((1 + w) * (1 + w) + dot(v, v)), a = (1 + w) * n, [x, y, z] = mul(v, n);
  const H = [[1 - 2 * (y * y + z * z), 2 * (x * y + a * z), 2 * (x * z - a * y)], [2 * (x * y - a * z), 1 - 2 * (x * x + z * z), 2 * (y * z + a * x)],
    [2 * (x * z + a * y), 2 * (y * z - a * x), 1 - 2 * (x * x + y * y)]];
  return [[mat(R0, H[0]), mat(R0, H[1]), mat(R0, H[2])], om];
}
function contacts(g, R, t, vt, om, cols, push, restitution, friction) {
  let { y, u } = g; const yl = matT(R, y);
  if (yl[1] < -g.wall) {                                        // the ribcage or pelvis behind, which turns with the body
    const n = R[1]; y = add(y, mul(n, (-g.wall - yl[1]) * push));
    u = bounce(u, sub(u, mat(R, cross(om, matT(R, y)))), n, restitution, 0); g.contact = true;
  }
  for (const [a, b, r, va, vb] of cols) {                       // forearms
    const p = add(t, y), ab = sub(b, a), s = min(max(dot(sub(p, a), ab) / max(dot(ab, ab), 1e-12), 0), 1);
    const d = sub(p, add(a, mul(ab, s))), dist = length(d), depth = r + g.radius - dist;
    if (depth <= 0 || dist < 1e-9) continue;
    const n = mul(d, 1 / dist), vc = add(mul(va, 1 - s), mul(vb, s));
    y = add(y, mul(n, depth * push)); u = bounce(u, sub(add(u, vt), vc), n, restitution, friction); g.contact = true;
  }
  g.y = y; g.u = u;
}
function limit(g) {
  const L = length(g.y);
  if (g.maxDisp > 0 && L > g.maxDisp) {
    const n = mul(g.y, 1 / L); g.y = mul(n, g.maxDisp); const vn = dot(g.u, n);
    if (vn > 0) g.u = sub(g.u, mul(n, vn));
    g.clamped++;
  }
  for (const v of [...g.y, ...g.u]) if (!Number.isFinite(v)) { g.y = [0, 0, 0]; g.u = [0, 0, 0]; g.blown = true; break; }
}
// items: [region, R (columns side, out, up), target, gravity, capsules], R and target at the END of the step
export function stepGroup(items, h, method, restitution = 0, friction = 0.2) {
  let rate = 0;
  const jobs = items.map(([g, R1, t, grav, cols]) => {
    if (g.tPrev === null) g.tPrev = t;
    const vt = mul(sub(t, g.tPrev), 1 / h);
    if (g.vtPrev !== null) g.u = sub(g.u, sub(vt, g.vtPrev));
    const [R, om] = g.RPrev !== null ? halfTurn(g.RPrev, R1, h) : [R1, ZERO];
    g.tPrev = t; g.vtPrev = vt; g.RPrev = R1; g.contact = false;
    const w = [TAU * g.freq[0], TAU * g.freq[1], TAU * g.freq[2]]; rate = max(rate, stiffest(g, w));
    return { g, R, t, vt, fl: sub(matT(R, grav), g.gRest), om, w, cols };
  });
  const n = min(max(1, ceil(rate * h / 0.5)), MAX_MICRO), dh = h / n, push = 1 - exp(-dh / CONTACT_TAU);
  for (let m = 0; m < n; m++) {
    let kicks = jobs.map((j) => nonlinear(j.g, j.R, j.w));
    jobs.forEach(({ g, R, fl, om, w }, i) => {
      g.u = add(g.u, mul(kicks[i], 0.5 * dh));
      const yl = matT(R, g.y), ul = matT(R, g.u), mid = add(g.y, mul(g.u, 0.5 * dh)), spin = cross(om, matT(R, mid)), loss = stopLoss(g, mid), ny = [0, 0, 0], nu = [0, 0, 0];
      for (let k = 0; k < 3; k++) {
        const z = g.zeta + loss / (2 * w[k]);
        [ny[k], nu[k]] = stepAxis(method, yl[k], ul[k], w[k], z, fl[k] + 2 * z * w[k] * spin[k], dh);
      }
      g.y = mat(R, ny); g.u = mat(R, nu);
    });
    kicks = jobs.map((j) => nonlinear(j.g, j.R, j.w));
    jobs.forEach(({ g }, i) => { g.u = add(g.u, mul(kicks[i], 0.5 * dh)); });
    for (const { g, R, t, vt, om, cols } of jobs) contacts(g, R, t, vt, om, cols, push, restitution, friction);
    for (const { g } of jobs) limit(g);
  }
}
export function hermite(t0, v0, t1, v1, dt, a) {
  const a2 = a * a, a3 = a * a * a;
  return add(add(mul(t0, 2 * a3 - 3 * a2 + 1), mul(v0, dt * (a3 - 2 * a2 + a))), add(mul(t1, 3 * a2 - 2 * a3), mul(v1, dt * (a3 - a2))));
}

// ------------------------------------------------------------------------------------------------ jiggle.py
function q2m(w, x, y, z) {                                      // row-major 3 x 3
  return [1 - 2 * (y * y + z * z), 2 * (x * y - w * z), 2 * (x * z + w * y), 2 * (x * y + w * z), 1 - 2 * (x * x + z * z), 2 * (y * z - w * x),
    2 * (x * z - w * y), 2 * (y * z + w * x), 1 - 2 * (x * x + y * y)];
}
const mm = (A, B) => { const o = new Array(9); for (let i = 0; i < 9; i += 3) for (let j = 0; j < 3; j++) o[i + j] = A[i] * B[j] + A[i + 1] * B[3 + j] + A[i + 2] * B[6 + j]; return o; };
export const mv = (A, v) => [A[0] * v[0] + A[1] * v[1] + A[2] * v[2], A[3] * v[0] + A[4] * v[1] + A[5] * v[2], A[6] * v[0] + A[7] * v[1] + A[8] * v[2]];
const mvT = (A, v) => [A[0] * v[0] + A[3] * v[1] + A[6] * v[2], A[1] * v[0] + A[4] * v[1] + A[7] * v[2], A[2] * v[0] + A[5] * v[1] + A[8] * v[2]];
const col = (A, k, s) => [A[k] * s, A[3 + k] * s, A[6 + k] * s];

// World rotation and position of every joint on every frame.  body: {joints, parents, centres}; clip: {joints, root, quats, frames};
// pose: extra fixed local rotations {joint: [w, x, y, z]}, such as curled fingers.  They move no joint that the springs read.
export function fk(body, clip, pose = {}) {
  const n = body.joints.length, at = Object.fromEntries(body.joints.map((j, i) => [j, i])), from = new Array(n).fill(-1), k = clip.joints.length;
  clip.joints.forEach((name, i) => {
    for (const b of name.endsWith('_toes') ? [1, 2, 3, 4, 5].map((q) => `${name[0]}_metatarsophalangeal_${q}`) : [name]) if (b in at) from[at[b]] = i;
  });
  const fixed = body.joints.map((j) => (pose[j] ? q2m(...pose[j]) : null)), order = [], seen = new Set();
  const visit = (i) => { if (seen.has(i)) return; if (body.parents[i] >= 0) visit(body.parents[i]); seen.add(i); order.push(i); };
  for (let i = 0; i < n; i++) visit(i);
  const C = body.centres, arm = C.map((c, i) => (body.parents[i] < 0 ? c : sub(c, C[body.parents[i]]))), R = [], P = [];
  for (let f = 0; f < clip.frames; f++) {
    const r = new Array(n), p = new Array(n), root = [clip.root[3 * f], clip.root[3 * f + 1], clip.root[3 * f + 2]];
    for (const i of order) {
      const pa = body.parents[i];
      if (pa < 0) { r[i] = [1, 0, 0, 0, 1, 0, 0, 0, 1]; p[i] = add(C[i], root); } else { r[i] = r[pa]; p[i] = add(p[pa], mv(r[pa], arm[i])); }
      if (from[i] >= 0) { const o = 4 * (f * k + from[i]), q = clip.quats; r[i] = mm(r[i], q2m(q[o], q[o + 1], q[o + 2], q[o + 3])); } else if (fixed[i]) r[i] = mm(r[i], fixed[i]);
    }
    R.push(r); P.push(p);
  }
  return { R, P, at };
}

// The part of each frame's move that is a skip in the clip, not motion.
export function teleports(p, fps, speed = 1.5) {
  const T = p.length, s = p.map((v, i) => sub(v, p[(i + T - 1) % T])), J = [];
  for (let i = 0; i < T; i++) {
    const a = s[(i + T - 1) % T], b = s[(i + 1) % T], m = add(a, b), j = sub(s[i], [m[0] / 2, m[1] / 2, m[2] / 2]);
    J.push(length(sub(s[i], a)) * fps > speed && length(sub(s[i], b)) * fps > speed ? j : [0, 0, 0]);
  }
  return J;
}
export function between(A, B, n) {                                     // n rotations from A (left out) to B along the shortest turn
  const D = [matT(A, B[0]), matT(A, B[1]), matT(A, B[2])], v = [0.5 * (D[1][2] - D[2][1]), 0.5 * (D[2][0] - D[0][2]), 0.5 * (D[0][1] - D[1][0])], s = length(v), out = [];
  if (s < 1e-9) return new Array(n).fill(B);
  const a = atan2(s, 0.5 * (D[0][0] + D[1][1] + D[2][2] - 1)), [x, y, z] = mul(v, 1 / s);
  for (let k = 1; k < n; k++) {
    const c = cos(a * k / n), q = sin(a * k / n), e = 1 - c;
    out.push([[c + e * x * x, e * x * y + q * z, e * x * z - q * y], [e * x * y - q * z, c + e * y * y, e * y * z + q * x], [e * x * z + q * y, e * y * z - q * x, c + e * z * z]].map((w) => mat(A, w)));
  }
  out.push(B); return out;
}
// What a kind's settings mean after its amount: more amount is a slower spring with a wider limit.
export const feel = (k) => { const s = sqrt(k.amount ?? 1); return { freq: k.freq.map((f) => f / s), limit: k.limit * (k.amount ?? 1) }; };

// The four springs playing one looping clip, frame by frame.
export class Run {
  constructor(body, pose, fps, settings) {
    const { R, P, at } = pose, T = R.length; Object.assign(this, { body, R, P, at, T, fps, regs: {}, tips: {}, path: {}, rot: {}, vel: {}, step: 0 });
    for (const r of REGIONS) {
      const d = body.regions[r], breast = r.startsWith('breast'), s = breast ? -1 : 1, an = at[d.anchor]; this.regs[r] = new Region(r, { gRest: [0, 0, -G] });
      this.tips[r] = new Region(r + '_tip', { gRest: [0, 0, -G], beta: 0.5, maxDisp: TIP_LIMIT, radius: 0, wall: TIP_LIMIT });
      const joints = Object.keys(d.pull).map((j) => [at[j], d.pull[j], sub(d.centre, body.centres[at[j]])]);
      this.path[r] = R.map((_, f) => { let p = null; for (const [j, q, off] of joints) { const v = mul(add(P[f][j], mv(R[f][j], off)), q); p = p ? add(p, v) : v; } return p; });
      this.rot[r] = R.map((m) => [col(m[an], 0, s), col(m[an], 2, -s), col(m[an], 1, 1)]);
    }
    for (const r of REGIONS) this.regs[r].partner = this.regs[MIRROR[r]];
    const J = this.J = teleports(P.map((p) => p[at.sacroiliac]), fps); this.skips = J.filter((j) => abs(j[0]) + abs(j[1]) + abs(j[2]) > 0).length;
    for (const r of REGIONS) {
      const p = this.path[r];
      this.vel[r] = p.map((_, i) => { const i1 = (i + 1) % T, i0 = (i + T - 1) % T, v = sub(sub(sub(p[i1], p[i0]), J[i]), J[i1]); return [v[0] * fps / 2, v[1] * fps / 2, v[2] * fps / 2]; });
    }
    this.arms = ['l', 'r'].map((s) => [P.map((p) => p[at[s + '_elbow']]), P.map((p) => p[at[s + '_radiocarpal']]), 0.035]);
    this.set(settings);
  }
  // New settings take hold at the next step, without a restart.
  set(st) {
    this.st = st; this.n = max(1, ceil(st.substeps * 60 / this.fps - 1e-9)); this.h = 1 / this.fps / this.n;
    for (const r of REGIONS) {
      const k = st[r.split('_')[0]], f = feel(k);
      Object.assign(this.regs[r], { freq: f.freq, zeta: k.zeta, beta: k.beta, taut: k.taut, radius: k.radius, maxDisp: f.limit, wall: 0.4 * f.limit, stopSpeed: st.stop, fCouple: st.couple });
      Object.assign(this.tips[r], { freq: [k.ripple_hz, k.ripple_hz, k.ripple_hz], zeta: k.ripple_zeta, stopSpeed: st.stop });
    }
  }
  // Go to the next frame.  Returns {region: slide in the anchor's own x, y, z}.
  frame() {
    const { st, regs, tips, fps, n, h, T } = this, i0 = this.step % T, i1 = (this.step + 1) % T, skip = this.J[i1], turn = {}, out = {}; this.step++;
    for (const r of REGIONS) { for (const g of [regs[r], tips[r]]) if (g.tPrev !== null) g.tPrev = add(g.tPrev, skip); turn[r] = between(this.rot[r][i0], this.rot[r][i1], n); }
    const caps = (st.arms ? this.arms : []).map(([a, b, rad]) => { const a0 = add(a[i0], skip), b0 = add(b[i0], skip); return [a0, b0, rad, mul(sub(a[i1], a0), fps), mul(sub(b[i1], b0), fps)]; });
    for (let k = 1; k <= n; k++) {
      const tk = k * h, cols = caps.map(([a, b, rad, va, vb]) => [add(a, mul(va, tk)), add(b, mul(vb, tk)), rad, va, vb]);
      const items = REGIONS.map((r) => [regs[r], turn[r][k - 1], hermite(add(this.path[r][i0], skip), this.vel[r][i0], this.path[r][i1], this.vel[r][i1], 1 / fps, k / n),
        [0, -G * st.gravity, 0], r.startsWith('breast') ? cols : []]);
      stepGroup(items, h, st.method, 0, st.friction);
      stepGroup(items.map(([g, R, t, grav], i) => [tips[REGIONS[i]], R, add(t, g.y), grav, []]), h, st.method);      // hung on the first mass
    }
    for (const r of REGIONS) {
      const s = r.startsWith('breast') ? -1 : 1, y = matT(this.rot[r][i1], regs[r].y), q = mul(matT(this.rot[r][i1], tips[r].y), st[r.split('_')[0]].ripple);
      out[r] = [y[0] * s, y[2], y[1] * -s]; out[r + '_tip'] = [q[0] * s, q[2], q[1] * -s];
    }
    return out;
  }
}
export const fpsOf = (clip, bpm) => clip.frames / (clip.beats * 60 / bpm);

// One loop already in stride, as jiggle.py's Body.dance: {region: Float64Array(3 T)}, plus the gap at the seam.
export function dance(body, pose, clip, settings, warm = 4) {
  const fps = fpsOf(clip, settings.bpm), T = clip.frames, laps = ceil(warm / (clip.beats * 60 / settings.bpm)), run = new Run(body, pose, fps, settings);
  const out = Object.fromEntries(ALL.map((r) => [r, new Float64Array(3 * T)])); let first = null, gap = 0;
  for (let step = 1; step <= T * (laps + 1); step++) {
    const y = run.frame();
    if (step === T * laps) { first = y; for (const r of REGIONS) run.regs[r].clamped = 0; }
    if (step === T * (laps + 1)) for (const r of ALL) gap = max(gap, length(sub(y[r], first[r])));
    if (step >= T * laps) for (const r of ALL) out[r].set(y[r], 3 * (step % T));
  }
  return { Y: out, gap, clamped: REGIONS.reduce((a, r) => a + run.regs[r].clamped, 0), skips: run.skips };
}
// First 16 hex digits of the SHA-256 of every slide, all 64 bits of each number, little-endian.
export async function fingerprint(Y) {
  const T = Y[REGIONS[0]].length, buf = new DataView(new ArrayBuffer(8 * T * ALL.length)); let o = 0;
  for (const r of ALL) for (const v of Y[r]) { buf.setFloat64(o, v, true); o += 8; }
  return [...new Uint8Array(await crypto.subtle.digest('SHA-256', buf.buffer))].slice(0, 8).map((b) => b.toString(16).padStart(2, '0')).join('');
}
