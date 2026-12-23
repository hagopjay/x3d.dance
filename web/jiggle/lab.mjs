import * as THREE from 'three';
import { OrbitControls } from './vendor/OrbitControls.js';
import { RoomEnvironment } from './vendor/RoomEnvironment.js';
import * as S from './spring.mjs';
import { readBody, readClip } from './data.mjs';
import { Figure } from './figure.mjs';

const $ = (id) => document.getElementById(id), html = (el, list, f) => { el.innerHTML = list.map(f).join(''); return el; };
const clone = (o) => JSON.parse(JSON.stringify(o)), same = (a, b) => JSON.stringify(a) === JSON.stringify(b);
const say = (t) => { $('said').textContent = t; };
const WHO = [['ada', 'Ada'], ['ada_bra', 'Ada, bra top'], ['rex', 'Rex'], ['rex_bare', 'Rex, shirtless']];
const SPEEDS = [[1, '1×'], [0.5, '½'], [0.25, '¼'], [0.1, '⅒']];
const VIEWS = { Front: 0, Side: Math.PI / 2, Back: Math.PI };

// ---------------------------------------------------------------------------------------------- the controls
// [key, label, min, max, step, shown = value * this, unit, what it does]
const TISSUE = [
  ['amount', 'Amount', 0.1, 3, 0.05, 1, '×', 'The one to try first. 2 moves about twice as far, and slower.'],
  ['freq.2', 'Up and down', 1, 15, 0.1, 1, 'Hz', 'Bounces a second. Lower is softer.'],
  ['freq.0', 'Side to side', 1, 15, 0.1, 1, 'Hz'],
  ['freq.1', 'In and out', 1, 15, 0.1, 1, 'Hz'],
  ['zeta', 'Damping', 0, 1.5, 0.01, 1, '', '0 rings on and on. 1 settles without a bounce.'],
  ['beta', 'Stiffening', 0, 6, 0.1, 1, '', 'How much harder it pulls the further it goes.'],
  ['taut', 'Hang support', 1, 6, 0.1, 1, '×', 'Extra pull below rest, like skin going tight.'],
  ['limit', 'Limit', 0.005, 0.08, 0.001, 1000, 'mm', 'The farthest it may ever go. A soft stop starts at 55% of it.'],
  ['ripple', 'Ripple', 0, 2.5, 0.05, 1, '×', 'A second wobble on the round of it, which arrives late and rings on.'],
  ['ripple_hz', 'Ripple speed', 2, 15, 0.1, 1, 'Hz'],
  ['ripple_zeta', 'Ripple damping', 0, 1, 0.01, 1, ''],
  ['radius', 'Size against arms', 0, 0.06, 0.001, 1000, 'mm'],
];
const WORLD = [
  ['gravity', 'Gravity', -1, 3, 0.05, 1, 'g', 'The rest shape already hangs at 1 g. The Moon is 0.17.'],
  ['couple', 'Left to right link', 0, 3, 0.05, 1, 'Hz'],
  ['stop', 'Soft stop strength', 0.5, 8, 0.1, 1, 'm/s'],
  ['friction', 'Arm friction', 0, 1, 0.05, 1, ''],
  ['substeps', 'Solver steps', 1, 24, 1, 1, '', 'For every 1/60 second. The solver adds more by itself when it needs them.'],
];
const METHOD = {
  EXACT: 'Exact solution of the spring for every step. No drift at any step size.', IMPLICIT: 'Backward Euler. Always stable, but it eats the bounce.',
  SYMPLECTIC: 'What most game engines use. Good with small steps.', EXPLICIT: 'Forward Euler. Turn damping down and steps to 1 to watch it gain energy.', XPBD: 'Position based, as in many cloth solvers. Damps more with bigger steps.',
};
const PRESETS = {
  Delivered: () => {},
  Firm: (s) => both(s, (k) => { k.freq = k.freq.map((f) => f * 1.6); k.zeta = 0.32; k.limit *= 0.6; k.ripple *= 0.4; }),
  Soft: (s) => both(s, (k) => { k.amount = 1.4; k.ripple = 1.4; }),
  Moon: (s) => { s.gravity = 0.17; both(s, (k) => { k.zeta = 0.15; }); },
  Ringing: (s) => both(s, (k) => { k.zeta = 0.04; }),
  Cartoon: (s) => both(s, (k) => { k.amount = 1.9; k.zeta = 0.09; k.beta = 0.3; k.ripple = 2; }),
};
const both = (s, f) => { f(s.breast); f(s.glute); };

