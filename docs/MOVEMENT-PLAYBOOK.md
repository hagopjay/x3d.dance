# Movement playbook (Loom v1.0), v0.4

How to make an HAnim figure dance like a person and not like a keyframed robot, and how to know it does. Each pattern was found by a witness failing, or by a witness being wrong. It follows the shape of x3d.loom's SCIENCE-PLAYBOOK: patterns name where they run, so the next dancer copies working code.

- **Rules behind it:** x3d.loom `LOOM-v1.md` (jasonthurman-sys/x3d.loom @ 6b3cb76). The laws used most: 13, 19, 26, 28, 29 and 34.
- **Code:**
  - `web/src/style.js`: body style;
  - `web/src/ik.js`: arm reach, leg foot-lock;
  - `web/src/witness.js`: the witnesses;
  - `tools/train.mjs`: evolution, fold-back, receipt;
  - `web/src/motion/`, `tools/motion/`: the motion lane (captures, rebuilt moves, breeding, balance), shown in `web/moves.html`.
- **Limits:** `dance/limits.json`, committed before each training run (sha in the receipt).

## 1. The order of work
1. **Card first.** Write what the dance must show: groove on the beat, weight over the feet, feet that don't skate, follow-through, variety, and two people listening to each other.
2. **Explore the worst case before declaring a limit (law 28).** Run full style against two controls on synthetic house, hip-hop and funk, and on one real track:
   - **robot:** no stance, sway, springs, noise or foot-lock;
   - **sloppy:** jitter 70 ms, lock gain 0.25, latency 0.3 s, 30% slips.

   Then pick limits between them (`node test/witness_run.mjs <groove|pcm> <secs> [from]`).
3. **Commit limits, then train.** The trainer copies `limits.json` into the run before generation 0 and records its sha.
4. **When a witness is red or surprising, suspect the witness first (law 26).** Then change one cause at a time (law 29), with the feature switches in `Dancer({features})`.
5. **Fold back small, with the counterexample (law 20).** Frame-level failures are attributed to the move being danced. A move that fails a witness too often becomes a rule in `dance/rules.json`, with its rate, frames and where it happened. A rule is grade L until a later run shows the rate fell.

## 2. Body patterns (what makes it read human)

