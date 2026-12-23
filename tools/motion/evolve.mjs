// node tools/motion/evolve.mjs <library.json> <out dir> [seed]
// Same seed, same moves, to the last digit. Three jobs:
//  1. tune the rebuilt hand-written moves toward the spread of real dancers;
//  2. breed new moves from two captures at a time and keep a varied set;
//  3. cut machine versions.
// Honest scoring: captures are split in two. Evolution sees half A. The numbers
// reported come from half B, and from Rex, whose body evolution never sees.
import fs from "node:fs";
import crypto from "node:crypto";
import { Body, JOINTS } from "../../web/src/motion/body.js";
import { Library } from "../../web/src/moves.js";
import { Skeleton } from "../../web/src/skeleton.js";
import { rng, clamp, vSub, vLen } from "../../web/src/math.js";
import { asBaked, rebuilt, GENES, START } from "../../web/src/motion/authored.js";
import { measure, reference, distance } from "../../web/src/motion/human.js";
import { balance } from "../../web/src/motion/balance.js";
import { pack, unpack } from "../../web/src/motion/clips.js";
import { breed, robotize, BREED } from "../../web/src/motion/breed.js";
const [, , libFile, outDir, seedArg] = process.argv, SEED = +(seedArg || 7), J = (f) => JSON.parse(fs.readFileSync(new URL(f, import.meta.url)));
const lib = new Library(J("../../dance/moves.json")), captures = JSON.parse(fs.readFileSync(libFile));
const D = {}; for (const w of ["Ada", "Rex"]) { const s = J(`../../web/data/skeleton_${w.toLowerCase()}.json`); D[w] = { body: new Body(s), skel: new Skeleton(s), clip: Object.fromEntries(captures.clips.filter((c) => !c.pair).map((c) => [c.id, unpack(c.dancers[w])])) }; }
const ids = Object.keys(D.Ada.clip), M = Object.fromEntries(ids.map((i) => [i, measure(D.Ada.body, D.Ada.clip[i])])), MR = Object.fromEntries(ids.map((i) => [i, measure(D.Rex.body, D.Rex.clip[i])]));
const A = ids.filter((_, i) => i % 2 === 0), B = ids.filter((_, i) => i % 2 === 1), refA = reference(A.map((i) => M[i])), refB = reference(B.map((i) => M[i])), refBR = reference(B.map((i) => MR[i]));
// donors for the hand-written moves: upright dancing only
const DONORS = ["salsa_solo", "cabbage", "lambada", "twist_low", "arm_swing", "charleston_kick", "smooth"].filter((i) => ids.includes(i));
const used = {}; // how often each donor has been taken
// A real dancer sits about 0.9 from the middle of the others. Scoring closer than
// that is not more human, it is more average, so nothing is gained below TYPICAL.
const TYPICAL = 0.8, human = (m, ref) => Math.max(TYPICAL, distance(m, ref));
const avg = (a) => a.reduce((s, v) => s + v, 0) / a.length;
const shape = (body, c, n = 32) => Array.from({ length: n }, (_, i) => { const F = body.fk(c.frames[Math.floor(i / n * c.frames.length)]), o = F.C.vt6, h = F.C.humanoid_root; return [...vSub(F.C.l_radiocarpal, o), ...vSub(F.C.r_radiocarpal, o), ...vSub(F.C.l_toes, h), ...vSub(F.C.r_toes, h)]; });
const gap = (a, b) => avg(a.map((x, i) => avg([0, 3, 6, 9].map((k) => vLen(vSub(x.slice(k, k + 3), b[i].slice(k, k + 3)))))));
// Averages hide the one frame that makes a kick a kick. So each hand and foot is
// also checked at the moments it was furthest from its usual place.
const signature = (was, is) => Math.max(...[0, 3, 6, 9].map((k) => { const p = was.map((x) => x.slice(k, k + 3)), c = [0, 1, 2].map((i) => avg(p.map((v) => v[i]))), w = p.map((v) => vLen(vSub(v, c)) ** 2), t = w.reduce((a, b) => a + b, 1e-6); return p.reduce((a, v, i) => a + w[i] * vLen(vSub(v, is[i].slice(k, k + 3))), 0) / t; }));
const report = { seed: SEED, seenByEvolution: A, heldOut: B, hand: [], bred: [], machine: [] }, out = { joints: JOINTS, seed: SEED, seen: A, clips: [] };
const r = rng(SEED);
// ---- 1. hand-written moves
for (const mv of lib.moves) {
  const { body, skel, clip } = D.Ada, now = asBaked(skel, lib, mv.id), against = {}, original = (beats) => (against[beats] ||= shape(body, { frames: Array.from({ length: beats / now.beats }, () => now.frames).flat() }, beats * 8));
  const fit = (g) => { const c = rebuilt(body, skel, lib, mv.id, g, clip[DONORS[g.d]], 12), m = measure(body, c), looped = original(c.beats), sh = shape(body, c, c.beats * 8), off = gap(sh, looped), sig = signature(looped, sh); return { sig, score: human(m, refA) + 0.06 * (used[g.d] || 0) + 5 * Math.max(0, off - 0.07) + 6 * Math.max(0, sig - 0.12) + 0.3 * Math.max(0, m.slide_mm - 1) + 0.6 * Math.max(0, balance(body, c).away_s - 0.5), off }; };
  const start = (d) => ({ ...START, d }); let pop = DONORS.map((_, d) => start(d)).map((g) => ({ g, ...fit(g) }));
  for (let gen = 0; gen < 14; gen++) { pop.sort((x, y) => x.score - y.score); pop = pop.slice(0, 4); const kids = []; for (let k = 0; k < 8; k++) { const a = pop[Math.floor(r() * pop.length)].g, b = pop[Math.floor(r() * pop.length)].g, g = {}; const sg = 0.2 * 0.88 ** gen; for (const [n, [lo, hi]] of Object.entries(GENES)) { g[n] = r() < 0.7 ? a[n] : b[n]; if (r() < 0.45) g[n] = clamp(g[n] + r.normal() * sg * (hi - lo), lo, hi); } g.d = r() < 0.12 ? Math.floor(r() * DONORS.length) : a.d; kids.push({ g, ...fit(g) }); } pop.push(...kids); }
  pop.sort((x, y) => x.score - y.score); const best = pop[0], donor = DONORS[best.g.d]; used[best.g.d] = (used[best.g.d] || 0) + 1; const e = { id: mv.id, name: mv.name, kind: "rebuilt", donor, genes: best.g, dancers: {}, before: {} };
  const row = { id: mv.id, donor, moved_cm: +(best.off * 100).toFixed(1), signature_cm: +(best.sig * 100).toFixed(1) };
  for (const w of ["Ada", "Rex"]) { const c = rebuilt(D[w].body, D[w].skel, lib, mv.id, best.g, D[w].clip[donor], 16), b = asBaked(D[w].skel, lib, mv.id, 24), ref = w === "Ada" ? refB : refBR, mb = measure(D[w].body, b), mc = measure(D[w].body, c); e.dancers[w] = pack(c); e.before[w] = pack(b); e.beats = c.beats; row[w] = { before: +distance(mb, ref).toFixed(3), after: +distance(mc, ref).toFixed(3), slide_before: +mb.slide_mm.toFixed(2), slide_after: +mc.slide_mm.toFixed(2), still_before: +mb.still.toFixed(2), still_after: +mc.still.toFixed(2), off_balance_s: +balance(D[w].body, c).away_s.toFixed(2) }; }
  e.score = row; report.hand.push(row); out.clips.push(e); console.log(mv.id.padEnd(18), donor.padEnd(16), `Ada ${row.Ada.before} -> ${row.Ada.after}`, `Rex ${row.Rex.before} -> ${row.Rex.after}`, `moved ${row.moved_cm} cm, signature ${row.signature_cm} cm`);
}
// ---- 2. bred moves
{ const { body, clip } = D.Ada, LEGS = ids.filter((i) => !["footwork", "toprock", "chicken", "temple"].includes(i)), ARM = ids.filter((i) => !["footwork", "toprock", "hornpipe", "chicken"].includes(i)), all = [];
  const fit = (g) => { const c = breed(body, clip[LEGS[g.a]], clip[ARM[g.b]], g, { PB: 12 }), m = measure(body, c), s = shape(body, c); return { score: human(m, refA) + 0.3 * Math.max(0, m.slide_mm - 1) + 0.6 * Math.max(0, balance(body, c).away_s - 0.5) - 0.25 * Math.min(1, (10 ** m.arms + 10 ** m.legs) / 500), s }; };
  const seedG = () => { const g = { a: Math.floor(r() * LEGS.length), b: Math.floor(r() * ARM.length), mirrorArms: r() < 0.5, mirrorLegs: false, shift: Math.floor(r() * 8) / 2 }; for (const [n, [lo, hi]] of Object.entries(BREED)) g[n] = lo + (hi - lo) * r(); return g; };
  let pop = []; while (pop.length < 60) { const g = seedG(); if (LEGS[g.a] !== ARM[g.b]) pop.push({ g, ...fit(g) }); }
  for (let gen = 0; gen < 12; gen++) { all.push(...pop); pop.sort((x, y) => x.score - y.score); const keep = pop.slice(0, 16), kids = []; while (kids.length < 24) { const a = keep[Math.floor(r() * 16)].g, b = keep[Math.floor(r() * 16)].g, g = { ...a }; for (const n of Object.keys(g)) if (r() < 0.35) g[n] = b[n]; for (const [n, [lo, hi]] of Object.entries(BREED)) if (r() < 0.4) g[n] = clamp(g[n] + r.normal() * 0.15 * (hi - lo), lo, hi); if (r() < 0.2) g.shift = Math.floor(r() * 8) / 2; if (r() < 0.15) g.a = Math.floor(r() * LEGS.length); if (r() < 0.15) g.b = Math.floor(r() * ARM.length); if (LEGS[g.a] !== ARM[g.b]) kids.push({ g, ...fit(g) }); } pop = keep.concat(kids); }
  all.push(...pop); all.sort((x, y) => x.score - y.score); const pick = []; for (const c of all) { if (pick.length >= 8) break; if (pick.some((p) => gap(p.s, c.s) < 0.16) || pick.filter((p) => p.g.a === c.g.a).length > 1 || pick.filter((p) => p.g.b === c.g.b).length > 1) continue; pick.push(c); }
  pick.forEach((c, k) => { const la = LEGS[c.g.a], ab = ARM[c.g.b], nm = (i) => captures.clips.find((x) => x.id === i).name, e = { id: `bred_${k + 1}`, name: `${nm(la)} × ${nm(ab)}`, kind: "bred", legs: la, arms: ab, genes: c.g, dancers: {} }; const row = { id: e.id, legs: la, arms: ab }; for (const w of ["Ada", "Rex"]) { const q = breed(D[w].body, D[w].clip[la], D[w].clip[ab], c.g), m = measure(D[w].body, q); e.dancers[w] = pack(q); e.beats = q.beats; row[w] = { human: +distance(m, w === "Ada" ? refB : refBR).toFixed(3), slide_mm: +m.slide_mm.toFixed(2), off_balance_s: +balance(D[w].body, q).away_s.toFixed(2) }; } e.score = row; report.bred.push(row); out.clips.push(e); console.log(e.id, `legs ${la}, arms ${ab}`, JSON.stringify(row.Ada), JSON.stringify(row.Rex)); }); }
