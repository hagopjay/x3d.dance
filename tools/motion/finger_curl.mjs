// node tools/motion/finger_curl.mjs   writes web/data/finger_curl.json: the relaxed
// hands every clip is danced with, as local quaternions for the 146-joint body.
import fs from "node:fs";
import { Skeleton } from "../../web/src/skeleton.js";
import { fingerCurl } from "../../web/src/style.js";
import { quatFromEuler } from "../../web/src/math.js";
const at = (f) => new URL(`../../web/data/${f}`, import.meta.url), out = {};
for (const who of ["Ada", "Rex"]) {
  const pose = fingerCurl(new Skeleton(JSON.parse(fs.readFileSync(at(`skeleton_${who.toLowerCase()}.json`)))), 1.15);
  out[who] = Object.fromEntries(Object.entries(pose).filter(([j]) => j !== "root").map(([j, v]) => [j, quatFromEuler(...v).map((x) => +x.toFixed(5))]));
}
fs.writeFileSync(at("finger_curl.json"), JSON.stringify(out));
