// Offline training under the Loom: genomes evolve against the movement witnesses
// on a playlist; failures are attributed to moves and folded back as rules; the
// run writes a receipt. Limits are read from the committed dance/limits.json and
// copied into the run before generation 0.
//   node tools/train.mjs --gens 5 --pop 6 --secs 24 [--track /path/song.f32@60] [--out runs/dance-train-YYYYMMDD]
import fs from "node:fs";
import crypto from "node:crypto";
import { execSync } from "node:child_process";
import { perform, pcmFor } from "../test/witness_run.mjs";
import { witness, fitnessFrom, attribute } from "../web/src/witness.js";
import { Evolver } from "../web/src/evolve.js";
import { ruleMap as makeRuleMap } from "../web/src/dancer.js";

const arg = (k, d) => { const i = process.argv.indexOf(`--${k}`); return i > 0 ? process.argv[i + 1] : d; };
const GENS = +arg("gens", 5), POP = +arg("pop", 6), SECS = +arg("secs", 24);
const day = new Date().toISOString().slice(0, 10).replace(/-/g, "");
const OUT = arg("out", `runs/dance-train-${day}`);
const sha = (b) => crypto.createHash("sha256").update(b).digest("hex");
const limitsTxt = fs.readFileSync("dance/limits.json", "utf8"), limits = JSON.parse(limitsTxt);
fs.mkdirSync(OUT, { recursive: true });
if (fs.existsSync(`${OUT}/receipt.json`)) { console.error(`refusing to overwrite ${OUT}/receipt.json (Loom law 14)`); process.exit(1); }
fs.writeFileSync(`${OUT}/limits.json`, limitsTxt);   // committed before generation 0

const tracks = [{ name: "synthetic house", src: "house" }, { name: "synthetic hiphop", src: "hiphop" }, { name: "synthetic funk", src: "funk" }];
for (const t of process.argv.filter((a, i) => process.argv[i - 1] === "--track")) {
  const [p, from] = t.split("@"); tracks.push({ name: `local file ${p.split("/").pop()} @${from || 0}s (not redistributed)`, src: p, from: +(from || 0), local: true });
}
const pcms = tracks.map((t) => pcmFor(t.src, SECS, t.from || 0));
const W = { "musicality.bounce_on_beat": 2, "balance.com_supported": 1.5, "contact.foot_slide_mm": 1.5, "groove.knee_deg": 1, "groove.bounce_cm": 1,
            "overlap.lockstep_stops": 1, "partner.phase_coherence": 1, "variety.entropy": 1, "limits.clamps_per_frame": 0.5, "contact.hands_in_torso": 1,
            "smoothness.wrist_jerk_median": 0, "involvement.joints_moving": 0 };
const rules = fs.existsSync("dance/rules.json") ? JSON.parse(fs.readFileSync("dance/rules.json")).rules : null;
const ruleMap = makeRuleMap(rules);

function evaluate(ga, gr, set = pcms, seed = 5) {
  const res = { ada: [], rex: [] }, attr = {};
  set.forEach((pcm, k) => {
    const { ada, rex, ta, tr } = perform(pcm, { genomes: { ada: ga, rex: gr }, rules: ruleMap, seed });
    res.ada.push(witness(ta, limits, { dancer: ada, partner: tr }));
    res.rex.push(witness(tr, limits, { dancer: rex, partner: ta }));
    for (const tp of [ta, tr]) for (const [m, v] of Object.entries(attribute(tp, limits))) {
      const a = (attr[m] ||= { frames: 0, balance: 0, slide: 0, hands: 0, where: [] });
      a.frames += v.frames; a.balance += v.balance; a.slide += v.slide; a.hands += v.hands;
      if (v.balance + v.slide + v.hands) a.where.push(`${tp.name}@${tracks[k].name}`);
    }
  });
  const fit = (rs) => rs.reduce((s, r) => s + fitnessFrom(r, W), 0) / rs.length;
  return { fit: { ada: fit(res.ada), rex: fit(res.rex) }, res, attr };
}
const passRate = (rs) => { let p = 0, c = 0; for (const r of rs) for (const w of r) if (w.status !== "not_run" && W[w.witness] !== 0) { c++; if (w.status === "pass") p++; } return p / c; };