// ---- 3. machine cuts
for (const [id, name, src, o] of [["robot_temple", "Robot: Indian dance", "temple_3", {}], ["robot_twist", "Robot: twist", "twist", { grid: 0.5, pop: 0.3 }], ["robot_salsa", "Popping: salsa", "salsa_solo", { grid: 0.5, snap: 0.22, pop: 0.35, stagger: 0.09 }], ["robot_smooth", "Dime stops: smooth", "smooth", { grid: 1, snap: 0.25, pop: 0.25, stagger: 0.1 }], ["robot_tick", "Ticking: cabbage patch", "cabbage", { grid: 0.25, snap: 0.1, pop: 0.2, stagger: 0.02 }]]) {
  const e = { id, name, kind: "machine", source: src, options: o, dancers: {} }; for (const w of ["Ada", "Rex"]) { const c = robotize(D[w].body, D[w].clip[src], o), m = measure(D[w].body, c); e.dancers[w] = pack(c); e.beats = c.beats; if (w === "Ada") { report.machine.push({ id, source: src, human: +distance(m, refB).toFixed(3), source_human: +distance(M[src], refB).toFixed(3), still: +m.still.toFixed(2) }); e.score = report.machine.at(-1); console.log(id, JSON.stringify(e.score)); } } out.clips.push(e); }
const mean = (f) => +avg(f).toFixed(3); report.summary = { real_dancers_heldout: mean(B.map((i) => distance(M[i], refA))), hand_before: { Ada: mean(report.hand.map((h) => h.Ada.before)), Rex: mean(report.hand.map((h) => h.Rex.before)) }, hand_after: { Ada: mean(report.hand.map((h) => h.Ada.after)), Rex: mean(report.hand.map((h) => h.Rex.after)) }, bred: { Ada: mean(report.bred.map((h) => h.Ada.human)), Rex: mean(report.bred.map((h) => h.Rex.human)) }, machine: mean(report.machine.map((h) => h.human)), worse: report.hand.filter((h) => h.Ada.after >= h.Ada.before || h.Rex.after >= h.Rex.before).map((h) => h.id) };
out.real = report.summary.real_dancers_heldout; fs.mkdirSync(outDir, { recursive: true }); const s = JSON.stringify(out); fs.writeFileSync(`${outDir}/evolved.json`, s); report.sha256 = crypto.createHash("sha256").update(s).digest("hex"); fs.writeFileSync(`${outDir}/report.json`, JSON.stringify(report, null, 1)); console.log(report.summary, report.sha256, (s.length / 1e6).toFixed(1), "MB");
