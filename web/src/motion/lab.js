// moves.html: the controls. The dancing itself is stage.js, breed.js and the clips.
import { makeStage } from "./stage.js";
import { Body } from "./body.js";
import { unpack } from "./clips.js";
import { breed, robotize, BREED } from "./breed.js";
import { measure, reference, distance } from "./human.js";
import { balance } from "./balance.js";
import { STYLES, render as renderDrums } from "../synth.js";
import { rng } from "../math.js";

const $ = (id) => document.getElementById(id), WHO = ["Ada", "Rex"], STILL = new URLSearchParams(location.search).has("still");

// ---------------------------------------------------------------- loading
const FILES = { bodies: 510594, captured: 1432679, evolved: 3910000, skeleton_ada: 17505, skeleton_rex: 17543 };
async function load() {
  const total = Object.values(FILES).reduce((a, b) => a + b), got = {}, out = {};
  const tell = () => { const n = Math.min(total, Object.values(got).reduce((a, b) => a + b, 0)); $("waitBar").value = n / total; $("waitText").textContent = `Loading the dancers: ${(n / 1e6).toFixed(1)} of ${(total / 1e6).toFixed(1)} MB`; };
  await Promise.all(Object.keys(FILES).map(async (name) => {
    const res = await fetch(`data/${name}.json`); if (!res.ok) throw new Error(`${name}.json answered ${res.status}`);
    const reader = res.body.getReader(), parts = []; got[name] = 0;
    for (;;) { const { done, value } = await reader.read(); if (done) break; parts.push(value); got[name] += value.length; tell(); }
    out[name] = JSON.parse(await new Blob(parts).text());
  }));
  return out;
}

let data;
try { data = await load(); } catch (e) { $("waitBar").hidden = true; $("waitText").textContent = `The dancers did not load (${e.message}). Reload the page to try again.`; throw e; }
const bodies = { Ada: new Body(data.skeleton_ada), Rex: new Body(data.skeleton_rex) };
const stage = makeStage($("view"), data.bodies, bodies);

// ---------------------------------------------------------------- clips
const clips = new Map(), opened = new Map();
for (const c of data.captured.clips) clips.set(c.id, { ...c, kind: c.pair ? "pair" : "captured" });
for (const c of data.evolved.clips) clips.set(c.id, c);
const nameOf = (id) => clips.get(id)?.name || id;
function open(id, who, which = "dancers") { const key = `${id}/${who}/${which}`; if (!opened.has(key)) opened.set(key, unpack(clips.get(id)[which][who])); return opened.get(key); }
const GROUPS = [["captured", "Real dancers, captured"], ["pair", "Real couples, captured"], ["bred", "Bred: one dancer's legs, another's arms"], ["machine", "Machine"], ["rebuilt", "Hand-written, rebuilt"]];
const solo = [...clips.values()].filter((c) => c.kind === "captured");
let ref; // measured once, when a live score is first needed; the same half of the dancers evolution saw is left out
const realDancers = () => (ref ||= reference(solo.filter((c) => !data.evolved.seen.includes(c.id)).map((c) => measure(bodies.Ada, open(c.id, "Ada")))));

// ---------------------------------------------------------------- state
const S = { mode: "compare", compare: "running_man", dance: "salsa", crowd: "bred_1", dancer: "Ada", robot: 0, seed: 1, speed: 1, bpm: 120, playing: true, shift: 0 };
const clock = { beat: 0, last: null, audio: null };
const REAL = data.evolved.real; // how far captured dancers themselves sit from the others

function tag(text, isNew) { const el = document.createElement("div"); el.className = isNew ? "tag new" : "tag"; el.textContent = text; $("tags").append(el); return el; }
let tags = [];
function placeTags() { const w = $("stage").clientWidth, h = $("stage").clientHeight; for (const { el, d, y } of tags) { const [x, v] = stage.project(d, y); el.style.transform = `translate(${x * w}px, ${v * h}px) translate(-50%, -100%)`; } }

let framed = {};
function setTroupe(list, view) { stage.clear(); $("tags").textContent = ""; tags = list.map((o) => { const d = stage.add(o); return o.tag ? { el: tag(o.tag, o.isNew), d, y: o.who === "Rex" ? 2.02 : 1.86 } : null; }).filter(Boolean); framed = view; stage.frame(view); }

