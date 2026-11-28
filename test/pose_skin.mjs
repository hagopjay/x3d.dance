// Pose a skinned humanoid through SAI and screenshot: checks the weights deform sensibly.
import { serve } from './serve.mjs';
import { chromium } from '/opt/npm-tools/node_modules/playwright/index.mjs';
import { quatFromEuler, qAxisAngle } from '../web/src/math.js';
const [file, prefix, out] = process.argv.slice(2);
const pose = { l_shoulder: [-20, 0, 120], l_elbow: [-80, 0, 0], r_shoulder: [-70, 0, -30], r_elbow: [-100, 0, 0],
  l_hip: [-60, 0, 10], l_knee: [80, 0, 0], r_knee: [20, 0, 0], r_hip: [-10, 0, 0], vl5: [15, 0, 0], vt6: [5, 15, 0], skullbase: [-10, 30, 0],
  l_carpal_proximal_interphalangeal_2: [60, 0, 0], l_carpal_proximal_interphalangeal_3: [60, 0, 0], l_metacarpophalangeal_4: [70, 0, 0] };
const S = serve(process.cwd());
const b = await chromium.launch({ executablePath:'/usr/bin/google-chrome', args:['--use-angle=swiftshader','--enable-unsafe-swiftshader','--ignore-gpu-blocklist'] });
const pg = await b.newPage({ viewport:{ width: 900, height: 700 } });
await pg.goto(`http://localhost:${S.port()}/test/view.html?src=../${file}`);
await pg.waitForFunction(()=>window.__ready===true,{timeout:90000});
await pg.waitForTimeout(2500);
const rots = Object.entries(pose).map(([j, e]) => [`${prefix}_${j}`, ...qAxisAngle(quatFromEuler(...e))]);
await pg.evaluate((rots) => { const s = document.getElementById('c').browser.currentScene; for (const [n, x, y, z, a] of rots) s.getNamedNode(n).rotation = new X3D.SFRotation(x, y, z, a); }, rots);
await pg.waitForTimeout(1200);
await pg.screenshot({ path: out });
console.log('posed', rots.length, 'joints ->', out);
await b.close(); S.close();
