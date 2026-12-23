# Findings, v0.4 (23 Dec 2026): moves that move like people

**The complaint:** the dancing in the Blender reels was stiff. **The cause, measured:** the pelvis never rotates in 23 of the 26 hand-written moves, easing stops every joint at every key, and the reels baked raw poses, so the body layers in `web/src/style.js` never reached the screen.

**What was added:** 20 looping captures from the CMU database (17 solo, 3 couples), the 26 moves rebuilt, 8 bred moves (one dancer's legs, another's arms), and 5 machine cuts. All play on both bodies in `web/moves.html`.

| Distance from real dancers (15 measurements; lower is closer to their middle) | Ada | Rex |
|---|---|---|
| Hand-written moves, before | 1.671 | 1.680 |
| The same moves, rebuilt | 0.629 | 0.629 |
| Bred moves | 0.404 | 0.407 |
| Real dancers, each half judged against the other | 1.035 | |

- **Held out:** the captures were split in two. The tuning saw one half; the table is scored on the other. Rex's body was never used in the tuning.
- **Repeatable:** seed 7 gives the same file twice, sha256 a50db83729cff0d6…, in about 90 s on 4 cores.
- **Controls that must fail, and do:** a dance leaned 34° fails balance; the original moves fail the human score.
- **Rejected:** run 1 scored better than real dancers by making every move alike (playbook L9). AIST++ was not used: its annotations are CC BY 4.0, but the dance videos under them need a licence for commercial use and may not be redistributed.

**Limits**
- The score is our own yardstick, and 17 clips is a small reference. Nobody has rated the moves by eye yet.
- The rebuilt and bred moves still score nearer the middle than a real dancer does (0.63 and 0.40 against 1.04), so they are a little more average than people are.
- The spin is the weakest: 1.48 after, from 1.64. No capture here has a clean spin to learn from.
- Captures are retimed to the beat. Tempi far from the captured one will look rushed or lazy.
- The live lab (`index.html`) still dances the original vocabulary. The new clips are not wired into its choreographer.

# Findings, v0.3 (27 Nov 2026, night): the Loom applied to movement

The method is x3d.loom's:
- witnesses and limits committed before training;
- controls that must fail;
- receipts, with run 1 kept even though it failed;
- fold-back into rules and failure modes.

The patterns are collected in `docs/MOVEMENT-PLAYBOOK.md`.

**Environment:** one sandbox machine, Node 22.23.5, offline 30 fps simulation of the same code the X_ITE lab runs. **Clips:** synthetic house, hip-hop and funk (synth seed 7) and Dancing Queen 1:00–1:20 (local only, never committed).

## Before and after (same 4 clips, same seeds, default genomes)
| Gated witness | Before (1b6a0ef) | After (this commit) |
|---|---|---|
| groove.bounce_cm (≥ 1.6) | 1.37–5.15, 1 fail | 2.22–5.60, 0 fails |
| groove.knee_deg (≥ 20) | 22.8–33.8 | 26.2–37.3 |
| musicality.bounce_on_beat (≥ 0.30) | 0.13–0.50, 2 fails | 0.34–0.62, 0 fails |
| balance.com_supported (≥ 0.85) | 0.84–1.00, 1 fail | 0.94–1.00, 0 fails |
| contact.foot_slide_mm (≤ 3) | 0.00–2.05 | 0.00–1.63 |
| limits.clamps_per_frame (≤ 0.5) | 0.18–0.79, 2 fails | 0.00–0.11, 0 fails |
| lockstep, hands, partner, variety | all pass | all pass |
| **Checks passed** | **74 / 80** | **80 / 80** |

Source: `test/before_after.mjs`, run against a worktree at 1b6a0ef and at this commit. Limits sha256 e320aa8ac1f364c7… is unchanged.

## Training
- **Run 1** (`runs/dance-train-20261127`) did not improve: mean fitness fell, Ada 10.83 → 10.29 and Rex 11.67 → 11.41; pass rate 88/90% → 83/88%.
  - **Cause:** fitness depended on the partner. The same Ada genome scored 11.52 with one Rex and 9.44 with another.
  - **Caveat:** its code stamp is `+dirty`; the uncommitted lab files were off the training path.