function meters(rows, note) {
  $("meters").innerHTML = ""; for (const [label, value, cls] of rows) { const row = document.createElement("div"); row.className = "meter"; const a = document.createElement("span"), b = document.createElement("i"), c = document.createElement("span"); a.textContent = label; b.className = cls; b.style.width = `${Math.min(100, value / 2.5 * 100)}%`; c.className = "num"; c.textContent = value.toFixed(2); row.append(a, b, c); $("meters").append(row); }
  $("scoreNote").textContent = note;
}

/** A clip moved so that it dances around its own spot, with how far it wanders from it. */
const spots = new WeakMap();
function spot(clip) {
  if (spots.has(clip)) return spots.get(clip);
  const lo = [0, 2].map((k) => Math.min(...clip.frames.map((f) => f.p[k]))), hi = [0, 2].map((k) => Math.max(...clip.frames.map((f) => f.p[k]))), x = (lo[0] + hi[0]) / 2, z = (lo[1] + hi[1]) / 2;
  const out = { clip: { ...clip, frames: clip.frames.map((f) => ({ p: [f.p[0] - x, f.p[1], f.p[2] - z], q: f.q })) }, wide: hi[0] - lo[0], deep: hi[1] - lo[1] };
  spots.set(clip, out); return out;
}
/** Stand dancers in a row and frame everywhere they go. */
function row(list, view = {}) {
  const at = list.map((o) => spot(o.clip)), gap = 1.4, n = list.length; // they travel together, so the gap never closes
  return [list.map((o, i) => ({ ...o, clip: at[i].clip, x: (i - (n - 1) / 2) * gap })), { width: n * gap + 0.45 + Math.max(...at.map((a) => a.wide)), depth: Math.max(...at.map((a) => a.deep)), ...view }];
}

function compare() {
  const c = clips.get(S.compare), list = [], people = S.dancer === "both" ? WHO : [S.dancer];
  for (const who of people) list.push({ who, clip: open(c.id, who, "before"), tag: "Today" }, { who, clip: open(c.id, who), tag: "Rebuilt", isNew: true });
  setTroupe(...row(list, { azimuth: 0.14, height: 2.75 }));
  const score = c.score[people[0]]; meters([["Today", score.before, ""], ["Rebuilt", score.after, "new"], ["Real", REAL, "real"]], "Shorter is closer to the middle of the captured dancers. A real dancer sits near 1, so anything under that is close enough.");
  $("about").textContent = `Same steps, same counts. The rebuilt one borrows hip and spine life from ${nameOf(c.donor)}.`;
}

const ABOUT = {
  captured: (c) => `A real dancer, fitted to these bodies. Captured near ${Math.round(c.bpm)} beats a minute.`,
  pair: (c) => c.held ? `Two real dancers, captured together. The joined hands are held shut with inverse kinematics.` : `Two real dancers, captured together.`,
  bred: (c) => `Nobody ever danced this. Legs from ${nameOf(c.legs)}, arms from ${nameOf(c.arms)}.`,
  machine: (c) => `${nameOf(c.source)}, cut into holds and snaps.`,
  rebuilt: (c) => `Hand-written steps with hip and spine life from ${nameOf(c.donor)}.`,
};
function dance() {
  const c = clips.get(S.dance);
  if (c.kind === "pair") setTroupe(WHO.map((who) => ({ who, clip: open(c.id, who) })), { width: 3.2, depth: 0.6, azimuth: 0.5 });
  else setTroupe(...row(WHO.map((who) => ({ who, clip: open(c.id, who) }))));
  $("about").textContent = ABOUT[c.kind](c);
}

function crowd() {
  const c = clips.get(S.crowd), list = [], delay = +$("delay").value, rows = 4;
  for (let r = 0; r < rows; r++) for (let k = 0; k < 3 + r; k++) list.push({ who: WHO[(r + k) % 2], clip: spot(open(c.id, WHO[(r + k) % 2])).clip, x: (k - (2 + r) / 2) * 1.55, z: 2 - r * 1.5, offset: -r * delay, lod: r < 1 ? "hi" : "lo" });
  setTroupe(list, { width: 7, depth: 5, height: 3, azimuth: 0.18, rise: 0.26 });
  $("about").textContent = ABOUT[c.kind](c);
}

