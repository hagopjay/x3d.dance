// Read a BVH capture and put it on an HAnim body.
import fs from "node:fs";
import { qMul, qRot, qConj, vAdd, vSub, vScale, vLen, clamp } from "../../web/src/math.js";
import { axis, between, JOINTS, I, yawOf } from "../../web/src/motion/body.js";
import { smooth } from "../../web/src/motion/feet.js";
export function readBVH(file) {
  const t = fs.readFileSync(file, "utf8").split(/\s+/); let i = 0; const J = []; const st = []; let end = false;
  for (; t[i] !== "MOTION"; i++) {
    if (t[i] === "ROOT" || t[i] === "JOINT") { J.push({ name: t[i + 1], parent: st.at(-1) ?? -1, ch: [] }); st.push(J.length - 1); i++; end = false; }
    else if (t[i] === "End") { end = true; st.push(-2); }
    else if (t[i] === "OFFSET" && !end) { J[st.at(-1)].off = [+t[i + 1], +t[i + 2], +t[i + 3]]; }
    else if (t[i] === "CHANNELS") { const n = +t[i + 1]; J[st.at(-1)].ch = t.slice(i + 2, i + 2 + n); }
    else if (t[i] === "}") { st.pop(); end = false; }
  }
  const nf = +t[i + 2], dt = +t[i + 5]; i += 6; const nc = J.reduce((s, j) => s + j.ch.length, 0); const by = Object.fromEntries(J.map((j, k) => [j.name, k]));
  const frame = (f) => { let k = i + f * nc; const W = [], C = []; for (const j of J) { let q = I, p = null; for (const c of j.ch) { const v = +t[k++]; if (c.endsWith("position")) { (p ||= [0, 0, 0])["XYZ".indexOf(c[0])] = v; } else q = qMul(q, axis(c[0] === "X" ? [1, 0, 0] : c[0] === "Y" ? [0, 1, 0] : [0, 0, 1], v * Math.PI / 180)); }
    if (j.parent < 0) { W.push(q); C.push(p || j.off); } else { const P = j.parent; C.push(vAdd(C[P], qRot(W[P], j.off))); W.push(qMul(W[P], q)); } } return { W, C }; };
  return { J, by, nf, dt, frame };
}
const MAP = { humanoid_root: "Hips", vl5: "LowerBack", vl1: "Spine", vt6: "Spine1", vc4: "Neck", skullbase: "Head" };
for (const [s, S] of [["l", "Left"], ["r", "Right"]]) Object.assign(MAP, { [`${s}_sternoclavicular`]: S + "Shoulder", [`${s}_shoulder`]: S + "Arm", [`${s}_elbow`]: S + "ForeArm", [`${s}_radiocarpal`]: S + "Hand", [`${s}_hip`]: S + "UpLeg", [`${s}_knee`]: S + "Leg", [`${s}_talocrural`]: S + "Foot" });
/** Returns {fps, frames, ankle/ball paths already on the target's floor} */
export function retarget(bvh, body, { from = 1, to = bvh.nf, step = 2 } = {}) {
  const T = bvh.frame(0), b = bvh.by, R = body.rest, A = {};
  const dirT = (x, y) => vSub(T.C[b[y]], T.C[b[x]]);
  for (const [s, S] of [["l", "Left"], ["r", "Right"]]) { const up = axis([0, 0, 1], s === "l" ? Math.PI / 2 : -Math.PI / 2);
    for (const [n, c, x, y] of [["shoulder", "elbow", "Arm", "ForeArm"], ["elbow", "radiocarpal", "ForeArm", "Hand"]]) A[`${s}_${n}`] = qMul(between(qRot(up, vSub(R[`${s}_${c}`], R[`${s}_${n}`])), dirT(S + x, S + y)), up);
    const hand = vSub(body.J[`${s}_metacarpophalangeal_3`].center, R[`${s}_radiocarpal`]); A[`${s}_radiocarpal`] = qMul(between(qRot(up, hand), dirT(S + "ForeArm", S + "Hand")), up);
    for (const [n, c, x, y] of [["hip", "knee", "UpLeg", "Leg"], ["knee", "talocrural", "Leg", "Foot"]]) A[`${s}_${n}`] = between(vSub(R[`${s}_${c}`], R[`${s}_${n}`]), dirT(S + x, S + y)); }
  const sleg = vLen(dirT("LeftUpLeg", "LeftLeg")) + vLen(dirT("LeftLeg", "LeftFoot")), k = body.leg / sleg;
  const fr = []; for (let f = from; f < to; f += step) fr.push(bvh.frame(f));
  const qt = (a, p) => { const s = [...a].sort((x, y) => x - y); return s[Math.floor(p * (s.length - 1))]; };
  const flo = {}; for (const S of ["Left", "Right"]) flo[S] = qt(fr.map((F) => F.C[b[S + "Foot"]][1]), 0.06); const floor = Math.min(flo.Left, flo.Right);
  const invT = Object.fromEntries(Object.entries(MAP).map(([n, s]) => [n, qConj(T.W[b[s]])]));
  const fpsT = 1 / (bvh.dt * step), out = [];
  const o = fr[0].C[b.Hips];
  for (const F of fr) {
    const W = {}; for (const [n, s] of Object.entries(MAP)) W[n] = qMul(qMul(F.W[b[s]], invT[n]), A[n] || I);
    W.sacroiliac = W.humanoid_root;
    const q = {}; for (const n of JOINTS) { if (!W[n]) continue; const p = body.par[n]; q[n] = p ? qMul(qConj(W[p]), W[n]) : W[n]; }
    q.sacroiliac = I;
    const P = { p: [0, 0, 0], q };
    // pelvis: hip-joint centre at the captured height over the ankle's floor, in leg lengths
    const G = body.fk(P), mid = vScale(vAdd(G.C.l_hip, G.C.r_hip), 0.5), sm = vScale(vAdd(F.C[b.LeftUpLeg], F.C[b.RightUpLeg]), 0.5);
    P.p = vSub([(sm[0] - o[0]) * k, (sm[1] - floor) * k + R.l_talocrural[1], (sm[2] - o[2]) * k], mid);
    const H = body.fk(P);
    for (const [s, S] of [["l", "Left"], ["r", "Right"]]) { const a = F.C[b[S + "Foot"]]; // ankles where the capture put them
      body.limb(P, H, `${s}_hip`, `${s}_knee`, `${s}_talocrural`, [(a[0] - o[0]) * k, Math.max((a[1] - flo[S]) * k, 0) + R.l_talocrural[1], (a[2] - o[2]) * k]); }
    out.push(P);
  }
  return { fps: fpsT, frames: out, k };
}