const evo = { ada: new Evolver("ada", { size: POP, seed: 31 }), rex: new Evolver("rex", { size: POP, seed: 37 }) };
// Run 1 found that a genome's score depends on who it dances with (the same Ada
// genome scored 11.52 with one Rex and 9.44 with another): fitness against the
// current pairing alone is mostly partner noise. Each genome is now scored as
// the mean of (its paired partner, a fixed reference partner) = the unmutated
// seed genome of the other dancer.
const REF = { ada: JSON.parse(JSON.stringify(evo.ada.pop[0])), rex: JSON.parse(JSON.stringify(evo.rex.pop[0])) };
const log = [], t0 = Date.now(), attrAll = {};
for (let g = 0; g < GENS; g++) {
  const gen = { gen: g, genomes: [] };
  for (let i = 0; i < POP; i++) {
    const ga = evo.ada.pop[i], gr = evo.rex.pop[i];
    const e = evaluate(ga, gr), ea = evaluate(ga, REF.rex), er = evaluate(REF.ada, gr);
    e.fit = { ada: (e.fit.ada + ea.fit.ada) / 2, rex: (e.fit.rex + er.fit.rex) / 2 };
    for (const [m, v] of Object.entries(e.attr)) { const a = (attrAll[m] ||= { frames: 0, balance: 0, slide: 0, hands: 0, where: new Set() }); a.frames += v.frames; a.balance += v.balance; a.slide += v.slide; a.hands += v.hands; v.where.slice(0, 3).forEach((w) => a.where.add(w)); }
    gen.genomes.push({ ada: ga.id, rex: gr.id, fit: e.fit, pass: { ada: passRate(e.res.ada), rex: passRate(e.res.rex) },
                       witnesses: { ada: e.res.ada.map((r) => Object.fromEntries(r.map((w) => [w.witness, w.value]))), rex: e.res.rex.map((r) => Object.fromEntries(r.map((w) => [w.witness, w.value]))) } });
    evo.ada.idx = i; evo.rex.idx = i;
    evo.ada.endStint({ total: e.fit.ada, parts: {} }); evo.rex.endStint({ total: e.fit.rex, parts: {} });
    process.stdout.write(`gen ${g} pair ${i}: fit A ${e.fit.ada.toFixed(2)} R ${e.fit.rex.toFixed(2)} pass A ${(passRate(e.res.ada) * 100).toFixed(0)}% R ${(passRate(e.res.rex) * 100).toFixed(0)}%  (${((Date.now() - t0) / 1000).toFixed(0)}s)\n`);
  }
  log.push(gen);
  fs.writeFileSync(`${OUT}/run.json`, JSON.stringify({ log }, null, 1));   // partial results on disk (law 12)
}
// fold-back: moves whose frames fail a witness often become rules (grade L until a re-run confirms)
const folded = [];
for (const [m, a] of Object.entries(attrAll)) {
  if (a.frames < 90) continue;
  for (const [k, cap] of [["balance", 0.25], ["slide", 0.05], ["hands", 0.05]]) {
    const rate = a[k] / a.frames;
    if (rate > cap) folded.push({ move: m, witness: k, rate: +rate.toFixed(3), frames: a.frames, limit: cap, counterexample: [...a.where].slice(0, 2),
      action: k === "balance" ? { weight: 0.5, maxScale: 0.85 } : { weight: 0.6 }, grade: "L", active: true });
  }
}
const prev = fs.existsSync("dance/rules.json") ? JSON.parse(fs.readFileSync("dance/rules.json")) : { rules: [] };
const keyOf = (r) => `${r.move}:${r.witness}`;
const merged = [...prev.rules.filter((r) => !folded.some((f) => keyOf(f) === keyOf(r))), ...folded.map((f) => ({ ...f, ...f.action, born: OUT }))];
fs.writeFileSync(`${OUT}/rules.proposed.json`, JSON.stringify({ rules: merged }, null, 1));
// best genomes
const best = (e) => [...e.pop].sort((a, b) => e.fitness(b) - e.fitness(a));
const trained = { ada: best(evo.ada), rex: best(evo.rex) };
fs.writeFileSync(`${OUT}/trained.json`, JSON.stringify({ from: OUT, ada: trained.ada, rex: trained.rex }, null, 1));
// held-out: other synth seeds, another window of the local track, another performance seed.
// Baseline = the two reference genomes; trained = each dancer's best, paired.
const held = tracks.map((t) => pcmFor(t.src, SECS, t.local ? (t.from || 0) + 40 : 0, 8));
const summarise = (e) => ({ fit: { ada: +e.fit.ada.toFixed(3), rex: +e.fit.rex.toFixed(3) }, pass: { ada: +passRate(e.res.ada).toFixed(3), rex: +passRate(e.res.rex).toFixed(3) },
  witnesses: Object.fromEntries(["ada", "rex"].map((d) => [d, Object.fromEntries(e.res[d][0].map((w) => [w.witness, +(e.res[d].reduce((s, r) => s + (r.find((x) => x.witness === w.witness)?.value ?? 0), 0) / e.res[d].length).toFixed(4)]))])) });