const genes = () => ({ lag: +$("lag").value, armAmp: +$("armAmp").value, hipAmp: +$("hipAmp").value, mix: +$("mix").value, legAmp: 1, shift: S.shift, mirrorArms: $("mirrorArms").checked, mirrorLegs: false });
function bredClip(who) { let c = breed(bodies[who], open($("legs").value, who), open($("arms").value, who), genes()); if (S.robot) c = robotize(bodies[who], c, { grid: S.robot, snap: Math.min(0.2, S.robot * 0.45) }); return c; }
function born(swap) {
  const made = WHO.map(bredClip);
  const [list, view] = row(WHO.map((who, i) => ({ who, clip: made[i] })));
  if (swap && stage.troupe.length === 2) { list.forEach((o, i) => stage.swap(stage.troupe[i], o.clip, clock.beat, o.x)); if (Math.abs(view.width - framed.width) > 0.5) stage.frame(framed = view); } else setTroupe(list, view);
  const score = distance(measure(bodies.Ada, made[0]), realDancers()), away = balance(bodies.Ada, made[0]).away_s;
  meters([["This one", score, "new"], ["Real", REAL, "real"]], S.robot ? "A machine is meant to score far from people." : away > 0.6 ? `Off balance for ${away.toFixed(1)} seconds at a time. A person would fall over here.` : "Stays over its feet the whole way round.");
}

const SHOWS = { compare, dance, breed: () => born(false), crowd };
function refresh() {
  $("pick").hidden = S.mode === "breed"; $("who").hidden = S.mode !== "compare"; $("genes").hidden = S.mode !== "breed"; $("canon").hidden = S.mode !== "crowd"; $("score").hidden = !["compare", "breed"].includes(S.mode);
  SHOWS[S.mode]();
}
function fillPicker() {
  const el = $("clip"); el.textContent = "";
  for (const [kind, title] of S.mode === "compare" ? [["rebuilt", ""]] : GROUPS.filter(([k]) => S.mode !== "crowd" || k !== "pair")) {
    const box = title ? document.createElement("optgroup") : el; if (title) { box.label = title; el.append(box); }
    for (const c of clips.values()) if (c.kind === kind) box.append(new Option(c.name, c.id));
  }
  if (S.mode !== "breed") el.value = S[S.mode];
}

// ---------------------------------------------------------------- controls
function segment(id, pick) { $(id).addEventListener("click", (e) => { const b = e.target.closest("button"); if (!b) return; press(id, b.dataset.v); pick(b.dataset.v); }); }
const press = (id, v) => { for (const b of $(id).children) b.setAttribute("aria-pressed", String(b.dataset.v === String(v))); };
const setMode = (m) => { S.mode = m; press("mode", m); fillPicker(); refresh(); };
segment("mode", setMode);
segment("dancer", (v) => { S.dancer = v; refresh(); });
segment("speed", (v) => { S.speed = +v; restartDrums(); });
segment("robot", (v) => { S.robot = +v; born(true); });
$("clip").addEventListener("change", () => { S[S.mode] = $("clip").value; refresh(); });
const stepClip = (by) => { const el = $("clip"); el.selectedIndex = (el.selectedIndex + by + el.options.length) % el.options.length; S[S.mode] = el.value; refresh(); };
$("prev").addEventListener("click", () => stepClip(-1)); $("next").addEventListener("click", () => stepClip(1));
$("feet").addEventListener("change", () => { stage.show.feet = $("feet").checked; });
$("trails").addEventListener("change", () => { stage.show.trails = $("trails").checked; });
$("play").addEventListener("click", () => { S.playing = !S.playing; $("play").textContent = S.playing ? "Pause" : "Play"; restartDrums(); });
$("delay").addEventListener("input", () => { labels(); stage.troupe.length && crowd(); });

