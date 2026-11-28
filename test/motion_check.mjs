import { serve } from './serve.mjs';
// Load an exported performance in X_ITE and confirm HAnimMotion moves joints.
import { chromium } from '/opt/npm-tools/node_modules/playwright/index.mjs';
import fs from 'node:fs'; import path from 'node:path';
const root = process.cwd(); const file = process.argv[2];
const S = serve(process.cwd()); const srv = S.srv;
const b = await chromium.launch({ executablePath:'/usr/bin/google-chrome', args:['--use-angle=swiftshader','--enable-unsafe-swiftshader','--ignore-gpu-blocklist'] });
const pg = await b.newPage({ viewport:{width:960,height:600} });
const errs=[]; pg.on('console', m=>{ if(m.type()==='error') errs.push(m.text()); });
await pg.goto(`http://localhost:${srv.address().port}/test/view.html?src=../${file}`);
await pg.waitForFunction(()=>window.__ready===true,{timeout:90000});
const read = () => pg.evaluate(()=>{ const s=document.getElementById('c').browser.currentScene; const out={};
  for (const n of ['Ada_l_knee','Rex_l_knee','Ada_humanoid_root','Rex_vt6']) { const node=s.getNamedNode(n); out[n]={rot: node.rotation.toString(), tr: node.translation.toString()}; } return out; });
await pg.waitForTimeout(1200); const a = await read(); await pg.screenshot({path:'out/shots/performance_t1.png'});
await pg.waitForTimeout(1700); const c = await read(); await pg.screenshot({path:'out/shots/performance_t2.png'});
console.log(JSON.stringify({t1:a, t2:c}, null, 1));
console.log('moved:', Object.keys(a).filter(k=>a[k].rot!==c[k].rot||a[k].tr!==c[k].tr).length, 'of', Object.keys(a).length, '| console errors', errs.length, errs.slice(0,3));
await b.close(); srv.close();
