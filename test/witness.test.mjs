// Controls must fail for the intended reason (Loom law 19); the rest control must pass balance.
import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import { perform, pcmFor, SK, LIB } from "./witness_run.mjs";
import { Library } from "../web/src/moves.js";
import { Tape, witness } from "../web/src/witness.js";
import { randomGenome, SEEDS } from "../web/src/genome.js";
import { rng } from "../web/src/math.js";
const L = JSON.parse(fs.readFileSync(new URL("../dance/limits.json", import.meta.url)));
const st = (ws) => Object.fromEntries(ws.map((w) => [w.witness, w.status]));
const pcm = pcmFor("house", 24);

test("control: robot fails for being robotic", () => {
  const { ada, rex, ta, tr } = perform(pcm, { style: "robot" });
  for (const [d, tp] of [[ada, ta], [rex, tr]]) {
    const s = st(witness(tp, L, { dancer: d }));
    assert.ok(L.controls.robot.must_fail_one_of.some((w) => s[w] === "fail"), JSON.stringify(s));
  }
});
test("control: sloppy fails for being off the beat", () => {
  const bad = (k, seed) => ({ ...randomGenome(rng(seed), SEEDS[k]), jitterMs: 70, lockGain: 0.25, latency: 0.3, mistakeRate: 0.3 });
  const { ada, rex, ta, tr } = perform(pcm, { genomes: { ada: bad("ada", 1), rex: bad("rex", 2) } });
  for (const [d, tp, pt] of [[ada, ta, tr], [rex, tr, ta]]) {
    const s = st(witness(tp, L, { dancer: d, partner: pt }));
    assert.ok(L.controls.sloppy.must_fail_one_of.some((w) => s[w] === "fail"), JSON.stringify(s));
  }
});
test("control: standing still is balanced, planted, and not dancing", () => {
  for (const k of ["ada", "rex"]) {
    const tp = new Tape(SK(k), k);
    for (let i = 0; i < 120; i++) tp.push(i / 30, { pose: {}, root: [0, 0, 0, 0], info: { phase: i / 15 } }, { period: 0.5, lastBeat: 0 }, "rest");
    const s = st(witness(tp, L));
    for (const w of L.controls.rest.must_pass) assert.equal(s[w], "pass", `${k} ${w}`);
    assert.ok(L.controls.rest.must_fail_one_of.some((w) => s[w] === "fail"));
  }
});
test("a witness that saw nothing does not pass", () => {
  const tp = new Tape(SK("ada"), "ada");
  for (let i = 0; i < 5; i++) tp.push(i / 30, { pose: {}, root: [0, 0, 0, 0], info: {} }, null, "rest");
  assert.ok(witness(tp, L).every((w) => w.status !== "pass"));
});
test("control: choreography that asks for impossible poses fails the clamps witness (springs must not hide it)", () => {
  // every key bends the elbows sideways (HAnim elbow z limit is ±5°): the old arm-wave bug, everywhere
  const lib = JSON.parse(JSON.stringify(LIB.lib));
  for (const m of lib.moves) for (const k of m.keys) { k.pose.l_elbow = [-20, 0, 30]; k.pose.r_elbow = [-20, 0, -30]; }
  const { ada, rex, ta, tr } = perform(pcm, { library: new Library(lib) });
  for (const [d, tp] of [[ada, ta], [rex, tr]]) assert.equal(st(witness(tp, L, { dancer: d }))["limits.clamps_per_frame"], "fail");
});