for (const id of ["legs", "arms"]) { for (const c of solo) $(id).append(new Option(c.name, c.id)); $(id).addEventListener("change", () => born(true)); }
$("legs").value = "charleston"; $("arms").value = "temple_3";
let waiting = 0;
for (const id of ["lag", "armAmp", "hipAmp", "mix"]) $(id).addEventListener("input", () => { labels(); clearTimeout(waiting); waiting = setTimeout(() => born(true), 90); });
$("mirrorArms").addEventListener("change", () => born(true));
function labels() {
  const lag = +$("lag").value; $("lagOut").textContent = `${lag > 0 ? "+" : ""}${lag.toFixed(2)} beat`;
  for (const id of ["armAmp", "hipAmp", "mix"]) $(`${id}Out`).textContent = `${Math.round($(id).value * 100)}%`;
  $("delayOut").textContent = +$("delay").value ? `${$("delay").value} beat` : "none"; $("bpmOut").textContent = `${S.bpm} bpm`;
}
$("roll").addEventListener("click", () => {
  const r = rng(++S.seed), any = (ids) => ids[Math.floor(r() * ids.length)], within = ([lo, hi]) => lo + (hi - lo) * r(), ids = solo.map((c) => c.id), legs = ids.filter((i) => !["footwork", "toprock", "chicken"].includes(i));
  $("legs").value = any(legs); do $("arms").value = any(ids.filter((i) => i !== "footwork")); while ($("arms").value === $("legs").value);
  for (const id of ["lag", "armAmp", "hipAmp", "mix"]) $(id).value = within(BREED[id]);
  $("mirrorArms").checked = r() < 0.5; S.shift = Math.floor(r() * 8) / 2; $("seedNote").textContent = `Roll ${S.seed}. The same number always gives the same dance.`; labels(); born(true);
});

// ---------------------------------------------------------------- time and sound
const beatsPerSecond = () => S.bpm / 60 * S.speed;
function restartDrums() {
  const A = clock.audio; if (!A) return; A.node?.stop(); A.node = null; if (!$("beat").checked || !S.playing) return;
  STYLES.lab = { ...STYLES.house, bpm: S.bpm }; const rate = A.ctx.sampleRate, length = 16 * 60 / S.bpm, samples = renderDrums("lab", length, rate), buffer = A.ctx.createBuffer(1, samples.length, rate); buffer.copyToChannel(samples, 0);
  const node = A.ctx.createBufferSource(); node.buffer = buffer; node.loop = true; node.playbackRate.value = S.speed; node.connect(A.gain); node.start(0, (((clock.beat % 16) + 16) % 16) * 60 / S.bpm); A.node = node; A.t0 = A.ctx.currentTime; A.b0 = clock.beat;
}
$("beat").addEventListener("change", async () => { if (!clock.audio) { const ctx = new AudioContext(), gain = ctx.createGain(); gain.gain.value = 0.5; gain.connect(ctx.destination); clock.audio = { ctx, gain }; } await clock.audio.ctx.resume(); restartDrums(); });
let tempoWait = 0; $("bpm").addEventListener("input", () => { S.bpm = +$("bpm").value; labels(); if (clock.audio?.node) { clock.audio.b0 = clock.beat; clock.audio.node.stop(); clock.audio.node = null; } clearTimeout(tempoWait); tempoWait = setTimeout(restartDrums, 150); });

function tick(now) {
  const dt = clock.last === null ? 0 : Math.min(0.1, (now - clock.last) / 1000); clock.last = now;
  const A = clock.audio; if (S.playing) clock.beat = A?.node ? A.b0 + (A.ctx.currentTime - A.t0) * beatsPerSecond() : clock.beat + dt * beatsPerSecond();
  stage.draw(clock.beat); placeTags(); requestAnimationFrame(tick);
}

new ResizeObserver(() => { const w = $("stage").clientWidth, h = $("stage").clientHeight; if (w && h) { stage.resize(w, h); stage.frame(framed); if (STILL) stage.draw(clock.beat); } }).observe($("stage"));
stage.resize($("stage").clientWidth, $("stage").clientHeight);
if (matchMedia("(prefers-reduced-motion: reduce)").matches) { S.playing = false; $("play").textContent = "Play"; }
labels(); setMode("compare"); $("wait").hidden = true;
// ?still stops the clock so that tests and the video renderer can step it by hand
if (STILL) window.lab = { S, stage, clips, setMode, setTroupe, open, refresh, placeTags, draw(beat) { clock.beat = beat; stage.draw(beat); placeTags(); } }; else requestAnimationFrame(tick);
