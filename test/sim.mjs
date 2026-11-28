// Headless performance: listener + two dancers on a synthetic groove.
import fs from "node:fs";
import { Listener } from "../web/src/dsp.js";
import { Skeleton } from "../web/src/skeleton.js";
import { Library } from "../web/src/moves.js";
import { Dancer } from "../web/src/dancer.js";
import { randomGenome, SEEDS } from "../web/src/genome.js";
import { rng } from "../web/src/math.js";
import { render, STYLES } from "../web/src/synth.js";

export function simulate(style = "house", seconds = 40, { seed = 5, genomes = null } = {}) {
  const sr = 44100, buf = render(style, seconds, sr);
  const lib = new Library(JSON.parse(fs.readFileSync(new URL("../web/data/moves.json", import.meta.url))));
  const sk = (k) => new Skeleton(JSON.parse(fs.readFileSync(new URL(`../web/data/skeleton_${k}.json`, import.meta.url))));
  const r = rng(seed);
  const ga = genomes?.ada ?? randomGenome(r, SEEDS.ada), gr = genomes?.rex ?? randomGenome(r, SEEDS.rex);
  const ada = new Dancer({ name: "Ada", skeleton: sk("ada"), library: lib, genome: ga, seed: 11, side: -1 });
  const rex = new Dancer({ name: "Rex", skeleton: sk("rex"), library: lib, genome: gr, seed: 23, side: 1 });
  const L = new Listener(sr);
  const dt = 1 / 60, per = Math.round(sr * dt);
  const trace = [];
  let nan = 0;
  for (let i = 0, t = 0; i + per <= buf.length; i += per, t += dt) {
    L.feed(buf.subarray(i, i + per));
    const obs = L.features(), ev = L.events.splice(0);
    const a = ada.update(dt, t, obs, rex, ev, L.onsets), b = rex.update(dt, t, obs, ada, ev, L.onsets);
    for (const o of [a, b]) for (const v of Object.values(o.pose)) if (v.some((x) => !Number.isFinite(x))) nan++;
    if (Math.round(t * 60) % 30 === 0) trace.push({ t: +t.toFixed(2), ada: a.info, rex: b.info, root: [a.root.map((x) => +x.toFixed(3)), b.root.map((x) => +x.toFixed(3))] });
  }
  return { ada, rex, L, trace, nan };
}

if (import.meta.url === `file://${process.argv[1]}`) {
  const style = process.argv[2] || "house";
  const { ada, rex, L, trace, nan } = simulate(style, 40);
  console.log(style, "bpm", L.features().bpm.toFixed(1), "nan", nan);
  for (const d of [ada, rex]) {
    const s = d.score(d === ada ? rex : ada);
    const why = {}; d.metrics.moves.forEach((m) => (why[m.why] = (why[m.why] || 0) + 1));
    console.log(d.name, "conf", d.mind.confidence.toFixed(2), "moves", d.metrics.moves.length, "distinct", new Set(d.metrics.moves.map((m) => m.id)).size,
      "why", JSON.stringify(why), "score", s.total.toFixed(3), JSON.stringify(Object.fromEntries(Object.entries(s.parts).map(([k, v]) => [k, +v.toFixed(4)]))));
    console.log("  sequence:", d.metrics.moves.slice(0, 22).map((m) => m.id + (m.mirror ? "'" : "")).join(" "));
  }
  console.log("trace sample:", JSON.stringify(trace.slice(20, 23)));
}