let lab, body, clip, pose, fps = 50, run, st, base, kind = 'breast', speed = 1, playing = true, compare = true, heat = false, view = 'Front';
let Y0 = null, Y1 = null, f0 = 0, part = 0, figures = [], undo = [], redo = [], trace = [], ready = false, shift = [0, 0], turnTo = null;
const bodies = {}, clips = {}, poses = new Map(), get = (o, k) => (k.startsWith('freq.') ? o.freq[+k[5]] : o[k]), put = (o, k, v) => { if (k.startsWith('freq.')) o.freq[+k[5]] = v; else o[k] = v; };

async function fetchBuf(url) {
  const r = await fetch(url); if (!r.ok) throw new Error(`${url}: ${r.status}`);
  const total = +r.headers.get('content-length'), rd = r.body?.getReader(); if (!rd) return r.arrayBuffer();
  const parts = []; let n = 0;
  for (;;) { const { done, value } = await rd.read(); if (done) break; parts.push(value); n += value.length; $('waiting').textContent = `Fetching the dancers, ${(n / 1048576).toFixed(1)} MB`; if (total) $('got').value = Math.min(1, n / total); }
  const out = new Uint8Array(n); let o = 0; for (const p of parts) { out.set(p, o); o += p.length; } return out.buffer;
}

// Standing still on a table that shakes: the plainest way to see a spring's own frequency.
function shaken() {
  const hz = +$('shakeHz').value, mm = +$('shakeMm').value, per = 50 / hz, frames = Math.max(8, Math.round(per * Math.max(1, Math.round(100 / per)))), cycles = Math.max(1, Math.round(frames / per));
  const root = new Float32Array(3 * frames), quats = new Float32Array(4);
  for (let i = 0; i < frames; i++) root[3 * i + 1] = mm / 1000 * (1 - Math.cos(2 * Math.PI * cycles * i / frames)) / 2;
  return { joints: ['humanoid_root'], frames, root, quats: new Float32Array(4 * frames).map((_, i) => (i % 4 ? 0 : 1)), beats: frames / 50 * st.bpm / 60 };
}
async function setClip(id) {
  st.clip = id; $('shaker').hidden = id !== 'shake';
  if (id === 'shake') { clip = shaken(); pose = S.fk(body, clip, fingers()); }
  else {
    clips[id] ??= fetch(`./data/clips/${id}.bin`).then((r) => { if (!r.ok) throw new Error(r.status); return r.arrayBuffer(); });
    const want = id, b = body, buf = await clips[id]; if (st.clip !== want || body !== b) return;
    clip = readClip(buf, lab.joints, lab.moves.find((m) => m.id === id), body.sex);
    const key = body.who + id; if (!poses.has(key)) { poses.set(key, S.fk(body, clip, fingers())); if (poses.size > 6) poses.delete(poses.keys().next().value); }
    pose = poses.get(key);
  }
  const x = clip.root, mid = (k) => { let a = Infinity, b = -Infinity; for (let i = k; i < x.length; i += 3) { a = Math.min(a, x[i]); b = Math.max(b, x[i]); } return (a + b) / 2; };
  shift = [mid(0), mid(2)]; workerHas = false; $('seek').max = clip.frames - 1; restart(0);
}
const fingers = () => Object.fromEntries(Object.entries(lab.curl[body.sex === 'female' ? 'Ada' : 'Rex']).map(([j, [x, y, z, w]]) => [j, [w, x, y, z]]));

// Start the springs at a frame, already in stride: they play the second before it first.
function restart(frame) {
  fps = S.fpsOf(clip, st.bpm); run = new S.Run(body, pose, fps, st); const T = clip.frames, lead = Math.ceil(fps);
  run.step = ((frame - lead) % T + T * 8) % T; trace = [];
  for (let i = 0; i < lead; i++) step(); part = 0; prove();
}
function step() {
  Y0 = Y1; Y1 = run.frame(); f0 = (run.step - 1 + clip.frames) % clip.frames; if (!Y0) Y0 = Y1;
  trace.push(S.REGIONS.map((r) => Y1[r].map((v, i) => v + Y1[r + '_tip'][i]))); if (trace.length > 1200) trace.shift();
}

