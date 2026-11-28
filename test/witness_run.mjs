// Explore: full style vs robot and sloppy controls on a groove (or a PCM file).
import fs from "node:fs";
import { Listener } from "../web/src/dsp.js";
import { Skeleton } from "../web/src/skeleton.js";
import { Library } from "../web/src/moves.js";
import { Dancer } from "../web/src/dancer.js";
import { randomGenome, SEEDS } from "../web/src/genome.js";
import { rng } from "../web/src/math.js";
import { render } from "../web/src/synth.js";
import { Tape, witness } from "../web/src/witness.js";

export const LIB = new Library(JSON.parse(fs.readFileSync(new URL("../web/data/moves.json", import.meta.url))));
export const SK = (k) => new Skeleton(JSON.parse(fs.readFileSync(new URL(`../web/data/skeleton_${k}.json`, import.meta.url))));
export function pcmFor(src, seconds, from = 0, synthSeed = 7) {
  if (fs.existsSync(src)) { const a = new Float32Array(fs.readFileSync(src).buffer.slice(0)); return a.subarray(Math.round(from * 44100), Math.round((from + seconds) * 44100)); }
  return render(src, seconds, 44100, synthSeed);
}
export function perform(pcm, { genomes, style = "full", rules = null, warm = 6, seed = 5, features = null, library = LIB } = {}) {
  const r = rng(seed);
  const ga = genomes?.ada ?? randomGenome(r, SEEDS.ada), gr = genomes?.rex ?? randomGenome(r, SEEDS.rex);
  const ada = new Dancer({ name: "Ada", skeleton: SK("ada"), library, genome: ga, seed: 11, side: -1, style, rules: rules?.ada ?? rules, features });
  const rex = new Dancer({ name: "Rex", skeleton: SK("rex"), library, genome: gr, seed: 23, side: 1, style, rules: rules?.rex ?? rules, features });
  const L = new Listener(44100), dt = 1 / 30, per = Math.round(44100 * dt);
  const ta = new Tape(ada.skeleton, "Ada"), tr = new Tape(rex.skeleton, "Rex");
  for (let i = 0, t = 0; i + per <= pcm.length; i += per, t += dt) {
    L.feed(pcm.subarray(i, i + per));
    const obs = L.features(), ev = L.events.splice(0);
    const a = ada.update(dt, t, obs, rex, ev, L.onsets), b = rex.update(dt, t, obs, ada, ev, L.onsets);
    if (t >= warm) { ta.push(t, a, obs, a.info.move); tr.push(t, b, obs, b.info.move); }
    if (Math.abs(t - warm) < dt / 2) { ada.resetMetrics(); rex.resetMetrics(); }
  }
  return { ada, rex, ta, tr };
}
if (import.meta.url === `file://${process.argv[1]}`) {
  const src = process.argv[2] || "house", secs = +(process.argv[3] || 36), from = +(process.argv[4] || 0);
  const limits = JSON.parse(fs.readFileSync("dance/limits.json"));
  const pcm = pcmFor(src, secs, from);
  const rows = {};
  for (const [label, opt] of [["full", { style: "full" }], ["robot", { style: "robot" }],
      ["sloppy", { genomes: { ada: { ...randomGenome(rng(1), SEEDS.ada), jitterMs: 70, lockGain: 0.25, latency: 0.3, mistakeRate: 0.3 }, rex: { ...randomGenome(rng(2), SEEDS.rex), jitterMs: 70, lockGain: 0.25, latency: 0.3, mistakeRate: 0.3 } } }]]) {
    const { ada, rex, ta, tr } = perform(pcm, opt);
    for (const [d, tp, pt] of [[ada, ta, tr], [rex, tr, ta]]) for (const w of witness(tp, limits, { partner: pt, dancer: d })) (rows[w.witness] ||= {})[`${label}.${d.name}`] = `${w.status === "pass" ? "✓" : w.status === "fail" ? "✗" : "·"} ${w.value}`;
  }
  const cols = Object.keys(Object.values(rows)[0]);
  console.log("witness".padEnd(28) + cols.map((c) => c.padEnd(15)).join(""));
  for (const [w, r] of Object.entries(rows)) console.log(w.padEnd(28) + cols.map((c) => String(r[c] ?? "").padEnd(15)).join(""));
}
