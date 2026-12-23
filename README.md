# x3d.dance

Two HAnim 2.0 dancers, Ada and Rex, who **listen** to any audio (file, URL, mic), **groove** to it as people do (their own sense of the beat, their own pocket, checking in with each other), and **learn** from your 👍/👎 by evolution. Everything they are and everything they do is written back as standard X3D:
- the bodies are HAnimHumanoid;
- the performances are HAnimMotion (ISO/IEC 19774-2);
- the key poses are HAnimPose (X3D 4.1 draft);
- the soft tissue is HAnimDisplacer, moved by springs;
- the learning lives in MetadataSets, with a SHA-256 hash chain.

The move vocabulary is also an OWL ontology. Blender is a first-class lane: X3D ⇄ Blender node editor, with lossless round trips.

```
music ─▶ Listener (AudioWorklet: spectral flux → tempo, phase, bar, syncopation, energy, sections)
            │
            ▼
   Ada ── BeatMind (latency, pocket, jitter, lock gain; Kuramoto coupling to partner) ── Rex
            │                                                                          │
     Choreographer (vocabulary × genome × music × partner: check-ins, echoes, drops)    │
            │                                                                          │
     Body: move ⊕ groove ⊕ stance ⊕ looseness → HAnimJoint limits → foot planting      │
            │                                                                          │
            ▼                                                                          ▼
   X_ITE (SAI, live)   ·   Recorder → HAnimMotion   ·   Evolver (auto fitness + your ratings) → lineage
```

## Quick start

```bash
npm run setup          # fetches X_ITE 16.8.1 into web/vendor (not committed)
npm run build          # vocabulary → moves.json + ontology.ttl; stages + skeletons
npm run serve          # http://localhost:8642/   (must be http://, not file://)
```

- **Get them dancing:** drop any audio file on the panel, or click a demo groove (house 124, hip-hop 92, funk 108, all synthesised in the page, so there are no rights issues).
- **Soft tissue:** the slider sets how much the springs move, from off to double.
- **Rate:** A/Z rates Ada up/down, K/M rates Rex, B rates both. Each genome dances a stint of 8 bars (adjustable); when every genome in the population has danced, the next generation is bred.
- **Export:**
  - **Performance .x3d:** the session as HAnimMotion on both dancers, with genomes, ratings and the lineage hash chain in WorldInfo.
  - **Lineage .json**
  - **Ontology .ttl**

```bash
npm test                                   # node (30 tests) + python unittest (34, incl. Blender round trip)
python3 -m hanim.humanoid --loa 4 --dancer rex --body mh --out out/Rex.x3d   # or --body skin | mannequin
python3 -m hanim.lint web/stage-4.1.x3d    # X3D fields (x3d.py/X3DUOM) + HAnim 2.0 rules
python3 -m blender.x3d_dance_blender roundtrip web/stage-4.1.x3d out/rt.x3d
python3 -m blender.x3d_dance_blender perform out/performance.x3d out/perf.blend --render out/sheet.png
node test/render_video.mjs <pcm.f32> <start> <secs> <fps> <out.mp4> [audio]   # offline film
```

For the film, decode audio first: `ffmpeg -i song.mp3 -ac 1 -ar 44100 -f f32le song.f32`. Commercial tracks stay in `music/`, which is gitignored.

## Layout

