import { serve } from './serve.mjs';
import { chromium } from '/opt/npm-tools/node_modules/playwright/index.mjs';
import fs from 'node:fs'; import path from 'node:path';
const root = process.cwd(); const files = process.argv.slice(2);
const S = serve(process.cwd()); const srv = S.srv;
const port = srv.address().port;
const b = await chromium.launch({ executablePath:'/usr/bin/google-chrome', args:['--use-angle=swiftshader','--enable-unsafe-swiftshader','--ignore-gpu-blocklist'] });
const pg = await b.newPage({ viewport:{width:900,height:700} });
const logs=[]; pg.on('console', m=>{ if(['error','warning'].includes(m.type())) logs.push(m.type()+': '+m.text()); });
for (const f of files) {
  const t0=Date.now();
  await pg.goto(`http://localhost:${port}/test/view.html?src=../${f}`);
  await pg.waitForFunction(()=>window.__ready===true,{timeout:60000});
  await pg.waitForTimeout(+(process.env.WAIT||1500));
  const out = 'out/shots/'+path.basename(f).replace('.x3d','.png'); fs.mkdirSync('out/shots',{recursive:true});
  await pg.screenshot({path: out});
  console.log(f, 'loaded in', Date.now()-t0, 'ms ->', out);
}
console.log('console errors/warnings:', logs.length); logs.slice(0,15).forEach(l=>console.log('  '+l));
await b.close(); srv.close();
