// node tools/motion/make_library.mjs <bvh dir> <out.json>   (same input, same output)
import fs from "node:fs";
import { Body, JOINTS, axis } from "../../web/src/motion/body.js";
import { readBVH, retarget } from "./bvh.mjs";
import { pulse, findLoops, makeLoop } from "./loops.mjs";
import { pack } from "../../web/src/motion/clips.js";
import { smooth } from "../../web/src/motion/feet.js";
import { vAdd, vSub, vScale, vLen } from "../../web/src/math.js";
const [, , dir, out] = process.argv, J = (f) => JSON.parse(fs.readFileSync(new URL(f, import.meta.url)));
const spec = J("./captures.json"), B = { Ada: new Body(J("../../web/data/skeleton_ada.json")), Rex: new Body(J("../../web/data/skeleton_rex.json")) };
const seconds = (v, s) => [Math.round((s.from || 0) * 30), Math.round((s.to || 1e9) * 30)];
const lib = { joints: JOINTS, source: spec.source, terms: spec.terms, clips: [] };
/** Partner holds: hands that touched in the capture touch here too, whatever the bodies' sizes. */
function holds(bvhs, step) { const H = bvhs.map((v) => ["LeftHand", "RightHand"].map((n) => v.by[n])), n = Math.min(...bvhs.map((v) => v.nf)), k = 0.0566, o = [];
  for (let f = 1; f < n; f += step) { const F = bvhs.map((v) => v.frame(f)); o.push([0, 1].flatMap((i) => [0, 1].map((j) => vLen(vSub(F[0].C[H[0][i]], F[1].C[H[1][j]])) * k))); } return o; }
for (const s of [...spec.solo, ...spec.pair]) {
  const files = s.files || [s.file], pair = files.length > 1, bv = files.map((f) => readBVH(`${dir}/${f}.bvh`));
  const n = Math.min(...bv.map((v) => v.nf)), step = 2;
  const who = pair ? [["Ada", "Rex"]] : [["Ada"], ["Rex"]]; const entry = { id: s.id, name: s.name, files, dancers: {} };
  let pick = null;
  for (const names of who) {
    const tr = bv.map((v, i) => retarget(v, B[names[i]], { to: n, step })), fps = tr[0].fps;
    if (pair) { const k = (tr[0].k + tr[1].k) / 2, o = bv.map((v) => v.frame(1).C[v.by.Hips]); // one shared floor plan
      tr.forEach((t, i) => t.frames.forEach((P) => { P.p[0] = P.p[0] / t.k * k + (o[i][0] - o[0][0]) * k; P.p[2] = P.p[2] / t.k * k + (o[i][2] - o[0][2]) * k; })); }
    const [a0, a1] = seconds(bv[0], s), lo = Math.max(0, a0 * 2), hi = Math.min(tr[0].frames.length, a1 * 2);
    if (!pick) { const ps = tr.map((t, i) => pulse(B[names[i]], t.frames.slice(lo, hi), fps)), p = ps.sort((x, y) => y.score - x.score)[0], every = 2, FF = tr.map((t, i) => t.frames.slice(lo, hi).filter((_, q) => q % every === 0).map((P) => B[names[i]].fk(P)));
      const L = findLoops(FF, fps / every, p.tau, { beats: s.beats, top: 1, tol: 0.08 })[0]; if (!L) { console.log(s.id, "no loop"); break; } pick = { ...L, a: L.a * every + lo, b: L.b * every + lo, tau: p.tau }; }
    const H = pair && holds(bv, step);
    const pre = !pair ? null : (clips, src) => { const n = clips[0].frames.length; for (let q = 0; q < 4; q++) { const i = q >> 1, j = q & 1, d = src.map((x) => H[Math.min(H.length - 1, Math.round(x))][q]); const w = smooth(d.map((v) => v < 0.17 ? 1 : v > 0.26 ? 0 : (0.26 - v) / 0.09), 3, true); if (Math.max(...w) < 0.6) continue;
        for (let f = 0; f < n; f++) { if (w[f] < 0.02) continue; const side = ["l", "r"], P = clips.map((c) => c.frames[f]), F = names.map((m, z) => B[m].fk(P[z])), a = F[0].C[`${side[i]}_radiocarpal`], b = F[1].C[`${side[j]}_radiocarpal`], mid = vScale(vAdd(a, b), 0.5), v = vSub(a, b), l = vLen(v) || 1, gap = Math.min(l, 0.1);
          [[0, side[i], 1], [1, side[j], -1]].forEach(([z, sd, g]) => { const cur = F[z].C[`${sd}_radiocarpal`], goal = vAdd(mid, vScale(v, g * gap / l / 2)); B[names[z]].limb(P[z], F[z], `${sd}_shoulder`, `${sd}_elbow`, `${sd}_radiocarpal`, vAdd(cur, vScale(vSub(goal, cur), w[f]))); }); } entry.held = (entry.held || 0) + 1; } };
    const r = makeLoop(names.map((x) => B[x]), tr.map((t) => t.frames), fps, pick, { PB: 16, pre });
    names.forEach((x, i) => { entry.dancers[x] = pack(r.clips[i]); entry.miss = Math.max(entry.miss || 0, r.clips[i].miss); }); Object.assign(entry, { beats: pick.N, bpm: +r.bpm.toFixed(1), seam_cm: +(pick.c * 100).toFixed(1), onBeat: +r.onBeat.toFixed(2), start: +(pick.a / fps).toFixed(2), pair });
  }
  if (!pick) continue; lib.clips.push(entry); console.log(s.id.padEnd(18), `${entry.beats} beats`, `captured ${entry.bpm} bpm`, `seam ${entry.seam_cm} cm`, `footfalls on grid ${entry.onBeat}`, `reach miss ${(entry.miss * 1000).toFixed(1)} mm`, entry.held ? `${entry.held} hand holds` : "");
}
fs.writeFileSync(out, JSON.stringify(lib)); console.log(out, (fs.statSync(out).size / 1e6).toFixed(2), "MB");
