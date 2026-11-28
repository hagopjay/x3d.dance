// Before/after: the same 4 clips and seeds with default genomes, at any checkout of this repo.
//   node test/before_after.mjs <repo-root> > out.json   (e.g. a git worktree at an older commit)
import fs from "node:fs";
const root = process.argv[2];
const { perform, pcmFor } = await import(`${root}/test/witness_run.mjs`);
const { witness } = await import(`${root}/web/src/witness.js`);
const limits = JSON.parse(fs.readFileSync(`${root}/dance/limits.json`));
const srcs = [["house","house",0],["hiphop","hiphop",0],["funk","funk",0],["DQ 1:00","/tmp/audio/dq.f32",60]];
const out = {};
for (const [nm,src,from] of srcs) { const { ada, rex, ta, tr } = perform(pcmFor(src, 20, from), {});
  for (const [d,t,p] of [[ada,ta,tr],[rex,tr,ta]]) for (const w of witness(t, limits, {dancer:d, partner:p})) { (out[w.witness] ||= []).push({ clip: nm, who: d.name, v: w.value, s: w.status, gate: w.gate !== false }); } }
console.log(JSON.stringify(out));
