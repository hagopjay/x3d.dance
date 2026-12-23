// Soft tissue: the solver against Python's fingerprints, and the springs that run live on the main stage.
import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import { Skeleton } from "../web/src/skeleton.js";
import { SoftBody } from "../web/src/soft.js";
import * as S from "../web/jiggle/spring.mjs";
import { readBody, readClip } from "../web/jiggle/data.mjs";
import { Library } from "../web/src/moves.js";
import { Dancer } from "../web/src/dancer.js";
import { SEEDS, randomGenome } from "../web/src/genome.js";
import { rng } from "../web/src/math.js";

const url = (f) => new URL(`../web/${f}`, import.meta.url), json = (f) => JSON.parse(fs.readFileSync(url(f)));
const buffer = (f) => { const b = fs.readFileSync(url(f)); return b.buffer.slice(b.byteOffset, b.byteOffset + b.length); };
const data = json("data/soft.json"), skeleton = { ada: new Skeleton(json("data/skeleton_ada.json")), rex: new Skeleton(json("data/skeleton_rex.json")) };

test("soft: the browser solver gives Python's bits (all 236 pairs: node web/jiggle/test.mjs)", async () => {
  const lab = json("jiggle/data/lab.json");
  for (const [who, id] of [["ada", "charleston"], ["ada_bra", "running_man"], ["rex", "robot_smooth"], ["rex_bare", "sway"]]) {
    const body = readBody(buffer(`jiggle/data/${who}.bin`)), clip = readClip(buffer(`jiggle/data/clips/${id}.bin`), lab.joints, lab.moves.find((m) => m.id === id), body.sex);
    assert.equal(await S.fingerprint(S.dance(body, S.fk(body, clip), clip, body.settings).Y), lab.prints[who][id], `${who} ${id}`);
  }
});

/** Twenty seconds of a dancer with no music, posed at 60 a second, and the springs fed every `every`th pose. */
const poses = {};
function dance(who, every, amount = 1) {
  poses[who] ??= (() => {
    const library = new Library(json("data/moves.json")), r = rng(5), genomes = { ada: randomGenome(r, SEEDS.ada), rex: randomGenome(r, SEEDS.rex) };
    const make = (k, seed, side) => new Dancer({ name: k, skeleton: skeleton[k], library, genome: genomes[k], seed, side }), a = make(who, 11, -1), b = make(who === "ada" ? "rex" : "ada", 23, 1), out = [];
    for (let i = 0; i < 1200; i++) { const o = a.update(1 / 60, i / 60, null, b, [], []); b.update(1 / 60, i / 60, null, a, [], []); out.push(structuredClone({ pose: o.pose, root: o.root })); }
    return out;
  })();
  const soft = new SoftBody(skeleton[who], data[who], amount), out = [];
  for (let i = 0; i < 1200; i += every) out.push({ ...soft.step(every / 60, poses[who][i].pose, poses[who][i].root) });
  return out;
}
const range = (rows, n) => { const v = rows.slice(rows.length / 10).map((w) => w[n]); return 1000 * (Math.max(...v) - Math.min(...v)); };

test("soft: Ada's bust visibly moves while she improvises, and stays inside its limit", () => {
  const rows = dance("ada", 1), limit = 1000 * data.ada.settings.breast.limit;
  for (const s of ["L", "R"]) {
    const up = range(rows, `breast_${s}_y`) + range(rows, `breast_${s}_tip_y`);
    assert.ok(up > 20, `${up.toFixed(1)} mm up and down`);
  }
  for (const w of rows) assert.ok(1000 * Math.hypot(w.breast_L_x, w.breast_L_y, w.breast_L_z) <= limit + 1e-6 && Object.values(w).every(Number.isFinite));
});

test("soft: Rex is firmer than Ada", () => assert.ok(range(dance("rex", 1), "breast_L_y") < 0.6 * range(dance("ada", 1), "breast_L_y")));

test("soft: 30 pictures a second move her as far as 60", () => {
  const a = range(dance("ada", 1), "breast_L_y"), b = range(dance("ada", 2), "breast_L_y");
  assert.ok(Math.abs(a - b) < 0.2 * a, `${a.toFixed(1)} and ${b.toFixed(1)} mm`);
});

test("soft: off is off, standing still comes to rest, and a cut is not a blow", () => {
  assert.ok(dance("ada", 4, 0).every((w) => Object.values(w).every((v) => v === 0)));
  const soft = new SoftBody(skeleton.ada, data.ada), still = [0, 0, 0, 0];
  soft.step(1 / 60, {}, still); soft.step(1 / 60, {}, [0, -0.08, 0, 0]);
  assert.ok(Math.abs(soft.weights.breast_L_y) > 0.002, "a drop sets it moving");
  let w; for (let i = 0; i < 600; i++) w = soft.step(1 / 60, {}, [0, -0.08, 0, 0]);
  assert.ok(Object.values(w).every((v) => Math.abs(v) < 1e-4), "ten seconds later it is still");
  w = soft.step(1 / 60, {}, [2, 0, 0, 0]);
  assert.ok(Object.values(w).every((v) => v === 0), "moved two metres in one frame");
});

test("soft: both stages carry every displacer the page drives, at rest", () => {
  for (const file of ["stage-4.0.x3d", "stage-4.1.x3d"]) {
    const x = fs.readFileSync(url(file), "utf8");
    for (const [who, name] of [["ada", "Ada"], ["rex", "Rex"]]) for (const n of Object.keys(new SoftBody(skeleton[who], data[who]).weights)) {
      if (who === "rex" && n.includes("_tip")) continue; // his muscles have no ripple
      const tag = new RegExp(`<HAnimDisplacer DEF=["']${name}_${n}["'][^>]*>`).exec(x)?.[0];
      assert.ok(tag, `${file} ${name}_${n}`); assert.match(tag, /weight=["']0["']/);
      const field = (f) => new RegExp(`${f}=["']([^"']*)`).exec(tag)[1].trim().split(/\s+/);
      assert.equal(field("displacements").length, 3 * field("coordIndex").length);
    }
  }
});