// ---------------------------------------------------------------------------------------------- proof against Python
let worker = null, workerHas = false, job = 0, timer = 0;
try { worker = new Worker(new URL('./worker.mjs', import.meta.url), { type: 'module' }); worker.onmessage = ({ data }) => proved(data); worker.onerror = () => { worker = null; $('match').textContent = 'The check could not start'; }; } catch { worker = null; }
function prove() { clearTimeout(timer); $('match').textContent = 'Checking'; $('matchNote').textContent = 'Playing the whole loop once more in the background.'; timer = setTimeout(sendProof, 350); }
function sendProof() {
  if (!worker) { $('match').textContent = 'The check could not start'; $('matchNote').textContent = 'This browser blocked the background worker.'; return; }
  const b = { who: body.who, joints: body.joints, parents: body.parents, centres: body.centres, regions: body.regions };
  worker.postMessage({ id: ++job, settings: clone(st), ...(workerHas ? {} : { body: b, clip }) }); workerHas = true;
}
function proved({ id, print, peak, clamped }) {
  if (id !== job) return;
  const ref = same(st, { ...base, clip: st.clip }) && lab.prints[body.who][st.clip], big = (k) => Math.max(peak[k + '_L'], peak[k + '_R']).toFixed(1);
  $('match').textContent = st.clip === 'shake' ? 'Shaking table' : ref ? (ref === print ? 'Yes, every bit' : 'No, the bits differ') : 'Your own settings';
  $('matchNote').textContent = `Fingerprint ${print}. Peak in this loop: chest ${big('breast')} mm, glutes ${big('glute')} mm${clamped ? `, hard limit hit ${clamped} times` : ''}. `
    + (st.clip === 'shake' ? 'Python has no shaking table, so pick a dance to compare.' : ref ? `Python's is ${ref}.` : 'Run the command below with your settings. Python will print the same fingerprint.');
}

// ---------------------------------------------------------------------------------------------- settings
let held = null;
function change(f, live) {
  held ??= clone(st); f(st); run.set(st); prove();
  if (!live) { if (!same(held, st)) { undo.push(held); if (undo.length > 100) undo.shift(); redo = []; } held = null; } show(); keep();
}
function travel(from, to) {
  if (!from.length) return; to.push(clone(st)); const s = from.pop(), bpm = st.bpm; Object.assign(st, s, { who: st.who, clip: st.clip }); show(); keep();
  if (st.bpm !== bpm) restart(f0); else { run.set(st); prove(); }
}
const keep = () => { try { localStorage.setItem('jiggle-lab-2', JSON.stringify(st)); } catch { /* private window */ } };
const rowId = (g, k) => `${g}-${k.replace('.', '')}`;
function rows(el, g, defs) {
  html(el, defs, ([k, label, lo, hi, step, x, unit, note]) => { const id = rowId(g, k); return `<div class="s" id="${id}-row"><label for="${id}">${label}</label><span><input type="number" id="${id}-n" aria-label="${label}, exact" min="${lo * x}" max="${hi * x}" step="any"> ${unit}</span><input type="range" id="${id}" min="${lo}" max="${hi}" step="${step}">${note ? `<small>${note}</small>` : ''}</div>`; });
  for (const [k, , lo, hi, , x] of defs) {
    const id = rowId(g, k), at = (s) => (g === 'tissue' ? s[kind] : s), whole = k === 'substeps';
    $(id).oninput = (e) => change((s) => put(at(s), k, +e.target.value), true);
    $(id).onchange = (e) => change((s) => put(at(s), k, +e.target.value));
    $(id + '-n').onchange = (e) => { const v = parseFloat(e.target.value); if (Number.isFinite(v)) change((s) => put(at(s), k, whole ? Math.round(Math.min(hi, Math.max(lo, v))) : Math.min(hi, Math.max(lo, v / x)))); else show(); };
  }
}
function show() {
  const fill = (g, defs, s, d) => { for (const [k, , , , , x] of defs) { const id = rowId(g, k), v = get(s, k); $(id).value = v; if (document.activeElement !== $(id + '-n')) $(id + '-n').value = +(v * x).toPrecision(5); $(id + '-row').classList.toggle('changed', v !== get(d, k)); } };
  fill('tissue', TISSUE, st[kind], base[kind]); fill('world', WORLD, st, base);
  $('method').value = st.method; $('methodNote').textContent = METHOD[st.method]; $('arms').setAttribute('aria-pressed', st.arms); $('bpm').value = st.bpm; $('clip').value = st.clip;
  $('undo').disabled = !undo.length; $('redo').disabled = !redo.length; $('tab-breast').textContent = body.sex === 'female' ? 'Chest' : 'Pecs';
  for (const k of ['breast', 'glute']) $('tab-' + k).setAttribute('aria-selected', k === kind);
  $('cmd').textContent = `python3 jiggle.py settings.json cast clips`; $('tags').hidden = !compare;
  $('shakeHzOut').textContent = `${(+$('shakeHz').value).toFixed(1)} Hz`; $('shakeMmOut').textContent = `${$('shakeMm').value} mm`;
  for (const b of document.querySelectorAll('[data-on]')) { const [k, v] = b.dataset.on.split(':'); b.setAttribute('aria-pressed', { who: body.who, speed: String(speed), view }[k] === v); }
}
function valid(s, d) {                     // a pasted or remembered set: numbers where numbers belong, nothing else kept
  const o = clone(d), num = (v, lo, hi, name) => { if (typeof v !== 'number' || !Number.isFinite(v) || v < lo || v > hi) throw new Error(`${name} should be between ${lo} and ${hi}`); return v; };
  for (const k of ['breast', 'glute']) for (const [key, name, lo, hi] of TISSUE) { const v = key === 'amount' ? s?.[k]?.amount ?? 1 : key.startsWith('freq.') ? s?.[k]?.freq?.[+key[5]] : s?.[k]?.[key]; put(o[k], key, num(v, lo, hi, name)); }
  for (const [key, name, lo, hi] of WORLD) o[key] = num(s[key] ?? d[key], lo, hi, name);
  o.substeps = Math.round(o.substeps); o.bpm = num(s.bpm ?? d.bpm, 60, 180, 'BPM'); if (S.METHODS.includes(s.method)) o.method = s.method; o.arms = s.arms !== false; return o;
}

