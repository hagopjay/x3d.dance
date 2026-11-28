import fs from "node:fs";
import { simulate } from "./sim.mjs";
import { Recorder, performanceScene, chain } from "../web/src/export.js";
import { Listener } from "../web/src/dsp.js";
// re-run a short sim with recorders attached
const style = process.argv[2] || "funk";   // a synth style, or a path to mono f32le 44.1k PCM
const from = +(process.argv[3] || 6), to = +(process.argv[4] || 16);
const { ada, rex } = simulate("house", 1); // warm objects to reuse skeletons
import { render } from "../web/src/synth.js";
const isFile = fs.existsSync(style);
const sr = 44100, buf = isFile ? new Float32Array(fs.readFileSync(style).buffer.slice(0)).subarray(0, sr * to) : render(style, to, sr), L = new Listener(sr), dt = 1 / 60, per = Math.round(sr * dt);
const ra = new Recorder(ada.skeleton), rr = new Recorder(rex.skeleton);
ada.resetMetrics(); rex.resetMetrics();
for (let i = 0, t = 0; i + per <= buf.length; i += per, t += dt) {
  L.feed(buf.subarray(i, i + per));
  const obs = L.features(), ev = L.events.splice(0);
  const a = ada.update(dt, t, obs, rex, ev, L.onsets), b = rex.update(dt, t, obs, ada, ev, L.onsets);
  if (t > from) { ra.maybe(t, a.pose, a.root, a.info); rr.maybe(t, b.pose, b.root, b.info); }
}
const lineage = await chain([{ gen: 0, dancer: "Ada", genome: ada.genome }, { gen: 0, dancer: "Rex", genome: rex.genome }]);
const stage = fs.readFileSync("web/stage-4.1.x3d", "utf8").replaceAll('"assets/mh/', '"../web/assets/mh/');
const x = performanceScene(stage, { Ada: ra.motion("Ada", "take1"), Rex: rr.motion("Rex", "take1") },
  { track: isFile ? "Dancing Queen (local file, not redistributed)" : `synthetic ${style}`, bpm: +L.features().bpm.toFixed(2), recorded: new Date(0).toISOString(), lineage: JSON.stringify(lineage.map((r) => ({ gen: r.gen, dancer: r.dancer, id: r.genome.id, hash: r.hash }))) });
fs.mkdirSync("out", { recursive: true });
const outName = isFile ? 'out/performance_dq.x3d' : `out/performance_${style}.x3d`;
fs.writeFileSync(outName, x);
console.log(outName, (x.length / 1e6).toFixed(2), "MB; frames", ra.frames.length, rr.frames.length, "joints", ra.joints.size);
