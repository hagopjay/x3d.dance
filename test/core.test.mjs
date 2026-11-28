// node --test test/
import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import { Listener } from "../web/src/dsp.js";
import { render, STYLES } from "../web/src/synth.js";
import { quatFromEuler, qRot, qAxisAngle } from "../web/src/math.js";
import { Skeleton } from "../web/src/skeleton.js";
import { Library, sample, mirrorPose } from "../web/src/moves.js";
import { Evolver } from "../web/src/evolve.js";
import { Recorder, performanceScene, chain } from "../web/src/export.js";
import { simulate } from "./sim.mjs";

const lib = new Library(JSON.parse(fs.readFileSync(new URL("../web/data/moves.json", import.meta.url))));
const skel = new Skeleton(JSON.parse(fs.readFileSync(new URL("../web/data/skeleton_ada.json", import.meta.url))));

function listen(style, secs = 24) {
  const sr = 44100, buf = render(style, secs, sr), L = new Listener(sr), P = 60 / STYLES[style].bpm;
  let good = 0, tot = 0;
  for (let i = 0; i < buf.length; i += 1024) {
    L.feed(buf.subarray(i, i + 1024));
    if (L.t > 8 && (i / 1024) % 40 === 0) {
      const f = L.features(), ph = ((f.lastBeat % P) + P) % P;
      tot++; if (Math.min(ph, P - ph) < 0.04) good++;
    }
  }
  return { f: L.features(), phaseOK: good / tot };
}

for (const style of ["house", "hiphop", "funk", "straight"]) {
  test(`listener: ${style} tempo within 0.5% and phase within 40 ms`, () => {
    const { f, phaseOK } = listen(style);
    assert.ok(Math.abs(f.bpm / STYLES[style].bpm - 1) < 0.005, `bpm ${f.bpm}`);
    assert.ok(phaseOK >= 0.9, `phase ok ${phaseOK}`);
  });
}

test("listener: syncopation orders straight < house < hiphop < funk", () => {
  const s = Object.fromEntries(["straight", "house", "hiphop", "funk"].map((k) => [k, listen(k, 20).f.syncopation]));
  assert.ok(s.straight < s.house && s.house < s.hiphop && s.hiphop < s.funk, JSON.stringify(s));
});

test("math: Euler ZXY single-axis rotations behave as documented", () => {
  const knee = quatFromEuler(90, 0, 0);            // +X flexes: -Y (shin) swings to -Z (back)
  const v = qRot(knee, [0, -1, 0]);
  assert.ok(Math.abs(v[2] + 1) < 1e-9, JSON.stringify(v));
  const abd = quatFromEuler(0, 0, 90);             // +Z raises the left arm: -Y to +X
  const w = qRot(abd, [0, -1, 0]);
  assert.ok(Math.abs(w[0] - 1) < 1e-9, JSON.stringify(w));
  const [, , , a] = qAxisAngle(quatFromEuler(10, 20, 30));
  assert.ok(a > 0 && a < Math.PI);
});

test("skeleton: rest pose is the HAnim default; feet planted", () => {
  const w = skel.fk({}, [0, 0, 0, 0]);
  const p = skel.point(w, "l_knee");
  assert.deepEqual(p.map((x) => +x.toFixed(6)), skel.rest.l_knee.map((x) => +x.toFixed(6)));
  assert.ok(Math.abs(skel.plant({}, [0, 0, 0, 0]).dy) < 1e-9);
  const bent = { l_knee: [40, 0, 0], r_knee: [40, 0, 0], l_hip: [-20, 0, 0], r_hip: [-20, 0, 0] };
  assert.ok(skel.plant(bent, [0, 0, 0, 0]).dy < -0.01, "bent knees lower the pelvis");
});

