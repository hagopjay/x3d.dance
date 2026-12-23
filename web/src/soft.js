// Soft tissue on a dancer who is making it up as they go.  The jiggle lab plays finished loops and knows the next frame;
// here a pose arrives, and the springs catch up to it.  Same solver, same settings (data/soft.json, from soft/displacers.py).
// The result is a weight in metres for each HAnimDisplacer in the stage, so any X3D browser that draws displacers can show it.
import { REGIONS, TIP_LIMIT, G, Region, stepGroup, between, feel } from "../jiggle/spring.mjs";
import { qRot, vAdd, vSub, vScale, vLen } from "./math.js";

const STEP = 1 / 360, LATE = 0.25, FAR = 0.35; // seconds a step, seconds and metres after which it is a cut, not motion
const partner = (r) => r.slice(0, -1) + (r.endsWith("L") ? "R" : "L"), chest = (r) => r.startsWith("breast");

export class SoftBody {
  /** skeleton: Skeleton; data: one dancer of data/soft.json; amount: 1 as tuned, 0 none, 2 about twice the travel. */
  constructor(skeleton, data, amount = 1) {
    this.skeleton = skeleton; this.data = data; this.regions = Object.keys(data.regions);
    const read = [...this.regions.flatMap((r) => Object.keys(data.regions[r].pull)), "l_radiocarpal", "r_radiocarpal"];
    this.joints = new Set(read.flatMap((j) => skeleton.chain(j)));
    this.weights = {}; this.amount = amount; this.reset();
  }

  /** Forget the motion so far: the next pose is a standing start. */
  reset() {
    this.last = null; this.springs = {}; this.tips = {};
    for (const r of REGIONS) {
      this.springs[r] = new Region(r, { gRest: [0, 0, -G] });
      this.tips[r] = new Region(`${r}_tip`, { gRest: [0, 0, -G], beta: 0.5, maxDisp: TIP_LIMIT, radius: 0, wall: TIP_LIMIT });
      for (const tip of ["", "_tip"]) for (const a of "xyz") this.weights[`${r}${tip}_${a}`] = 0;
    }
    for (const r of REGIONS) this.springs[r].partner = this.springs[partner(r)];
    this.amount = this._amount;
  }

  get amount() { return this._amount; }
  set amount(amount) {
    this._amount = amount;
    if (!amount || !this.springs) return;
    const s = this.data.settings;
    for (const r of REGIONS) {
      const k = { ...s[r.split("_")[0]], amount }, f = feel(k);
      Object.assign(this.springs[r], { freq: f.freq, zeta: k.zeta, beta: k.beta, taut: k.taut, radius: k.radius, maxDisp: f.limit, wall: 0.4 * f.limit, stopSpeed: s.stop, fCouple: s.couple });
      Object.assign(this.tips[r], { freq: [k.ripple_hz, k.ripple_hz, k.ripple_hz], zeta: k.ripple_zeta, stopSpeed: s.stop });
    }
  }

  /** Where the skin over each region goes without springs, which way it faces, and where the forearms are. */
  read(pose, root) {
    const w = this.skeleton.fk(pose, root, this.joints), now = { path: {}, axes: {}, arms: [] };
    for (const r of REGIONS) {
      const d = this.data.regions[r], s = chest(r) ? -1 : 1, q = w[d.anchor].q;
      now.path[r] = Object.entries(d.pull).reduce((p, [j, k]) => vAdd(p, vScale(vAdd(qRot(w[j].q, d.centre), w[j].t), k)), [0, 0, 0]);
      now.axes[r] = [qRot(q, [s, 0, 0]), qRot(q, [0, 0, -s]), qRot(q, [0, 1, 0])]; // side, out, up
    }
    for (const s of ["l", "r"]) now.arms.push([this.skeleton.point(w, `${s}_elbow`), this.skeleton.point(w, `${s}_radiocarpal`)]);
    return now;
  }

  /** The dancer took this pose dt seconds after the last one.  Returns {displacer: weight}. */
  step(dt, pose, root) {
    if (!this._amount) { if (this.last) { this.reset(); } return this.weights; }
    if (!(dt > 0)) return this.weights;
    const now = this.read(pose, root), was = this.last;
    this.last = now;
    if (!was) return this.weights;
    if (dt > LATE || REGIONS.some((r) => vLen(vSub(now.path[r], was.path[r])) > FAR)) { this.reset(); this.last = now; return this.weights; }
    const s = this.data.settings, n = Math.ceil(dt / STEP - 1e-9), h = dt / n, turn = {};
    for (const r of REGIONS) turn[r] = between(was.axes[r], now.axes[r], n);
    const arms = s.arms ? now.arms.map(([a, b], i) => [was.arms[i][0], was.arms[i][1], vScale(vSub(a, was.arms[i][0]), 1 / dt), vScale(vSub(b, was.arms[i][1]), 1 / dt)]) : [];
    for (let k = 1; k <= n; k++) {
      const u = k / n, cols = arms.map(([a, b, va, vb]) => [vAdd(a, vScale(va, u * dt)), vAdd(b, vScale(vb, u * dt)), 0.035, va, vb]);
      const jobs = REGIONS.map((r) => [this.springs[r], turn[r][k - 1], vAdd(was.path[r], vScale(vSub(now.path[r], was.path[r]), u)), [0, -G * s.gravity, 0], chest(r) ? cols : []]);
      stepGroup(jobs, h, s.method, 0, s.friction);
      stepGroup(jobs.map(([g, R, t, grav], i) => [this.tips[REGIONS[i]], R, vAdd(t, g.y), grav, []]), h, s.method); // the ripple hangs on the main mass
    }
    for (const r of REGIONS) {
      const sign = chest(r) ? -1 : 1, [side, out, up] = now.axes[r], ripple = s[r.split("_")[0]].ripple;
      for (const [tip, y, k] of [["", this.springs[r].y, 1], ["_tip", this.tips[r].y, ripple]]) {
        const along = (a) => (a[0] * y[0] + a[1] * y[1] + a[2] * y[2]) * k;
        this.weights[`${r}${tip}_x`] = along(side) * sign; this.weights[`${r}${tip}_y`] = along(up); this.weights[`${r}${tip}_z`] = along(out) * -sign;
      }
    }
    return this.weights;
  }
}
