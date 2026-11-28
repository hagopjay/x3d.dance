// Offline: decode-once PCM (f32le mono 44.1k) through the listener and two dancers.
import fs from "node:fs";
import { Listener } from "../web/src/dsp.js";
import { Skeleton } from "../web/src/skeleton.js";
import { Library } from "../web/src/moves.js";
import { Dancer } from "../web/src/dancer.js";
import { randomGenome, SEEDS } from "../web/src/genome.js";
import { rng } from "../web/src/math.js";
const pcm = new Float32Array(fs.readFileSync(process.argv[2]).buffer.slice(0));
const sr = 44100, L = new Listener(sr), dt = 1 / 60, per = Math.round(sr * dt);
const lib = new Library(JSON.parse(fs.readFileSync("web/data/moves.json")));
const sk = (k) => new Skeleton(JSON.parse(fs.readFileSync(`web/data/skeleton_${k}.json`)));
const r = rng(5);
const ada = new Dancer({ name: "Ada", skeleton: sk("ada"), library: lib, genome: randomGenome(r, SEEDS.ada), seed: 11, side: -1 });
const rex = new Dancer({ name: "Rex", skeleton: sk("rex"), library: lib, genome: randomGenome(r, SEEDS.rex), seed: 23, side: 1 });
const timeline = []; let sections = [];
for (let i = 0, t = 0; i + per <= pcm.length; i += per, t += dt) {
  L.feed(pcm.subarray(i, i + per));
  const obs = L.features(), ev = L.events.splice(0); sections.push(...ev.map((e) => +e.t.toFixed(1)));
  ada.update(dt, t, obs, rex, ev, L.onsets); rex.update(dt, t, obs, ada, ev, L.onsets);
  if (Math.abs(t % 15) < dt) timeline.push(`${t.toFixed(0).padStart(3)}s bpm ${obs.bpm.toFixed(1)} conf ${obs.confidence.toFixed(2)} sync ${obs.syncopation.toFixed(2)} energy ${obs.energy.toFixed(2)} | Ada ${ada.cur?.move.id} (${ada.mind.confidence.toFixed(2)}) | Rex ${rex.cur?.move.id} (${rex.mind.confidence.toFixed(2)})`);
}
console.log(timeline.join("\n")); console.log("section changes at", sections.join(", "));
for (const [d, p] of [[ada, rex], [rex, ada]]) { const s = d.score(p); const ids = d.metrics.moves.map((m) => m.id); const c = {}; ids.forEach((i) => (c[i] = (c[i] || 0) + 1));
  console.log(d.name, "moves", ids.length, "score", s.total.toFixed(2), JSON.stringify(Object.fromEntries(Object.entries(s.parts).map(([k, v]) => [k, +v.toFixed(3)]))), "\n  most used", JSON.stringify(Object.entries(c).sort((a, b) => b[1] - a[1]).slice(0, 8))); }