| # | Pattern | Where | Measured effect (C unless marked) |
|---|---|---|---|
| B1 | **Athletic stance:** never lock the knees. Stance depth 12–24° × gene `stance`, deeper with energy. | `dancer.js` stance layer | Knee flexion: robot 17–19° vs full 23–28° (`groove.knee_deg`) |
| B2 | **Follow-through:** second-order dynamics per joint. Crisp at hips, knees and ankles (feet stay planted); looser and laggier up the spine, then neck, head, shoulders, elbows, wrists (f 4.5 → 2.0 Hz, ζ 0.85 → 0.45). Gene `spring` scales stiffness. | `style.js` FollowThrough | Lockstep stops (≥70% of joints still at once): robot 0.9–4.7% of frames vs full 0–0.6% |
| B3 | **Weight lands on the beat:** a two-beat side-to-side transfer, `w = cos(π·phase)`, so the hips arrive over a foot on each beat. With `sin` they arrived on the "and" and cancelled the groove's down. | `style.js` weightShift | On-beat bounce (house): sin 0.26 → cos 0.34 → plus hip travel 3 cm 0.42 |
| B4 | **Hips travel 3 cm, not 6.** With planted feet, wider travel forces the pelvis to sink to keep the far foot reachable, and that sink is off the beat. | `dancer.js` `swayDx` | Sweep 6/4/3/2 cm: on-beat bounce 0.34/0.40/0.42/0.44 (house), with no change in balance or slide |
| B5 | **Foot lock:** a foot the move doesn't lift stays on the floor at its locked spot. Two-bone leg IK, knee pole forward. "Lifted" is judged from that leg's own move pose (hip flexed past 12°, or knee drawn 25° past the other). | `ik.js` FootLock | Planted slide 8–13 → 0.1–1.5 mm per frame; frames with no foot down 126 → 0 |
| B6 | **Grounded feet lie flat,** turned only by the body's yaw. Keeping the pre-solve orientation left the toes pitched into the floor, and the plant step lifted the whole body 3 cm. | `ik.js` `solveLeg(…, flat)` | Frames with both feet off the floor: 126 → 0 |
| B7 | **The pelvis sinks rather than float:** if a grounded foot is out of reach, the root drops by the shortfall (0.985 × leg length). | `ik.js` FootLock | Balance (CoM supported): 0.31 → 0.79–0.97 |
| B8 | **Head stabilisation:** the head cancels about 60% of the spine's lateral tilt (eyes level). | `style.js` stabiliseHead | (L) a look pass; no witness yet |
| B9 | **Relaxed hands:** the resting finger curl is about the knuckle axis, toward the palm, with the palm side found from the thumb. Fitted MakeHuman hands splay otherwise. | `style.js` fingerCurl | (L) look pass |
| B10 | **Arm reach (IK) for contact moves** (claps meet, points point). On fitted skeletons the elbow angle is signed about the rest bend-plane normal. | `ik.js` solveArms | Wrist on target < 0.1 mm (was 13–36 mm unsigned) |
| B11 | **The pocket:** the knees keep dropping on the beat under every non-groove move. Depth 9° × gene `bounce` × genre (hip-hop 1.25, house 0.85, funk 1.0) × (1 − 0.4·move energy). Hips and ankles fold with the knees, so the trunk stays upright. | `style.js` pocket; `dancer.js` | Hip-hop on-beat bounce 0.13/0.37 → 0.34/0.60 (Ada/Rex, 20 s) |
| B12 | **Phase the pocket to the body you already have.** House and funk bodies are already up on the beat (the weight transfer straightens the standing leg), so their drop goes on the "and". Hip-hop drops on the beat. | `style.js` POCKET | A drop on the beat everywhere cut house 0.37 → 0.12; phased by genre, it raised it to 0.60 |
| B13 | **A hinge bends one way.** The arm wave's ripple comes from turning the upper arm in 60° so that elbow flexion drops the forearm (the elbow pops up), then the wrist extends. Elbows never lock (≥ 8° bend). | `dance/vocab.py` arm_wave | Elbow clamps on hip-hop 270 per 20 s → 0 |
| B14 | **Joint limits are inelastic stops for the springs.** An overshoot into a limit stays there and loses its outward velocity. Clamps are counted on the target pose, before dynamics, so the witness still sees impossible choreography. | `style.js` FollowThrough(…, skeleton); `dancer.js` | Clamps per frame 0.18–0.79 → 0.00–0.11; control `impossible choreography` still fails |
| B15 | **Stand with the ankles under the hips.** The MakeHuman base stands 35–40 cm wide; the fit rotates each leg about its hip so the ankle sits 3.5% outward (stance 26–28 cm). | `hanim/mh.py` | Prerequisite for B16: at 40 cm the hips cannot get over a foot |
| B16 | **Weight first, then the foot.** A foot leaves the floor only once the hips are over the other foot, and the hips cross only after it lands. Author a key with the hips over the standing foot before the lift key, and one with the foot down before the crossing. | `dance/vocab.py` two_step, kick_ball_change | Balance failures: two_step 0.70 → 0.01, kick_ball_change 0.27 → 0.12 |
| B17 | **The hips turn first.** In 23 of the 26 hand-written moves the pelvis never rotates, and that reads as stiff before anything else does. The rebuilt moves add hip, spine and shoulder life from a captured dancer, as departures from that dancer's own average pose, so the authored steps stay. | `motion/authored.js` rebuilt | Distance from held-out real dancers 1.67 → 0.63 (Ada), 1.68 → 0.63 (Rex, never seen by the tuning); 26 of 26 closer |
| B18 | **Hips move, feet stay.** The pelvis is moved first and the legs are solved under it. | `motion/authored.js` hold | Planted slide ≤ 1 mm per frame on every rebuilt move |
| B19 | **Lock the ball, free the heel.** A plant pins the ball of the foot; the heel may peel and swivel, which is how people turn. | `motion/feet.js` plantFeet | ≤ 3 mm per frame on every clip except the Twist (≤ 5.5), which grinds by design |
| B20 | **A loop is as long as everything in it.** Borrowed motion with an 8-beat cycle inside a 4-beat loop jumped by up to 8 cm at the seam. Use the least common multiple. | `motion/authored.js` | Worst extra step at any seam 8.7 → 3.0 cm |
| B21 | **Pulling footfalls onto the beat must not squeeze time.** Two corrections close together ran the capture nine source frames in one pose. Neighbouring corrections may differ by at most 0.35 of the gap between them, across the seam too. | `tools/motion/loops.mjs` | One captured clip's ankle step 26.7 → 8.4 cm |
| B22 | **Soft tissue moves where it stands out.** Centre the soft area on the fullest point of the shape, not on the middle of a painted patch, and let the skin's own joints share the load. | `soft/jiggle.py` `_bust`, `CARRIERS` | Travel at the round of Ada's bust 18 → 75 mm in the running man |
| B23 | **A quick mass on a slow one.** One spring for the whole region and a second, quicker one for the round of it, so a hit leaves a quiver. | `soft/jiggle.py`, `web/src/soft.js` | The round travels more than 1.1 times as far as without it |

