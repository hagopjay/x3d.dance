# Soft tissue

Springs for the soft parts of the dancers: Ada's chest and glutes, Rex's pecs and glutes. The solver came from x3d.fem01 and now runs in three places with the same numbers.

| Where | What it does | Code |
|---|---|---|
| **Main stage** (`web/index.html`) | The dancers improvise and the springs follow, live in X_ITE. The skin moves through standard `HAnimDisplacer` nodes. The "Soft tissue" slider goes from off to double. | `web/src/soft.js`, `soft/displacers.py` |
| **Jiggle lab** (`web/jiggle/index.html`) | Tune everything on 59 dances and 4 bodies, beside the same dance without springs. | `web/jiggle/` |
| **Python and Blender** | The same loops as arrays, or baked onto an armature as extra bones. | `soft/jiggle.py`, `soft/solver.py`, `soft/exactmath.py` |

## How it works

- **Two masses per region.** The first carries the whole region. The second hangs on the first and carries only the round of it. It is quicker (6 Hz against 3 to 4), so the round swings further and quivers after a hit. Rex's muscles use only the first.
- **The moving area is centred on the fullest point.** For a woman's chest it is a dome worked out from the shape: 1 at the point that stands out furthest, fading toward the collarbone and past the fold. It depends on position alone, so cloth and the skin under it move together.
- **Springs differ by direction** (sideways, outward, up), stiffen as they stretch, and meet a soft stop before their limit. Left and right pull on each other a little, and forearms push the tissue aside.
- **Feel lives in `FEEL` in `soft/jiggle.py`,** tuned by eye for clothed, athletic bodies.

## In X3D

Each region has three `HAnimDisplacer` nodes per mass on its anchor joint (`vt5` or `sacroiliac`), one for each axis: Ada has 24, Rex 12. A displacement is how soft the vertex is, and the weight is the slide in metres. So a page moves the skin by setting 24 numbers a frame, and with every weight at 0 the dancer is exactly the one without springs. DEF names look like `Ada_breast_L_y` and `Ada_breast_L_tip_y`.

`python3 tools/build_web.py` writes the displacers into both stages, and `web/data/soft.json` for the page. They add 86 KB to a 4.1 MB stage.

## In Blender

```python
import json, sys, bpy
sys.path.append("soft"); import jiggle
ob = bpy.data.objects["ada"]                                  # an armature with its skinned meshes
body = jiggle.Body.from_object(ob, "female")                  # needs vertex groups soft_breast_L/R and soft_glute_L/R
body.use(json.load(open("settings.json")))                    # optional: "Copy settings" in the lab
jiggle.attach(ob, body)                                       # adds the bones; safe to repeat
jiggle.bake(ob, body, 1, 481, loop=4)                         # keys them from whatever the armature is doing
```

Each jiggle bone is one of the body's joints plus a slide, and takes skin weight only from that joint. Leave `loop` out when the animation does not loop.

## Measured (23 December 2026)

| Claim | Number | Behind it |
|---|---|---|
| Python and the browser give the same bits | 236 of 236 dance and body pairs; 40 of 40 random settings over 5 integrators | `node web/jiggle/test.mjs`; Python 3, Node 22 |
| The round of the bust moves visibly | 75 mm from highest to lowest in the running man, on the crop top. In the first version it was about 18 mm | `tests/test_soft.py` |
| Smaller time steps change little | 1.4 mm at worst with steps four times finer | `tests/test_soft.py` |
| Displacers move the skin as the bones do | within 0.6 mm at slides of 50 mm | `tests/test_soft.py`; X_ITE 16.8.1 in headless Chromium |
| Without a slide, the Blender body is unchanged | 0.0001 mm | bpy 5.3, on the four retopologized files |

**Exactness.** The solver uses only + - * / and square roots, in one fixed order. The built-in `exp`, `sin` and `cos` differ between machines, so `exactmath.py` replaces them. The live stage uses the same solver but not the same bits, because its poses arrive one at a time and at the display's own pace.

## Limits

- Tuned by eye. Nothing here was fitted to measurements of people.
- X_ITE does not recompute normals under a displacer, so shading on the main stage follows the unmoved skin. The lab and Blender do recompute them.
- An exported performance carries the joints (HAnimMotion), not the displacer weights, so the file plays without soft tissue.
- `web/moves.html` still shows the earlier, simplified bodies, without springs.
- Speed was measured only on a software renderer. No real graphics card was available.
- Six clips move the whole body up to 25 cm in one frame. The springs ignore those frames.

## Rebuilding the lab's data

`python3 soft/export_lab.py CAST_DIR CLIPS_DIR web/jiggle/data` writes the bodies, the dances and Python's fingerprints. `CLIPS_DIR` is the output of `tools/motion/export_npz.py`. `CAST_DIR` holds the film's textured bodies (`.npz`), which are not in this repository. After changing `FEEL`, run it again, then `python3 tools/build_web.py`.
