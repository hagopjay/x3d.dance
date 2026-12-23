// The motion lane: captured, rebuilt, bred and machine clips. Controls must fail (law 19).
import test from "node:test";
import assert from "node:assert/strict";
import crypto from "node:crypto";
import fs from "node:fs";
import { Body, axis } from "../web/src/motion/body.js";
import { unpack, pack } from "../web/src/motion/clips.js";
import { measure, reference, distance } from "../web/src/motion/human.js";
import { balance } from "../web/src/motion/balance.js";
import { breed, robotize } from "../web/src/motion/breed.js";
import { qMul, vLen, vSub } from "../web/src/math.js";
import { bake } from "../tools/motion/bake_reel.mjs";

const file = (f) => new URL(`../${f}`, import.meta.url), J = (f) => JSON.parse(fs.readFileSync(file(f)));
const captured = J("web/data/captured.json"), evolved = J("web/data/evolved.json"), report = J("runs/motion-evolve-20261223/report.json");
const B = { Ada: new Body(J("web/data/skeleton_ada.json")), Rex: new Body(J("web/data/skeleton_rex.json")) };
const all = [...captured.clips, ...evolved.clips], get = (id) => all.find((c) => c.id === id), open = (id, who = "Ada", k = "dancers") => unpack(get(id)[k][who]);
const solo = captured.clips.filter((c) => !c.pair), avg = (a) => a.reduce((s, v) => s + v, 0) / a.length;
const held = reference(solo.filter((c) => !evolved.seen.includes(c.id)).map((c) => measure(B.Ada, open(c.id))));

test("every clip closes its loop, keeps planted feet still and stays on the floor", () => {
  for (const c of all) for (const who of ["Ada", "Rex"]) {
    const clip = open(c.id, who), F = clip.frames.map((P) => B[who].fk(P)), n = F.length, tag = `${c.id} ${who}`;
    const step = (i) => Math.max(...["humanoid_root", "skullbase", "l_radiocarpal", "r_radiocarpal"].map((j) => vLen(vSub(F[(i + 1) % n].C[j], F[i].C[j])))), steps = F.map((_, i) => step(i));
    assert.ok(steps[n - 1] <= Math.max(...steps.slice(0, -1)) + 0.035, `${tag} jumps ${(steps[n - 1] * 100).toFixed(1)} cm at the seam`);
    assert.ok(measure(B[who], clip).slide_mm <= (c.id === "twist" ? 5.5 : 3), `${tag} slides`); // the Twist grinds its feet by design
    const low = Math.min(...F.map((f) => Math.min(f.C.l_toes[1], f.C.r_toes[1]))) - B[who].rest.l_toes[1]; assert.ok(low > -0.03 && low < 0.03, `${tag} lowest ball of foot ${(low * 100).toFixed(1)} cm`);
  }
});

test("balance: real dancers catch themselves; the same dance leaned 34 degrees does not", () => {
  for (const id of ["cabbage", "lambada", "arm_swing"]) {
    const clip = open(id), root = B.Ada.rest.humanoid_root, lean = axis([1, 0, 0], 0.6);
    const tilted = { ...clip, frames: clip.frames.map((P) => ({ p: [P.p[0], P.p[1], P.p[2] + Math.sin(0.6) * root[1]], q: { ...P.q, humanoid_root: qMul(lean, P.q.humanoid_root) } })) };
    assert.ok(balance(B.Ada, clip).caught > 0.95, id); assert.ok(balance(B.Ada, tilted).caught < 0.2, `${id}, leaned, must fail`);
  }
});

test("the rebuilt moves sit with real dancers and the originals do not", () => {
  const rebuilt = evolved.clips.filter((c) => c.before); assert.equal(rebuilt.length, 26);
  const was = rebuilt.map((c) => distance(measure(B.Ada, open(c.id, "Ada", "before")), held)), is = rebuilt.map((c) => distance(measure(B.Ada, open(c.id)), held));
  assert.ok(avg(was) > 1.5, `control: the originals must read as stiff, got ${avg(was)}`); assert.ok(avg(is) < evolved.real, `${avg(is)}`);
  is.forEach((v, i) => assert.ok(v < was[i], rebuilt[i].id));
});

test("scoring well did not make every move the same move", () => {
  const n = {}; for (const c of evolved.clips.filter((c) => c.donor)) n[c.donor] = (n[c.donor] || 0) + 1;
  assert.ok(Math.max(...Object.values(n)) <= 26 / 3, JSON.stringify(n));
  const kick = (k) => Math.max(...open("kick_ball_change", "Ada", k).frames.map((P) => Math.max(...["l", "r"].map((s) => B.Ada.fk(P).C[`${s}_toes`][1]))));
  assert.ok(kick("dancers") >= 0.9 * kick("before"), "a kick is still a kick");
});

test("a machine cut really holds still, and a person does not", () => {
  const c = open("temple_3"); assert.ok(measure(B.Ada, robotize(B.Ada, c)).still > 0.4); assert.ok(measure(B.Ada, c).still < 0.1);
});

test("same inputs, same dance; the shipped file is the one the report describes", () => {
  const g = { ...get("bred_1").genes }, one = () => JSON.stringify(pack(breed(B.Ada, open(get("bred_1").legs), open(get("bred_1").arms), g)));
  assert.equal(one(), one()); assert.equal(crypto.createHash("sha256").update(fs.readFileSync(file("web/data/evolved.json"))).digest("hex"), report.sha256);
});

test("the reel bake keeps the format film.js reads", () => {
  const { bin, meta } = bake(["running_man", "salsa"], { hi: [], PB: 12 }); assert.equal(meta.sets.length, 4); let off = 0;
  for (const s of meta.sets) { assert.equal(s.off, off); assert.equal(s.F, s.beats * 12); off += s.F * s.nv * 2; const m = meta[s.who + s.lod]; assert.equal(m.nv, s.nv); assert.equal(m.c.length, s.nv * 3); assert.ok(Math.max(...m.t) < s.nv); }
  assert.equal(bin.length, off * 4); const y = []; for (let i = 0; i < meta.sets[0].nv; i++) y.push(bin.readInt16LE(i * 8 + 2) / 1e4); assert.ok(Math.min(...y) > -0.04 && Math.min(...y) < 0.04 && Math.max(...y) > 1.4 && Math.max(...y) < 1.95, `${Math.min(...y)} to ${Math.max(...y)}`);
  assert.throws(() => bake(["no_such_move"]), /no such move/);
});