## 3. Witness patterns (how we know)

| Witness | Instrument | Limit | Controls |
|---|---|---|---|
| `groove.bounce_cm` | FK pelvis height, (p95 − p5)/2 | ≥ 1.6 cm | robot 1.4–1.9 (mixed: not the robot's tell) |
| `groove.knee_deg` | Mean knee flexion | ≥ 20° | robot 17–19 ✗; rest 0 ✗ |
| `musicality.bounce_on_beat` | Beat-rate spectral concentration of pelvis height, projected on the heard beat phase | ≥ 0.30 | sloppy 0.03–0.25 ✗ |
| `overlap.lockstep_stops` | Share of frames with ≥ 70% of 12 major joints still (< 5°/s) | ≤ 2% | robot fails on the real track (4.6–4.7%) |
| `balance.com_supported` | 9-point CoM (trunk masses 8–9 cm in front of the spine) vs the support hull: toe, ankle and heel of planted feet; toe only when the heel is up; 4 cm margin | ≥ 85% of frames | rest 100% ✓ |
| `contact.foot_slide_mm` | Planted-ankle xz travel per frame | ≤ 3 mm | robot 3.7–6.1 ✗ |
| `contact.hands_in_torso` | Wrist within 9 cm of the pelvis–chest axis | ≤ 3% | — |
| `limits.clamps_per_frame` | HAnimJoint llimit/ulimit clamps | ≤ 0.5 | — |
| `partner.phase_coherence` | Circular resultant of the two beat senses' phase difference | ≥ 0.7 | sloppy 0.49–0.56 ✗ |
| `variety.entropy` | Normalised entropy of move changes | ≥ 0.6 | sloppy 0.42–0.52 ✗ |
| `smoothness.wrist_jerk_median` | Median of the wrists' 3rd difference | ≤ 250 (**reported, not gated**) | Did not separate robot from full: law 29 says report it, don't gate on it |
| `involvement.joints_moving` | RMS angular speed > 10°/s | ≥ 0.6 (**reported, not gated**) | Read 1.0 for everyone, including the robot (law 26) |

**Witnesses that were wrong first:**
- **W1 (law 26):** "involvement" read 1.0 for the robot. Replaced as a gate by lockstep stops.
- **W2:** an overlap lag via vertical velocity read 0 for everyone, because the bounce is a root translation that moves every segment together. Via world tilt rates it read 150 ms for everyone: one boundary lag (300 ms) averaged with 0. Lag is the wrong signature; the robotic tell is move-hold-move.
- **W3:** balance failed a body standing perfectly still. Two causes:
  - HAnim spine joints sit at the back, which put the CoM behind the heels;
  - the toe joint sits 4.7 cm below the ankle, so the "planted" filter kept only the toes, a degenerate hull.

  Fixed with the trunk mass forward, per-foot rest heights and a heel point.
- **W4:** "pelvis downs on a consistent beat phase" counted the weight transfer's extra minima. Replaced by the beat-rate spectral concentration.
- **W5:** balance did not change when the hip travel changed (6/4/3/2 cm). It is governed by single-support moves, which is what the fold-back rules then target.
- **W6 (instrument built 23 Dec, `motion/balance.js`; the rules it was meant to judge are still held):** static CoM-over-feet and planted-ankle slide are the wrong instruments for dynamic and pivoting moves. A spin pivots on the ball, so the ankle travels by design; running man and skate are balanced by momentum, not by the foot under them. Run 2 proposed balance rules for spin (0.59), running man (0.71) and skate (0.91). They are **held, not adopted**: adopting them would suppress the crowd-pleasers on a blind instrument. The next witness is a capture-point test (XCoM = CoM + v/ω₀ must re-enter support within a step).
  - **The capture-point witness** asks if the body can still be caught: the centre of mass plus its velocity over √(g/h) must keep coming back to within 12 cm of the line of the feet. Real cabbage patch, lambada and swing step pass (> 0.95 of frames). The same clips leaned 34° must fail (< 0.2).
  - **Support is judged by height, not speed.** A pivoting or sliding foot still holds you up, so "planted = slow" called good dancers unsupported.
  - **What it found:** two captured Cossack dances never have the body over the feet. The performer seems to sit on something the capture left out. Slide and the human score both passed them. They are held in `tools/motion/captures.json`.
  - **What it cannot see:** hands on the floor (six-step) and long deep lunges read as unsupported. It is reported there, not gated.
- **W7:** clamps were counted after the springs. Once the springs stopped at the limits, the witness read 0 for everything, including choreography that asked for impossible poses. Count on the target pose instead; a control proves it (B14).
- **W8:** "distance from real dancers" rewards being average. See L9.

**Controls** (`test/witness.test.mjs`, law 19):
- choreography that bends every elbow sideways must fail the clamps witness;
- the robot must fail knee, slide or lockstep;
- sloppy must fail musicality or partner coherence;
- standing still must pass balance and slide and fail knee ("balanced is not dancing");
- a witness that saw nothing never passes.

## 4. Learning patterns
- **L1, fitness = witnesses:** pass count plus a quarter of the clamped margin, weighted (musicality 2, balance 1.5, slide 1.5, …). Reported-only witnesses weigh 0.
- **L2, evolution:** populations of 6 per dancer; tournament of 3, 2 elites, crossover, mutation σ that decays with each generation. Each genome dances the whole playlist with its partner genome. The playlist is synthetic house, hip-hop and funk plus one local track.
- **L3, human in the loop (lab):** a stint's witnesses grade it automatically (the dancer card's tooltip lists them). 👍/👎 add ±1 at ×1.5 weight. The lab starts from the trained population (`data/trained.json`).
- **L4, fold-back:** moves whose frames fail balance more than 25%, or slide/hands more than 5%, over ≥ 90 frames become rules:
  - balance → choose half as often, scale ≤ 0.85;
  - slide/hands → weight 0.6.

  Each rule carries a counterexample (dancer@track). The choreographer reads `rules.json`.