// ---------------------------------------------------------------------------------------------- the stage
// WebGPU where there is one, WebGL 2 elsewhere, and WebGL 2 from then on if WebGPU stops working.
const flag = (v) => { try { if (v) sessionStorage.setItem('jiggle-lab-gl', v); return sessionStorage.getItem('jiggle-lab-gl'); } catch { return null; } };
const force = new URLSearchParams(location.search).get('gl') === '1' || flag() === '1', renderer = new THREE.WebGPURenderer({ canvas: $('view'), antialias: true, forceWebGL: force });
const scene = new THREE.Scene(), camera = new THREE.PerspectiveCamera(28, 1, 0.1, 40), orbit = new OrbitControls(camera, $('view')), stage = new THREE.Color();
orbit.target.set(0, 0.92, 0); orbit.enablePan = false; orbit.minDistance = 2.6; orbit.maxDistance = 12; orbit.maxPolarAngle = 1.6; orbit.enableDamping = true;
orbit.addEventListener('start', () => { turnTo = null; });
renderer.toneMapping = THREE.NoToneMapping; renderer.shadowMap.enabled = true; renderer.shadowMap.type = THREE.PCFShadowMap;
const key = new THREE.DirectionalLight(0xfff4e2, 2.3), rim = new THREE.DirectionalLight(0xffffff, 1.1); key.position.set(-2.4, 4.2, 3.4); rim.position.set(3, 3, -3.5); key.castShadow = true;
Object.assign(key.shadow.camera, { left: -2.6, right: 2.6, top: 2.4, bottom: -1.6, near: 1, far: 11 }); key.shadow.mapSize.set(2048, 2048); key.shadow.bias = -0.0006; key.shadow.normalBias = 0.012; key.shadow.radius = 5;
key.target.position.set(0, 0.8, 0); scene.add(key, key.target, rim);
const floor = new THREE.Mesh(new THREE.PlaneGeometry(30, 30), new THREE.ShadowMaterial({ opacity: 0.26 })); floor.rotation.x = -Math.PI / 2; floor.receiveShadow = true; scene.add(floor);
function paint() { stage.set(getComputedStyle(document.querySelector('main')).backgroundColor); scene.background = stage; ink = ['--l', '--r', '--soft', '--line', '--ink'].map((v) => { const s = document.createElement('i'); s.style.color = `var(${v})`; document.body.append(s); const c = getComputedStyle(s).color; s.remove(); return c; }); }
let ink = [];
function fit() {
  const w = $('view').clientWidth, h = $('view').clientHeight; if (!w || !h) return; renderer.setPixelRatio(Math.min(devicePixelRatio, 2)); renderer.setSize(w, h, false); camera.aspect = w / h; camera.updateProjectionMatrix();
  const t = Math.tan(camera.fov * Math.PI / 360), need = Math.max(1.16 / t, (compare ? 1.15 : 0.7) / (t * camera.aspect)); orbit.maxDistance = need * 2; const d = camera.position.clone().sub(orbit.target); d.setLength(need); camera.position.copy(orbit.target).add(d);
}
function look(name) { view = name; turnTo = VIEWS[name]; show(); }
function pair() {
  for (const f of figures) { scene.remove(f.mesh); f.dispose(); } figures = [new Figure(body)]; if (compare) figures.unshift(new Figure(body)); figures.forEach((f) => scene.add(f.mesh)); place(); fit();
}
function place() { figures.forEach((f, i) => { const side = figures.length > 1 ? (i ? 0.56 : -0.56) : 0, a = orbit.getAzimuthalAngle(); f.mesh.position.set(side * Math.cos(a) - shift[0], 0, -side * Math.sin(a) - shift[1]);
    if (figures.length > 1) { const tag = $('tags').children[i], x = (spot.set(side * Math.cos(a), 0, -side * Math.sin(a)).project(camera).x + 1) / 2 * $('view').clientWidth; tag.style.transform = `translateX(${(x - tag.offsetWidth / 2).toFixed(1)}px)`; } }); }