test("vocabulary: every move samples finite, clamps to limits, mirrors cleanly", () => {
  for (const m of lib.moves) {
    for (let t = 0; t <= m.beats; t += 0.125) {
      for (const mir of [false, true]) {
        const { pose, root } = sample(lib, m, t, mir);
        for (const v of Object.values(pose)) assert.ok(v.every(Number.isFinite), m.id);
        assert.ok(root.every(Number.isFinite));
        skel.clampPose(pose);
      }
    }
    const k = m.keys[1].pose;
    const back = mirrorPose(mirrorPose(k));
    for (const [j, v] of Object.entries(k)) v.forEach((x, i) => assert.ok(Math.abs(back[j][i] - x) < 1e-12, `${m.id} ${j}`));
  }
});

test("ik: clap targets bring the wrists together, elbows down", async () => {
  const { solveArms, applyReach } = await import("../web/src/ik.js");
  const { qRot, vAdd, vSub, vLen } = await import("../web/src/math.js");
  const reach = { l: [0.032, -0.14, 0.3], r: [-0.032, -0.14, 0.3], w: 1 };
  for (const [pose, root] of [[{}, [0, 0, 0, 0]], [{ vl5: [20, 15, 0], vt6: [10, 10, 5] }, [0.05, -0.03, 0, 30]]]) {
    const p = JSON.parse(JSON.stringify(pose));
    applyReach(p, solveArms(skel, p, root, reach), 1);
    const W = skel.fk(p, root), c = skel.point(W, "vt1");
    for (const s of ["l", "r"]) {
      assert.ok(vLen(vSub(skel.point(W, `${s}_radiocarpal`), vAdd(c, qRot(W.vt1.q, reach[s])))) < 0.01, `${s} wrist on target`);
      assert.ok(skel.point(W, `${s}_elbow`)[1] < skel.point(W, `${s}_shoulder`)[1], `${s} elbow below shoulder`);
    }
    assert.ok(Math.abs(p.l_elbow[1]) < 20 && Math.abs(p.l_elbow[2]) < 20, "elbow stays (nearly) a hinge");
  }
});

test("dancers: lock to a groove, vary moves, keep feet down, no NaN", () => {
  const { ada, rex, nan } = simulate("house", 24);
  assert.equal(nan, 0);
  for (const d of [ada, rex]) {
    assert.ok(d.mind.confidence > 0.8, `${d.name} conf ${d.mind.confidence}`);
    assert.ok(new Set(d.metrics.moves.map((m) => m.id)).size >= 8, `${d.name} variety`);
    assert.ok(d.metrics.slide / d.metrics.frames < 0.01, `${d.name} slide`);
    assert.ok(d.metrics.moves.some((m) => m.why === "check-in"), `${d.name} checks in`);
  }
});

test("evolution: stints breed a generation; ratings move the ranking", () => {
  const e = new Evolver("ada", { size: 4, seed: 9 });
  const ids = e.pop.map((g) => g.id);
  e.rate(+3); // human loves genome 0
  for (let i = 0; i < 4; i++) e.endStint({ total: i === 0 ? 0 : 1, parts: {} });
  assert.equal(e.gen, 1);
  assert.equal(e.pop.length, 4);
  assert.ok(e.pop.map((g) => g.id).includes(ids[0]), "rated genome survives as elite");
  assert.equal(e.log[0].ranked[0].id, ids[0]);
});

test("export: performance scene carries HAnimMotion + hash-chained lineage", async () => {
  const r = new Recorder(skel, 10);
  for (let i = 0; i < 20; i++) r.maybe(i * 0.1, { l_knee: [i, 0, 0], skullbase: [0, i, 0] }, [0, -0.01, 0, 0], { move: "bounce" });
  const m = r.motion("Ada", "t");
  assert.match(m, /channels='6 Xposition Yposition Zposition Zrotation Xrotation Yrotation 3 /);
  const stage = fs.readFileSync(new URL("../web/stage-4.1.x3d", import.meta.url), "utf8");
  const x = performanceScene(stage, { Ada: m }, { track: "t" });
  assert.equal((x.match(/<HAnimMotion /g) || []).length, 1);
  assert.match(x, /motionsEnabled='true'/);
  const c = await chain([{ a: 1 }, { b: 2 }]);
  assert.equal(c[1].prev, c[0].hash);
});