| Path | What |
|---|---|
| `hanim/spec.json` | **The full HAnim 2.0 skeleton:** 146 joints, 146 segments, 118 sites; LOA sets 18/71/94/146. Every value carries its source (spec / R0–R7 reconciliation). |
| `hanim/humanoid.py` | **Builder:** any dancer at any LOA (0–4), X3D 4.0 or 4.1. Mannequin capsules, joint ROM as `llimit`/`ulimit`, every site. |
| `hanim/skin.py` | **Smooth skinned bodies:** an implicit body (tapered capsules along the bones, plus pelvis, waist, chest, yoke, deltoid, head, jaw, hair and shoe volumes), meshed with marching cubes and decimated, in about 16k vertices and 32k triangles. It is weighted to the LOA-4 joints with at most 4 influences, built in an A-pose and un-posed to the HAnim rest pose by inverse LBS. Hands are meshed separately at 3.2 mm. Written as HAnimHumanoid `skinCoord`/`skinNormal`/`skin` plus per-joint `skinCoordIndex`/`skinCoordWeight`; X_ITE skins it on the GPU. |
| `web/src/ik.js` | **Arm reach:** analytic two-bone IK with an elbow pole and hinge-correct shoulder twist. Hand targets come from move keys (`reach`), as offsets in the chest frame (vt1), so claps actually meet and points actually point. |
| `hanim/mh.py` | **The dancers' bodies:** MakeHuman (CC0) body, hair, clothes, shoes, brows, lashes and eyes, fitted to HAnim 2.0 joints with MakeHuman's own rig weights. Output is a multi-shape textured HAnim skin. See `docs/BODIES.md`; reproduce with `tools/fetch_mh_assets.sh`. |
| `hanim/lint.py` | **hanim-lint:** X3D field and type checks (from x3d.py's X3DUOM), plus the HAnim rules: names, hierarchy against the spec, LOA coverage, the joints/segments/sites lists, DEF prefixes, HAnimPose (4.1 only, fresh joints), HAnimMotion channel bookkeeping. |
| `dance/vocab.py` | **The vocabulary**, as code. 20 moves across hip-hop, house and funk, in beats, each with Laban Effort (weight/time/space/flow), energy, syncopation, accents, body parts and mirroring. Generates `moves.json` and `ontology.ttl`. |
| `web/src/dsp.js` | **The Listener:** 1024-point FFT, spectral flux in three bands, autocorrelation tempo, a fine joint period/phase search, a backbeat search for the offset and the bar, phase hysteresis, accent syncopation, and an adaptive section detector. |
| `web/src/beatmind.js` | **A dancer's sense of the beat.** |
| `web/src/dancer.js` | **Choreographer and body.** |
| `web/src/genome.js`, `evolve.js` | **Heritable style:** 20 genes plus a 9×9 family-transition matrix. Tournament + elitism + mutation, with human ratings weighted ×1.5. |
| `web/src/export.js` | **Recorder:** HAnimMotion, MetadataSet, hash chain. |
| `web/index.html`, `src/app.js`, `src/listen-worklet.js` | **The lab.** |
| `blender/x3d_dance_blender.py` | **The Blender lane:** the X3D node editor (custom NodeTree), the armature, HAnimMotion → Action, Cycles renders. |
| `web/src/style.js`, `witness.js` | **Body style** (follow-through, weight on the beat, the pocket, head, hands) and **the movement witnesses**, with controls in `test/witness.test.mjs`. |
| `web/moves.html`, `web/src/motion/` | **The dance lab for finished moves:** today's moves beside rebuilt ones, captured dances (couples too), bred and machine moves, a live breeder, a crowd. `npm run serve`, then `/moves.html`. |
| `tools/motion/` | **The motion lane:** BVH → 23 HAnim joints, loops on the beat, planted feet (`make_library.mjs`); seeded evolution (`evolve.mjs`); output for the reels (`bake_reel.mjs`) and as arrays (`export_npz.py`). |
| `blender/dance_moves.py` | **The same moves in Blender:** the textured bodies, keyed on the 146-joint armature at any tempo, with crossfades and couples. |
| `soft/`, `web/src/soft.js` | **Soft tissue:** a spring solver on the HAnim skeleton, as displacers for the stage, live springs for improvised dancing, and bones for Blender. See `docs/SOFT-TISSUE.md`. |
| `web/jiggle/` | **The jiggle lab:** tune the springs on 59 dances and 4 bodies, and see that the page and Python agree to the last bit. `npm run serve`, then `/jiggle/index.html`. |
| `hanim/refine.py` | **Muscle-aware topology:** loops around the pecs, breasts and glutes, sculpt targets for each dancer, and a softness mask for each region. |
| `tools/train.mjs`, `runs/` | **Training under the Loom:** limits committed first, reference partner, held-out check, fold-back rules, a receipt per run. |
| `dance/rules.json`, `dance/trained.json` | **What was adopted** from the runs, and why. |
| `docs/` | **Spec notes, learning design, findings and `MOVEMENT-PLAYBOOK.md`** (patterns, witnesses, failure modes DM1–DM25). |

## Units and conventions

- **Axes:** metres, +Y up, the figure faces +Z, +X is the figure's left (HAnim default).
- **Move angles:** degrees, Euler X/Y/Z about the HAnim joint axes, composed in order **ZXY**. This is exactly X_ITE 16.8's `setEuler(x, y, z, "ZXY")`, which X_ITE uses when HAnimMotion channels are written `Zrotation Xrotation Yrotation`. HAnimMotion values are degrees (X_ITE converts with `radians()`).
- **Sign conventions:** spine/neck +X bends forward; knee +X flexes; hip −X lifts the thigh; elbow −X flexes; shoulder +Z raises the left arm. Mirroring keeps X and negates Y and Z.