const spot = new THREE.Vector3();

async function setWho(who) {
  bodies[who] ??= fetchBuf(`./data/${who}.bin`).then(readBody); const b = await bodies[who], old = base; body = b; base = clone(b.settings);
  if (st && old) { const s = { ...clone(base), clip: st.clip, bpm: st.bpm }; if (old.who.slice(0, 3) === who.slice(0, 3)) for (const k in st) if (k !== 'who') s[k] = st[k]; st = s; undo = []; redo = []; base.bpm = 125; }
  else { st = clone(base); try { const m = JSON.parse(localStorage.getItem('jiggle-lab-2')); if (m?.who === who) { st = { ...valid(m, base), clip: lab.moves.some((x) => x.id === m.clip) ? m.clip : base.clip }; } } catch { /* nothing usable remembered */ } }
  await setClip(st.clip); pair(); show(); keep();
}

// ---------------------------------------------------------------------------------------------- the graphs
let hover = null;
function graphs() {
  const c = $('scope'), w = c.clientWidth, h = c.clientHeight, dpr = Math.min(devicePixelRatio, 2); if (c.width !== Math.round(w * dpr)) { c.width = Math.round(w * dpr); c.height = Math.round(h * dpr); }
  const g = c.getContext('2d'); g.setTransform(dpr, 0, 0, dpr, 0, 0); g.clearRect(0, 0, w, h); g.font = '500 13px "Familjen Grotesk",system-ui,sans-serif'; g.textBaseline = 'middle';
  const lim = (S.feel(st[kind]).limit + S.TIP_LIMIT * st[kind].ripple) * 1000, n = Math.max(2, Math.round(fps * 4)), first = kind === 'breast' ? 0 : 2, left = 92, right = 48, W = w - left - right, H = h / 3, now = hover !== null && !playing ? hover : 1, at = Math.max(0, trace.length - n) + Math.round(now * (Math.min(n, trace.length) - 1));
  [['Up and down', 1], ['Side to side', 0], ['In and out', 2]].forEach(([name, a], i) => {
    const mid = H * (i + 0.5), k = (H / 2 - 5) / lim;
    g.lineWidth = 1; g.strokeStyle = ink[3]; g.beginPath(); g.moveTo(left, mid); g.lineTo(left + W, mid); g.stroke(); g.setLineDash([3, 4]); for (const s of [-1, 1]) { g.beginPath(); g.moveTo(left, mid + s * lim * k); g.lineTo(left + W, mid + s * lim * k); g.stroke(); } g.setLineDash([]);
    g.fillStyle = ink[2]; g.textAlign = 'left'; g.fillText(name, 0, mid); g.fillText(`±${lim.toFixed(0)}`, left + W + 8, mid);
    const from = Math.max(0, trace.length - n);
    for (const s of [0, 1]) { g.strokeStyle = ink[s]; g.lineWidth = 2; g.lineJoin = 'round'; g.beginPath(); for (let j = from; j < trace.length; j++) { const x = left + W * (j - from) / (n - 1), y = mid - trace[j][first + s][a] * 1000 * k; if (j === from) g.moveTo(x, y); else g.lineTo(x, y); } g.stroke(); }
  });
  if (hover !== null && !playing) { const x = left + W * hover; g.strokeStyle = ink[4]; g.lineWidth = 1; g.beginPath(); g.moveTo(x, 0); g.lineTo(x, h); g.stroke(); }
  const y = trace[at]; if (y) { const mm = (v) => (v * 1000).toFixed(1); $('now').innerHTML = `${hover !== null && !playing ? 'At the line' : 'Now'}, up ${`<b>${mm(y[first][1])}</b> and <b>${mm(y[first + 1][1])}</b>`} mm. Dashed lines are the limit. The graphs show the last 4 seconds.`; }
}

