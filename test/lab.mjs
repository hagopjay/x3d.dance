import { serve } from './serve.mjs';
// Drive the real lab page headless: start a demo groove, let them dance,
// rate, screenshot a sequence, export, and report console errors.
import { chromium } from '/opt/npm-tools/node_modules/playwright/index.mjs';
import fs from 'node:fs'; import path from 'node:path';
const root = path.join(process.cwd(), 'web'); const style = process.argv[2] || 'house'; const frames = +(process.argv[3] || 12);
const S = serve(root); const srv = S.srv;
const b = await chromium.launch({ executablePath:'/usr/bin/google-chrome', args:['--use-angle=swiftshader','--enable-unsafe-swiftshader','--autoplay-policy=no-user-gesture-required'] });
const pg = await b.newPage({ viewport:{width:1280,height:760}, acceptDownloads:true });
const logs=[]; pg.on('console', m=>{ logs.push(m.type()+': '+m.text()); });
pg.on('pageerror', e=>logs.push('pageerror: '+e.message));
await pg.goto(`http://localhost:${srv.address().port}/index.html`);
await pg.waitForFunction(()=>!!window.__lab,{timeout:90000});
await pg.click(`[data-demo="${style}"]`);
fs.mkdirSync('out/lab',{recursive:true});
const t0=Date.now(); const snaps=[];
await pg.waitForTimeout(6000);
for (let i=0;i<frames;i++) {
  await pg.screenshot({path:`out/lab/${style}_${String(i).padStart(3,'0')}.png`});
  const s = await pg.evaluate(()=>{ const L=window.__lab; const o=L.obs; return { bpm:o?.bpm, sync:o?.syncopation, conf:o?.confidence, ada:L.dancers.ada.cur?.move.id, rex:L.dancers.rex.cur?.move.id, ac:L.dancers.ada.mind.confidence, rc:L.dancers.rex.mind.confidence }; });
  snaps.push(s);
  if (i===4) await pg.keyboard.press('a');
  if (i===6) await pg.keyboard.press('m');
  await pg.waitForTimeout(+(process.env.STEP||250));
}
const [dl] = await Promise.all([pg.waitForEvent('download'), pg.click('#exp-perf')]);
await dl.saveAs(`out/lab/performance_${style}.x3d`);
console.log(JSON.stringify(snaps.filter((_,i)=>i%3===0)));
const bad = logs.filter(l=>/error/i.test(l) && !/404|GL Driver/.test(l));
console.log('elapsed', Date.now()-t0, 'ms; console errors:', bad.length); bad.slice(0,8).forEach(l=>console.log('  '+l));
console.log(logs.filter(l=>/lab ready|now playing|audio |trained|untrained/.test(l)).join('\n'));
await b.close(); srv.close();