- **Run 2** (`runs/dance-train-20261127-2`, clean commit 961ac46) used the motion fixes and a reference partner.
  - **Generation 0:** pass 99.6% for both dancers, against 88/90% in run 1. The body and choreography fixes did the improving.
  - **Evolution:** best fitness stayed flat over 6 generations (Ada 13.30–13.36, Rex 13.54–13.57).
  - **Held-out** (other synth seed, DQ 1:40–2:00, another performance seed):
    - Rex trained 13.55 vs reference 13.06 (won);
    - Ada trained 12.96 vs reference 13.22 (lost);
    - Ada's musicality rose 0.46 → 0.54, but partner coherence and clamps cost more.
  - **Adopted:** Rex's trained population; Ada starts from the reference genome. Both are in `dance/trained.json`.
- **Fold-back from run 2** (`dance/rules.json`):
  - Adopted as grade L: slide rules for two_step (0.061), kick_ball_change (0.077) and body_roll (0.089).
  - Held, not adopted: balance and slide rules for spin, running man and skate. Those instruments are blind to dynamic moves (playbook W6).

## Witnesses that were wrong this round
- **W7:** clamps counted after the springs read 0 for everything once the springs stopped at the limits. Moved before the dynamics; a new control proves the witness can still fail.
- **W6 (open):** static balance and planted-ankle slide judge pivots and glides as failures. A capture-point witness is next.

## Not done yet
- A capture-point (XCoM) balance witness for spins, running man and skate.
- A witness for reacting to accents and syncopation (hits on the snare, answers to fills), the next thing on the card.
- A rules confirm run, to promote L → C (law 20). People's ratings in the lab are the other lever.

# Findings, v0.2 (27 Nov 2026, evening)

## Human bodies (MakeHuman CC0)
- **The owner's verdict on the procedural bodies:** "atrocious… practically bald". The stages now use MakeHuman bodies on HAnim 2.0 skeletons (`docs/BODIES.md`). The procedural skin stays as `--body skin`.
- **X_ITE 16.8.1** renders the multi-shape textured skin (PhysicalMaterial + ImageTexture; alphaMode MASK for hair) and deforms it with the rig-mapped weights. Blender/Cycles imports the same X3D (UVs, textures, vertex groups, Armature modifier) and plays the HAnimMotion.
- **IK fix found by the fitted skeleton:** rest arms are bent there. The elbow now rotates by a *signed* angle about the rest bend-plane normal; before, an unsigned angle about local X missed by 13–36 mm, now < 0.1 mm.

## v0.2: smooth skin and arm reach
### Skin (`hanim/skin.py`)
- **Size and build time:** about 16k vertices and 32k triangles per dancer, built in about 1 s (scikit-image 0.26 marching cubes, fast-simplification 0.2).
- **Influences:** at most 4 per vertex; weights sum to 1 (lint-checked); 109 joints carry weights.
- **Why the A-pose detour:** a surface built in HAnim's arms-down rest pose would web the arms to the ribs. So the body is built with the shoulders out 35°, weighted there, then un-posed by inverse LBS. Hands are meshed separately at 3.2 mm so the fingers don't merge.
- **Weights:** the primary joint is the one whose primitive generates the surface (volumes vote for their owner joint). Influences are limited to that joint, its parent and its children, with exp(−Δd/12 mm) falloff. This avoids chest skin following the upper arm in the rest pose, where they touch.
- **X_ITE 16.8.1 skins on the GPU:** a joint-matrix texture, any number of influences (rounded to multiples of 4).
- **Verified:** a 14-joint SAI stress pose (arm up, knee high, fingers curled, head turned) deforms cleanly. Both stages lint clean (skin rules included), and the Blender import drives the same skin (vertex groups + Armature modifier) in Cycles.
- **Known:** the hands are bony at close range; the deltoid region keeps a slight "epaulette" from the un-posing; the waist hem is per-vertex, so it's slightly ragged.

### Arm reach (`web/src/ik.js`)
- **Method:** analytic two-bone IK. The elbow sits on a pole pointing down, back and out in the chest frame. The shoulder is rotated by a frame-to-frame map so the elbow hinge (local X) lies normal to the bend plane, and the elbow is a pure X rotation.
- **Accuracy:** wrists land within 1.3–3.7 mm of their targets, including with a leaning torso and a 30° yawed root. Euler extraction picks the equivalent solution with the least twist, so joint limits and HAnimMotion stay sane.
- **Moves with reach targets:** step_touch, hand_clap_answer, cabbage_patch, point, freeze. Targets mirror with the move.

# Findings, v0.1 (27 Nov 2026)

