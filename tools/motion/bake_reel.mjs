// node tools/motion/bake_reel.mjs <out dir> [--moves running_man,salsa,bred_1] [--hi ids] [--pb 24]
// Writes dance.bin + dance.json, the vertex animation the reels' film.js reads:
// two uint32 a vertex (x,y | z,normal). Same ids as before, so a reel only needs
// the new files; captured, bred and machine clips are baked by their own ids.
// Each clip dances round its own spot, except couples, who keep their shared floor.
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { Body, at } from "../../web/src/motion/body.js";
import { unpack } from "../../web/src/motion/clips.js";
import { qRot } from "../../web/src/math.js";

const read = (f) => JSON.parse(fs.readFileSync(new URL(`../../web/data/${f}`, import.meta.url)));
const typed = (text, Type) => new Type(Uint8Array.from(Buffer.from(text, "base64")).buffer);
export const DEFAULT = ["running_man", "cabbage_patch", "spin", "two_step", "hand_clap_answer", "body_roll", "bounce", "kick_ball_change"];

export function bake(ids, { hi = ids, PB = 24 } = {}) {
  const bodies = read("bodies.json"), clips = new Map([...read("captured.json").clips, ...read("evolved.json").clips].map((c) => [c.id, c]));
  const unknown = ids.filter((i) => !clips.has(i)); if (unknown.length) throw new Error(`no such move: ${unknown.join(", ")}. Known: ${[...clips.keys()].join(", ")}`);
  const meta = { PB, moves: ids, sets: [] }, parts = []; let bytes = 0;
  const short = (v) => Math.max(-32767, Math.min(32767, Math.round(v * 10000))) & 0xffff, five = (v) => Math.round((v * 0.5 + 0.5) * 31) & 31;
  for (const who of ["Ada", "Rex"]) {
    const body = new Body(read(`skeleton_${who.toLowerCase()}.json`)), names = bodies.joints, rest = bodies.dancers[who].rest;
    for (const lod of ["lo", "hi"]) {
      const m = bodies.dancers[who][lod], P = typed(m.p, Int16Array), N = typed(m.n, Int8Array), J = typed(m.j, Uint8Array), W = typed(m.w, Uint8Array), nv = P.length / 3;
      for (const id of lod === "hi" ? ids.filter((i) => hi.includes(i)) : ids) {
        const c = clips.get(id), clip = unpack(c.dancers[who]), F = clip.beats * PB, out = new Uint32Array(F * nv * 2);
        const mid = (k) => c.pair ? 0 : (Math.min(...clip.frames.map((f) => f.p[k])) + Math.max(...clip.frames.map((f) => f.p[k]))) / 2, cx = mid(0), cz = mid(2);
        for (let f = 0; f < F; f++) {
          const pose = body.fk(at(clip, f / PB)), Q = names.map((n) => pose.W[n]), C = names.map((n) => pose.C[n]), R = names.map((n) => rest[n]);
          for (let v = 0; v < nv; v++) {
            const p = [P[v * 3] / 1e4, P[v * 3 + 1] / 1e4, P[v * 3 + 2] / 1e4], n = [N[v * 3], N[v * 3 + 1], N[v * 3 + 2]]; let x = 0, y = 0, z = 0, a = 0, b = 0, d = 0;
            for (let k = 0; k < 4; k++) {
              const w = W[v * 4 + k] / 255; if (!w) continue; const j = J[v * 4 + k], r = R[j], q = qRot(Q[j], [p[0] - r[0], p[1] - r[1], p[2] - r[2]]), e = qRot(Q[j], n);
              x += w * (q[0] + C[j][0]); y += w * (q[1] + C[j][1]); z += w * (q[2] + C[j][2]); a += w * e[0]; b += w * e[1]; d += w * e[2];
            }
            const l = Math.hypot(a, b, d) || 1, i = (f * nv + v) * 2;
            out[i] = (short(x - cx) | (short(y) << 16)) >>> 0; out[i + 1] = (short(z - cz) | ((five(a / l) | (five(b / l) << 5) | (five(d / l) << 10)) << 16)) >>> 0;
          }
        }
        meta.sets.push({ who, lod, id, beats: clip.beats, F, nv, off: bytes / 4 }); parts.push(Buffer.from(out.buffer)); bytes += out.byteLength;
      }
      meta[who + lod] = { nv, t: Array.from(typed(m.t, Uint16Array)), c: Array.from(typed(m.c, Uint8Array), (v) => +(v / 255).toFixed(3)) };
    }
  }
  return { bin: Buffer.concat(parts), meta };
}

if (process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  const args = process.argv.slice(2), flag = (n) => { const i = args.indexOf(`--${n}`); return i < 0 ? null : args.splice(i, 2)[1]; };
  const ids = flag("moves")?.split(",") || DEFAULT, hi = flag("hi")?.split(",") || ids, PB = +(flag("pb") || 24), dir = args[0];
  if (!dir) { console.error("usage: node tools/motion/bake_reel.mjs <out dir> [--moves a,b] [--hi a,b] [--pb 24]"); process.exit(2); }
  const { bin, meta } = bake(ids, { hi, PB }); fs.mkdirSync(dir, { recursive: true });
  fs.writeFileSync(path.join(dir, "dance.bin"), bin); fs.writeFileSync(path.join(dir, "dance.json"), JSON.stringify(meta));
  console.log(`${meta.sets.length} sets, ${(bin.length / 1e6).toFixed(0)} MB, ${PB} poses a beat`);
}
