import { serve } from './serve.mjs';
// Offline film: dancers computed from a PCM file, rendered frame by frame in X_ITE.
// node test/render_video.mjs <pcm.f32> <startSec> <seconds> <fps> <out.mp4> [audio-src]
import { chromium } from '/opt/npm-tools/node_modules/playwright/index.mjs';
import fs from 'node:fs'; import path from 'node:path'; import { execFileSync } from 'node:child_process';
import { Listener } from "../web/src/dsp.js";
import { Skeleton } from "../web/src/skeleton.js";
import { Library } from "../web/src/moves.js";
import { Dancer, ruleMap as makeRuleMap } from "../web/src/dancer.js";
import { randomGenome, SEEDS } from "../web/src/genome.js";
import { rng, quatFromEuler, qAxisAngle } from "../web/src/math.js";
const [pcmPath, startS, durS, fpsS, outPath, audioSrc] = process.argv.slice(2);
const start = +startS, dur = +durS, fps = +fpsS;
const pcm = new Float32Array(fs.readFileSync(pcmPath).buffer.slice(0));
const sr = 44100, L = new Listener(sr), dt = 1 / 60, per = Math.round(sr * dt);
const lib = new Library(JSON.parse(fs.readFileSync("web/data/moves.json")));
const sk = (k) => new Skeleton(JSON.parse(fs.readFileSync(`web/data/skeleton_${k}.json`)));
const r = rng(5);
// TRAINED=runs/<run>/trained.json seeds the dancers with each one's best genome;
// RULES=dance/rules.json hands the choreographers the folded-back rules
const T = process.env.TRAINED ? JSON.parse(fs.readFileSync(process.env.TRAINED)) : null;
const RJ = process.env.RULES ? JSON.parse(fs.readFileSync(process.env.RULES)).rules : null;
const rules = makeRuleMap(RJ);
const gA = randomGenome(r, SEEDS.ada), gR = randomGenome(r, SEEDS.rex);
const D = { Ada: new Dancer({ name: "Ada", skeleton: sk("ada"), library: lib, genome: T ? T.ada[0] : gA, seed: 11, side: -1, rules }),
            Rex: new Dancer({ name: "Rex", skeleton: sk("rex"), library: lib, genome: T ? T.rex[0] : gR, seed: 23, side: 1, rules }) };
const frames = []; let nextT = start; const captions = [];
for (let i = 0, t = 0; i + per <= pcm.length && t < start + dur; i += per, t += dt) {
  L.feed(pcm.subarray(i, i + per));
  const obs = L.features(), ev = L.events.splice(0);
  const a = D.Ada.update(dt, t, obs, D.Rex, ev, L.onsets), b = D.Rex.update(dt, t, obs, D.Ada, ev, L.onsets);
  if (t >= nextT) {
    nextT += 1 / fps;
    const f = {};
    for (const [name, o] of [["Ada", a], ["Rex", b]]) {
      const rot = [];
      for (const [j, e] of Object.entries(o.pose)) rot.push([`${name}_${j}`, ...qAxisAngle(quatFromEuler(e[0], e[1], e[2]))]);
      const re = o.pose.humanoid_root ?? [0, 0, 0];
      rot.push([`${name}_humanoid_root`, ...qAxisAngle(quatFromEuler(re[0], re[1] + o.root[3], re[2]))]);
      f[name] = { rot, tr: [o.root[0], o.root[1], o.root[2]], info: o.info };
    }
    f.beat = obs.period ? Math.exp(-6 * ((((t - obs.lastBeat) / obs.period) % 1 + 1) % 1)) * obs.energy : 0;
    frames.push(f);
  }
}
console.log("computed", frames.length, "frames");
const root = process.cwd();
const S = serve(process.cwd()); const srv = S.srv;
const br = await chromium.launch({ executablePath:'/usr/bin/google-chrome', args:['--use-angle=swiftshader','--enable-unsafe-swiftshader','--ignore-gpu-blocklist'] });
const pg = await br.newPage({ viewport:{ width: 960, height: 540 } });
await pg.goto(`http://localhost:${srv.address().port}/test/view.html?src=../web/stage-4.0.x3d`);
await pg.waitForFunction(()=>window.__ready===true,{timeout:90000});
await pg.waitForTimeout(1500);
const dir = "out/film"; fs.rmSync(dir, { recursive: true, force: true }); fs.mkdirSync(dir, { recursive: true });
const t0 = Date.now();
for (let i = 0; i < frames.length; i++) {
  await pg.evaluate((f) => {
    const s = document.getElementById('c').browser.currentScene;
    const cache = (window.__n ||= {}); const g = (n) => (cache[n] ||= s.getNamedNode(n));
    for (const who of ["Ada", "Rex"]) {
      const prev = (window.__prev ||= {})[who] || new Set(), seen = new Set();
      for (const [n, x, y, z, a] of f[who].rot) { try { g(n).rotation = new X3D.SFRotation(x, y, z, a); seen.add(n); } catch {} }
      for (const n of prev) if (!seen.has(n)) g(n).rotation = new X3D.SFRotation(0, 0, 1, 0);
      window.__prev[who] = seen;
      g(`${who}_humanoid_root`).translation = new X3D.SFVec3f(...f[who].tr);
    }
    try { g("BeatLight").intensity = 0.9 * f.beat; } catch {}
  }, frames[i]);
  await pg.evaluate(() => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r))));
  await pg.screenshot({ path: `${dir}/f${String(i).padStart(5, "0")}.png` });
  if (i % 30 === 0) console.log(`frame ${i}/${frames.length}  ${((Date.now() - t0) / 1000).toFixed(0)}s  Ada ${frames[i].Ada.info.move}  Rex ${frames[i].Rex.info.move}`);
}
await br.close(); srv.close();
const args = ["-v", "error", "-y", "-framerate", String(fps), "-i", `${dir}/f%05d.png`];
if (audioSrc) args.push("-ss", String(start), "-t", String(dur), "-i", audioSrc, "-c:a", "aac", "-b:a", "160k", "-shortest");
args.push("-c:v", "libx264", "-preset", "veryfast", "-crf", "22", "-pix_fmt", "yuv420p", outPath);
execFileSync("ffmpeg", args);
console.log("wrote", outPath, (fs.statSync(outPath).size / 1e6).toFixed(1), "MB in", ((Date.now() - t0) / 1000).toFixed(0), "s");