## The environment behind every number
- **Machine:** cloud sandbox, Linux.
- **Software:** Node 22.23.5; Python 3.13.18; Google Chrome for Testing 153.0.8010.12, headless with SwiftShader (no GPU); X_ITE 16.8.1 (npm); x3d.py 4.0.65.8; bpy 5.3.0 with Cycles on the CPU; ffmpeg.
- **Not measured** (left `null`): real GPU, phones, Firefox/Safari, live speakers and microphone, a human playtest of the ratings.

## Listener (`web/src/dsp.js`)

**Synthetic grooves:** `web/src/synth.js`, 30 s each, phase sampled every ~0.9 s after 6 s.

| Groove | True bpm | Measured bpm | Phase within 40 ms | Median phase error | Syncopation |
|---|---|---|---|---|---|
| straight | 120 | 120.02 | 100% | 1.6 ms | 0.05 |
| house | 124 | 124.01 | 100% | 0.7 ms | 0.31 |
| hip-hop (swing 0.18) | 92 | 92.00 | 100% | 0.9 ms | 0.44 |
| funk (swing 0.08) | 108 | 107.99 | 100% | 0.7 ms | 0.66 |
| funk_masked (known hard case) | 108 | 108.02 | 0% | 128 ms (a 16th) | 0.60 |

**What fixed the tracker, in order:**
1. A bar template, which failed on hip-hop.
2. A comb plus a backbeat 16th search, which was unstable over time.
3. Hysteresis, which locked in early wrong guesses.
4. A joint (offset × bar-phase) backbeat contrast search, which fixed hip-hop.
5. Spectral flux instead of band-energy onsets, which fixed bass-masked kicks.
6. A fine period/phase search (±3% in 0.1% steps over 16 beats), which brought phase error under 1 ms.

`funk_masked` still fails: long bass notes land on the kick of the one. It is kept as a regression marker.

**Real track:** ABBA, *Dancing Queen* (user's local mp3; not committed or redistributed).
- **Tempo:** 100.5–101.4 bpm across the song.
- **Confidence:** 0.90–0.95, after confidence was changed to measure phase-estimate stability (it was 0.15–0.30 with autocorrelation-only confidence, when the dancers never locked).
- **Section changes:** 132.2 s and 217.5 s, after the detector got a warm-up and an adaptive 3σ threshold. Before that it fired every 8 s during warm-up.
- **Syncopation:** 0.90–0.93. This disco mix puts a lot of keys and bass energy off the beat.

## Dancers (offline, 60 Hz)
**Dancing Queen, whole song (231 s), generation 0:**

| | Ada | Rex |
|---|---|---|
| Lock | 0.965 | 0.947 |
| Moves | 212 | 211 |
| Variety | 0.92 | 0.93 |
| Musicality | 0.45 | 0.51 |
| Foot slide per frame | 3 mm | 3 mm |
| Slips | 1.9% | 0.9% |

Both relax into sway when the music thins at about 90 s and in the outro (energy 0.10).

**House demo, 40 s:** lock 0.95; 14–16 distinct moves; 5–9 check-ins; 7–8 echoes per dancer.

## X3D
- **Lint-clean:** 5 LOAs × 2 X3D versions; both stages (40 HAnimPose); exported performances (2 HAnimMotion, 20 joints, 30 fps).
- **The linter catches all 8 seeded defects:** bad joint name, missing joints-list entry, wrong hierarchy, HAnim version 1.0, HAnimPose in 4.0, HAnimMotion value count, unknown field, wrong arity.
- **X_ITE 16.8.1:** loads both stages and binds all 146 + 146 joints by DEF. The lab runs with 0 console errors (excluding favicon 404 and GL performance warnings). Exported HAnimMotion plays: the joints change.
- **Headless pitfall:** serve `.wasm` as `application/wasm`, or X_ITE renders black.

## Blender (bpy 5.3.0)
- **Round trip:** X3D → node tree (2,664 nodes, 2,663 links) → X3D gives identical element/attribute multisets (4,476 elements) and stays lint-clean.
- **Performance import:** 2 armatures × 146 bones and 360 keyed frames each. Saving the .blend plus four Cycles frames (480×360, 16 spp) took 30 s on the CPU.

## Not done yet
- Skinned meshes (`skinCoord` and the per-joint weights).
- HAnimDisplacer use.
- A proper spatial partner model (they stay on their marks).
- Arm IK for claps.
- A live user study of the ratings.
- A learned move proposer.
