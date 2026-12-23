// node test.mjs [part/parts]: every dance on every body, against the fingerprints Python made.
import { readFileSync } from 'node:fs';
import * as S from './spring.mjs';
import { readBody, readClip } from './data.mjs';
const [part, parts] = (process.argv[2] || '0/1').split('/').map(Number), file = (f) => { const b = readFileSync(new URL('./data/' + f, import.meta.url)); return b.buffer.slice(b.byteOffset, b.byteOffset + b.length); };
const lab = JSON.parse(new TextDecoder().decode(file('lab.json'))); let ok = 0, bad = 0, i = 0;
for (const who of Object.keys(lab.prints)) {
  const body = readBody(file(who + '.bin'));
  for (const m of lab.moves) {
    if (i++ % parts !== part) continue;
    const clip = readClip(file(`clips/${m.id}.bin`), lab.joints, m, body.sex), run = S.dance(body, S.fk(body, clip), clip, body.settings), p = await S.fingerprint(run.Y);
    if (p === lab.prints[who][m.id]) ok++; else { bad++; console.log('DIFFERENT', who, m.id, p, lab.prints[who][m.id]); }
  }
}
console.log(`${ok} identical, ${bad} different`); process.exit(bad ? 1 : 0);