- **L6, score against a reference partner:** a dancer's witnesses depend on whom she dances with, because the choreographer echoes and answers the partner. In run 1 the same Ada genome scored 11.52 with one Rex and 9.44 with another, so selection was mostly partner noise. Fitness is now the mean of (paired partner, fixed reference partner).
- **L7, held-out or it didn't happen:** after the last generation, the trainer scores the reference pair against each dancer's best on other synth seeds, another window of the local track and another performance seed. A trained genome is adopted only if it wins there.
- **L8, a flat landscape is a finding:** when the gated witnesses already pass at about 99%, evolution has nothing to climb (run 2: best fitness flat at 13.30–13.36 / 13.54–13.57 over 6 generations). The next gain comes from a new witness on the card, or from people's ratings, not from more generations.
- **L9, a score better than the real thing is a warning.** Captured dancers sit about 1.0 from the middle of the other captured dancers. The first motion run scored 0.58, and got there by giving 16 of the 26 moves the same borrowed hips. Nothing below 0.8 now earns anything, a repeated donor costs, and each hand and foot is checked where the original reached furthest. The rejected run is kept in `runs/motion-evolve-20261223/rejected-too-average.json`.
- **L5, receipt:** `runs/dance-train-*/receipt.json` holds:
  - limits sha, code commit, the candidate inventory sha (law 17), track PCM shas and seeds;
  - fitness and pass rate at generation 0 against the last generation;
  - limitations and not_run.