// ---------------------------------------------------------------------------------------------- run
let last = 0, tick = 0;
function frame(t) {
  const dt = Math.min(0.1, (t - last) / 1000 || 0); last = t; if (!ready) return;
  if (playing) { part += dt * speed * fps; let n = 0; while (part >= 1 && n++ < 8) { step(); part -= 1; } if (part >= 1) part = 0; $('seek').value = f0; }
  if (turnTo !== null) { const a = orbit.getAzimuthalAngle(); let d = turnTo - a; d = Math.atan2(Math.sin(d), Math.cos(d)); const go = Math.abs(d) < 0.01 || matchMedia('(prefers-reduced-motion:reduce)').matches ? d : d * Math.min(1, dt * 7), v = camera.position.clone().sub(orbit.target).applyAxisAngle(THREE.Object3D.DEFAULT_UP, go); camera.position.copy(orbit.target).add(v); if (Math.abs(d) < 0.01) turnTo = null; }
  orbit.update(); place(); const T = clip.frames, i0 = (f0 + T - 1) % T, lim = S.feel(st[kind]).limit + S.TIP_LIMIT * st[kind].ripple;
  figures.forEach((f, i) => { const on = figures.length === 1 || i === 1; f.draw(pose, i0, f0, playing || part ? Math.min(1, part) : 1, on ? Y0 : null, on ? Y1 : null, heat && on, lim * 0.7); });
  if (tick++ % 2 === 0) graphs(); renderer.render(scene, camera);
}

