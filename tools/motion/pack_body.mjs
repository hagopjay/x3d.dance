// Packs a fitted dancer (positions, normals, colours, skin weights) for the player,
// on the 23 joints of body.mjs. Fingers get their relaxed curl here, once.
//   node tools/motion/pack_body.mjs dancers.json out.json
import fs from "node:fs";
import { Skeleton } from "../../web/src/skeleton.js";
import { fingerCurl } from "../../web/src/style.js";
import { qRot } from "../../web/src/math.js";
import { Body, JOINTS } from "../../web/src/motion/body.js";
const [, , src, dst] = process.argv, M = JSON.parse(fs.readFileSync(src)), out = { joints: JOINTS, dancers: {} };
const b64 = (a) => Buffer.from(a.buffer, a.byteOffset, a.byteLength).toString("base64");
for (const who of ["Ada", "Rex"]) {
  const data = JSON.parse(fs.readFileSync(new URL(`../../web/data/skeleton_${who.toLowerCase()}.json`, import.meta.url))), sk = new Skeleton(data), body = new Body(data);
  const W = sk.fk(fingerCurl(sk, 1.15)), names = M[who + "_joints"];
  const idx = names.map((n) => { for (let j = n; j; j = sk.byName[j]?.parent) { if (/_metatarsophalangeal_/.test(j)) return JOINTS.indexOf(j[0] + "_toes"); const k = JOINTS.indexOf(j); if (k >= 0) return k; } return 0; });
  const D = { rest: Object.fromEntries(JOINTS.map((n) => [n, body.rest[n]])) };
  for (const lod of ["hi", "lo"]) {
    const m = M[`${who}_${lod}`], nv = m.p.length / 3, P = new Int16Array(nv * 3), N = new Int8Array(nv * 3), C = new Uint8Array(nv * 3), J = new Uint8Array(nv * 4), G = new Uint8Array(nv * 4);
    for (let v = 0; v < nv; v++) {
      const p = [0, 1, 2].map((k) => m.p[v * 3 + k]), n = [0, 1, 2].map((k) => m.n[v * 3 + k]), x = [0, 0, 0], y = [0, 0, 0], acc = new Map();
      for (let k = 0; k < 4; k++) { const g = m.w[v][k]; if (!g) continue; const T = W[names[m.j[v][k]]], a = qRot(T.q, p), b = qRot(T.q, n); for (let i = 0; i < 3; i++) { x[i] += g * (a[i] + T.t[i]); y[i] += g * b[i]; } const j = idx[m.j[v][k]]; acc.set(j, (acc.get(j) || 0) + g); }
      const e = [...acc].sort((a, b) => b[1] - a[1]).slice(0, 4), s = e.reduce((q, r) => q + r[1], 0), l = Math.hypot(...y) || 1; let left = 255;
      for (let i = 0; i < 3; i++) { P[v * 3 + i] = Math.round(x[i] * 10000); N[v * 3 + i] = Math.round(y[i] / l * 127); C[v * 3 + i] = Math.round(Math.min(1, Math.max(0, m.c[v * 3 + i])) * 255); }
      e.forEach(([j, g], k) => { J[v * 4 + k] = j; const w = k === e.length - 1 ? left : Math.min(left, Math.round(g / s * 255)); G[v * 4 + k] = w; left -= w; });
    }
    D[lod] = { nv, p: b64(P), n: b64(N), c: b64(C), j: b64(J), w: b64(G), t: b64(new Uint16Array(m.t)) };
  }
  out.dancers[who] = D;
}
fs.writeFileSync(dst, JSON.stringify(out)); console.log(dst, fs.statSync(dst).size);