const heldOut = { tracks: tracks.map((t) => t.name + (t.local ? " (+40 s)" : " (synth seed 8)")), perform_seed: 6,
  baseline: summarise(evaluate(REF.ada, REF.rex, held, 6)), trained: summarise(evaluate(trained.ada[0], trained.rex[0], held, 6)) };
fs.writeFileSync(`${OUT}/held_out.json`, JSON.stringify(heldOut, null, 1));
let commit = "unknown"; try { commit = execSync("git rev-parse --short HEAD").toString().trim() + (execSync("git status --porcelain").toString().trim() ? "+dirty" : ""); } catch {}
const files = ["web/src/dancer.js", "web/src/style.js", "web/src/ik.js", "web/src/witness.js", "web/src/genome.js", "web/src/evolve.js", "web/src/dsp.js", "web/data/moves.json", "web/data/skeleton_ada.json", "web/data/skeleton_rex.json", "tools/train.mjs", "test/witness_run.mjs"];
const inventory = Object.fromEntries(files.map((f) => [f, sha(fs.readFileSync(f))]));
const first = log[0].genomes, last = log[log.length - 1].genomes;
const avg = (gs, k, d) => gs.reduce((s, x) => s + x[k][d], 0) / gs.length;
const receipt = {
  kind: "dance-training", grade: "C", created: new Date().toISOString(), out: OUT,
  inputs: { limits_sha256: sha(limitsTxt), code_commit: commit, candidate_inventory_sha256: sha(JSON.stringify(inventory)), inventory,
            tracks: tracks.map((t, k) => ({ name: t.name, seconds: SECS, pcm_sha256: sha(Buffer.from(pcms[k].buffer, pcms[k].byteOffset, pcms[k].byteLength)) })),
            seeds: { ada: 31, rex: 37, perform: 5, held_out_perform: 6, held_out_synth: 8 }, fitness: "mean of (paired partner, reference partner)", generations: GENS, population: POP, rules_in: rules ? rules.length : 0 },
  results: {
    fitness: { gen0_mean: { ada: +avg(first, "fit", "ada").toFixed(3), rex: +avg(first, "fit", "rex").toFixed(3) }, last_mean: { ada: +avg(last, "fit", "ada").toFixed(3), rex: +avg(last, "fit", "rex").toFixed(3) } },
    witness_pass_rate: { gen0_mean: { ada: +avg(first, "pass", "ada").toFixed(3), rex: +avg(first, "pass", "rex").toFixed(3) }, last_mean: { ada: +avg(last, "pass", "ada").toFixed(3), rex: +avg(last, "pass", "rex").toFixed(3) } },
    folded_rules: folded.length, best: { ada: trained.ada[0].id, rex: trained.rex[0].id },
    best_by_generation: log.map((g) => ({ gen: g.gen, ada: +Math.max(...g.genomes.map((x) => x.fit.ada)).toFixed(3), rex: +Math.max(...g.genomes.map((x) => x.fit.rex)).toFixed(3) })),
    held_out: { baseline: heldOut.baseline.fit, trained: heldOut.trained.fit, pass_baseline: heldOut.baseline.pass, pass_trained: heldOut.trained.pass,
                verdict: ["ada", "rex"].every((d) => heldOut.trained.fit[d] > heldOut.baseline.fit[d]) ? "trained beats baseline on held-out for both dancers" : "trained does NOT beat baseline on held-out for both dancers" },
  },
  budget: { paid_calls: 0, cloud_resources: 0, wall_seconds: Math.round((Date.now() - t0) / 1000) },
  limitations: [
    "Witnesses read FK of the HAnim skeleton, not the skinned mesh; the CoM is a crude 9-point estimate.",
    "Fitness comes from witnesses only: no human ratings in this run (the lab adds them).",
    "Synthetic drum-machine grooves dominate the playlist; one local commercial track at most, not redistributed.",
    "One machine, Node only; the lab in X_ITE replays the same code but was not part of this run.",
    "Unsigned receipt: it shows drift; it does not authenticate authorship.",
  ],
  not_run: [{ witness: "eyes", status: "not_run", reason: "No person watched these generations; take films are reviewed separately." },
            { witness: "human_ratings", status: "not_run", reason: "Offline run." }],
};
fs.writeFileSync(`${OUT}/receipt.json`, JSON.stringify(receipt, null, 1));
console.log(JSON.stringify(receipt.results, null, 1));