async function start() {
  lab = await fetch('./data/lab.json').then((r) => r.json());
  html($('clip'), [...lab.moves, { id: 'shake', name: 'Shaking table' }], (m) => `<option value="${m.id}">${m.name.replace(/[<&]/g, '')}</option>`);
  html($('who'), WHO, ([k, n]) => `<button data-on="who:${k}">${n}</button>`); html($('speed'), SPEEDS, ([k, n]) => `<button data-on="speed:${k}">${n}</button>`); html($('views'), Object.keys(VIEWS), (k) => `<button data-on="view:${k}">${k}</button>`);
  html($('presets'), Object.keys(PRESETS), (k) => `<button data-p="${k}">${k}</button>`); html($('method'), S.METHODS, (m) => `<option value="${m}">${{ EXACT: 'Exact', IMPLICIT: 'Implicit Euler', SYMPLECTIC: 'Symplectic Euler', EXPLICIT: 'Explicit Euler', XPBD: 'XPBD' }[m]}</option>`);
  rows($('tissue'), 'tissue', TISSUE); rows($('world'), 'world', WORLD);
  const press = (id, f) => $(id).addEventListener('click', (e) => { const b = e.target.closest('button'); if (b) f(b.dataset.on?.split(':')[1] ?? b.dataset.p, b); }), fail = (e) => { say(`Could not load that: ${e.message}`); };
  press('who', (k) => setWho(k).catch(fail)); press('speed', (k) => { speed = +k; show(); }); press('views', look);
  press('presets', (k) => change((s) => { const b = clone(base); PRESETS[k](b); Object.assign(s, b, { clip: s.clip, bpm: s.bpm }); }));
  press('kind', (_, b) => { kind = b.id.slice(4); show(); }); press('undo', () => travel(undo, redo)); press('redo', () => travel(redo, undo));
  press('reset', () => change((s) => Object.assign(s, clone(base), { clip: s.clip, bpm: s.bpm }))); press('arms', () => change((s) => { s.arms = !s.arms; })); $('method').onchange = (e) => change((s) => { s.method = e.target.value; });
  press('compare', (_, b) => { compare = !compare; b.setAttribute('aria-pressed', compare); pair(); show(); }); press('heat', (_, b) => { heat = !heat; b.setAttribute('aria-pressed', heat); });
  const go = (on) => { playing = on; $('play').textContent = on ? 'Pause' : 'Play'; if (!on) part = 0; };
  press('play', () => go(!playing)); press('next', () => { go(false); step(); $('seek').value = f0; }); $('seek').oninput = (e) => { go(false); restart(+e.target.value); };
  press('jolt', () => { for (const r of S.REGIONS) { const g = run.regs[r]; g.u = [g.u[0], g.u[1] - 1, g.u[2]]; } if (!playing) go(true); });
  $('clip').onchange = (e) => setClip(e.target.value).then(() => { show(); keep(); }, fail); for (const k of ['shakeHz', 'shakeMm']) { $(k).oninput = show; $(k).onchange = () => setClip('shake'); }
  $('bpm').onchange = (e) => { const v = Math.round(+e.target.value); held = clone(st); if (v >= 60 && v <= 180 && v !== st.bpm) { undo.push(held); redo = []; st.bpm = v; restart(f0); keep(); } held = null; show(); };
  const copy = (t, what) => navigator.clipboard.writeText(t).then(() => say(`${what} copied.`), () => { $('paste').value = t; $('paste').select(); say('Copying is blocked here, so it is in the box. Copy it from there.'); });
  press('copy', () => copy(JSON.stringify(st, null, 1), 'Settings')); press('copyCmd', () => copy($('cmd').textContent, 'Command'));
  $('paste').oninput = (e) => { const t = e.target.value.trim(); if (!t) return; try { const s = valid(JSON.parse(t), base), bpm = st.bpm; change((x) => Object.assign(x, s, { who: x.who, clip: x.clip })); if (st.bpm !== bpm) restart(f0); e.target.value = ''; say('Settings loaded.'); } catch (x) { say(x instanceof SyntaxError ? 'That is not a complete settings block yet.' : x.message); } };
  $('scope').onpointermove = (e) => { const b = $('scope').getBoundingClientRect(); hover = Math.min(1, Math.max(0, (e.clientX - b.left - 92) / (b.width - 140))); }; $('scope').onpointerleave = () => { hover = null; };
  addEventListener('keydown', (e) => { if (e.target.matches('input,select,textarea,button')) return; if (e.key === ' ') { e.preventDefault(); $('play').click(); } if (e.key === '.') $('next').click(); });
  renderer.onDeviceLost = () => { if (renderer.backend.isWebGPUBackend && flag('1')) location.reload(); };
  await renderer.init(); const pm = new THREE.PMREMGenerator(renderer); scene.environment = pm.fromScene(new RoomEnvironment(), 0.04).texture; scene.environmentIntensity = 0.55;
  camera.position.set(1.9, 1.25, 5.6); paint(); let who = 'ada'; try { who = JSON.parse(localStorage.getItem('jiggle-lab-2'))?.who ?? who; } catch { /* first visit */ } if (!WHO.some(([k]) => k === who)) who = 'ada';
  await setWho(who); $('about').textContent = `Drawn with ${renderer.backend.isWebGPUBackend ? 'WebGPU' : 'WebGL 2'}. The springs run in 64-bit numbers on the processor, because graphics chips only offer 32. Dance data: ${lab.credit}`;
  const ro = new ResizeObserver(fit); ro.observe($('view')); new MutationObserver(paint).observe(document.documentElement, { attributes: true, attributeFilter: ['data-theme'] }); matchMedia('(prefers-color-scheme:dark)').addEventListener('change', paint);
  $('wait').hidden = true; ready = true; window.lab = { get state() { return { st, f0, fps, gpu: !!renderer.backend.isWebGPUBackend, match: $('match').textContent }; } };
}
renderer.setAnimationLoop(frame);
start().catch((e) => { console.error(e); $('waiting').textContent = `The lab could not start: ${e.message}`; $('got').hidden = true; });