## 5. Failure modes (dance)

| # | Failure | Fix (rule) | Grade |
|---|---|---|---|
| DM1 | Upright, locked knees read as robotic | B1 stance + witness `groove.knee_deg` | C |
| DM2 | Move-hold-move: every joint stops on every key | B2 follow-through + witness `overlap.lockstep_stops` | C |
| DM3 | Root shifts drag planted feet (skating) | B5 foot lock | C |
| DM4 | Grounded foot pitched toes-down lifts the body | B6 flat feet | C |
| DM5 | Weight transfer lands on the "and" and cancels the bounce | B3 cos timing | C |
| DM6 | A wide hip shift makes the pelvis sink off the beat | B4 3 cm | C |
| DM7 | Unsigned elbow angle on bent rest arms misses the target | B10 signed hinge | C |
| DM8 | Balance witness fails at rest (spine-centred CoM, toe-only hull) | W3 | C |
| DM9 | A witness reads the same value for every condition | Law 26: replace or report-only (W1, W2) | C |
| DM10 | Single-support moves put the CoM outside the foot | B15 + B16 for steps; fold-back for the rest | C for two_step and kick_ball_change; L elsewhere |
| DM11 | No bounce under upper-body moves (hip-hop musicality 0.13) | B11 pocket | C |
| DM12 | Two vertical sources in opposite phase cancel | B12 phase by genre | C |
| DM13 | A move bends a hinge about the wrong axis; the clamp eats it | B13 + control | C |
| DM14 | Springs ring against joint limits | B14 inelastic stops | C |
| DM15 | A wide rest stance; the free foot ratchets outward | B15 | C |
| DM16 | A foot lifts before the hips are over the other one | B16 | C |
| DM17 | Fitness that depends on the partner selects the partner, not the genome | L6 reference partner | C |
| DM18 | Rules proposed by a blind instrument | W6: hold the rule and write the reason; build the instrument | L |
| DM19 | The reels baked raw `sample()` poses and skipped the body layers (B1–B12), so tuning those layers never reached the screen | Judge the artefact that ships; `tools/motion/bake_reel.mjs` bakes the finished clips | C |
| DM20 | Borrowed motion longer than the loop it is put in | B20 | C |
| DM21 | A time warp runs backwards or races between two close footfalls | B21 | C |
| DM22 | Optimising toward "typical" collapses variety | L9, and the variety test | C |
| DM23 | A contact sheet sampled between beats showed a kick as gone; it was there, at full height, on the beat | Measure the peak before believing a sheet | C |
| DM24 | The springs passed every test while the audience saw almost no movement: the tests read the spring, not the skin at the point people look at | B22, and a test on the skin itself | C |
| DM25 | A narrow soft area with a large slide pulls the skin into a point | A dome that is wide and flat on top, and a small limit on the second mass | C, by eye |
