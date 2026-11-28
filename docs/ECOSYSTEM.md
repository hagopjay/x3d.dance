# x3d.dance in the x3d.io ecosystem (28 Nov 2026)

Where the dancers meet the rest of the project, and what was measured when they were wired in. Grades: **C** = a named tool ran in this work, **L** = read or reasoned, **S** = suspected.

## Validation receipt (rig: Linux x86_64, Python 3.13.18, Node 22.23.5, x3d_mcp `ca0e75c`, x3d.py 4.0.65.8, X_ITE 16.8.1 in headless Chromium with SwiftShader, no GPU)

| File | Bytes | x3d_mcp `validate_xml` (XSD) | x3d_mcp `validate_semantic` before | after | `hanim.lint` |
|---|---|---|---|---|---|
| `web/stage-4.0.x3d` | 3,938,464 | valid, 0 errors | 1 error, 13 warnings | **0 errors**, 13 warnings | OK |
| `web/stage-4.1.x3d` | 4,001,962 | valid, 0 errors | 1 error, 13 warnings | **0 errors**, 13 warnings | OK |
| `web/stage-4.0-mannequin.x3d` | 462,294 | valid, 0 errors | 0 errors, 0 warnings | unchanged | not run |
| `node test/export_perf.mjs house 6 12` (synthetic house groove, 180 frames, 48 joints) | 4,383,895 | valid, 0 errors | 1 error, 13 warnings | same cause as the stage it embeds | not run |

Own suites: `python3 -m unittest discover -s tests` 19 tests OK (1 skipped); `node --test test/core.test.mjs test/witness.test.mjs` 17 of 17 (C). The other node scripts were not run here.

## What the validators found

| # | Finding | Grade | Fix |
|---|---|---|---|
| 1 | `profile-component`: the stages use `PhysicalMaterial` (Shape level 2) under profile `Immersive`, whose X3DUOM node list does not include it. `hanim.lint` does not check this. | C | `<component name='Shape' level='2'/>` is now written by `hanim/humanoid.py` whenever a body contains PhysicalMaterial, and added to both committed stages. Errors 1 to 0. |
| 2 | x3d_mcp says browsers that enforce the header "refuse to load" such a scene. X_ITE 16.8.1 **loads and draws** it: Ada and Rex render with textures and skinning, with and without the component statement. The rule is right about the header and overstates X_ITE for this node. | C | Reported in x3d.loom failure mode 516. |
| 3 | `hanim-skin-weight-zero`: 13 joints (Ada 9, Rex 4) bind 1 to 3 vertices at weight 0. Harmless, but it is dead data in a 4 MB file. | C that it is there, L that it is harmless | Not changed. Candidate for `hanim/mh.py` to prune weight-0 bindings. |

## Links to the rest of the project

| Lane | Where | How the dancers touch it |
|---|---|---|
| x3d_mcp | `src/validation/semantic.py` | Judge for every file above. HAnim rules (`hanim-*`) are a second opinion beside `hanim/lint.py`. |
| x3d-blender-io | `blender/x3d_dance_blender.py` | The dancers' own Blender lane (HAnimMotion to Action, Cycles). The add-on's behaviour node editor is a different node tree; the two are not merged. |
| Behaviour editor / Wire Lab | `x3d.loom/LEARNINGS-behaviour-graph.md` | Same method: a rule shared by cases, not code. The dancers' `witness.js` follows it for movement. |
| HAnim | `x3d.docs/docs/` | HAnim 2.0 LOA-4 skeleton (146 joints), HAnimMotion, HAnimPose. |
| x3d.music | `x3d.music` | The dancers listen to audio and beat-track it. Not yet connected to x3d.music's own scores; a future bridge. |
| x3d.loom | failure modes 516 to 518 | Method source: limits committed before training, run 1 kept, held-out check. |

## Third-party material and takedown

| Material | Licence | Where it stays |
|---|---|---|
| MakeHuman hm08 base mesh, rig, weights, clothes, textures | CC0 (MakeHuman team / Data Collection AB) | `web/assets/mh/`, stage geometry; pinned sources in `NOTICE` and `tools/fetch_mh_assets.sh` |
| X_ITE 16.8.1 | MIT (create3000) | Not committed; `npm run setup` |
| HAnim joint values | ISO/IEC 19774-1:2019 Annex A as reproduced by coderextreme/x3dschema (Apache 2.0) and x3d.py (Web3D Consortium) | `hanim/spec.json` |
| Commercial music (Dancing Queen test clip) | Not licensed here | Local only, never committed (`music/` is gitignored); no audio files in the tree (checked with `git ls-files`) |

**Rapid takedown:** if you own anything in this repository or in a demo built from it and want it removed, open an issue on hagopjay/x3d.dance and it will be taken down promptly.
