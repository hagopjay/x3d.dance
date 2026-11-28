# HAnim notes, 27 Nov 2026

## Where the standards are
- **HAnim 2.0** (ISO/IEC 19774-1 and -2:2019) is the ratified standard; ISO reconfirmed it in 2025.
- **HAnim 2.1** is a working draft. It holds clarifications, Pose, clothing/"coveroid" work and range-of-motion constraints; it is not a 3.0.
- **X3D 4.0** (ISO/IEC 19775-1:2023) is ratified; **X3D 4.1** is a CD (committee draft).

### What we target
- **Base:** X3D 4.0 + HAnim 2.0. `web/stage-4.0.x3d` and every `--x3d 4.0` build.
- **The aggressive lane:** X3D 4.1 with **HAnimPose**. `web/stage-4.1.x3d` carries 20 poses per dancer (each move's first key).

### Where HAnimPose goes: a conflict to watch
- The 4.1 CD prose gives HAnimHumanoid a `poses` field `[HAnimPose]`.
- x3d.py 4.0.65.8 (X3DUOM-generated) has **no** `poses` field.
- X_ITE 16.8.1 lists HAnimPose's default containerField as `children`, scans the humanoid's `children` for poses, and marks the node experimental.
- **We use `containerField='children'` inside HAnimHumanoid**, which is the only placement that validates against x3d.py and also runs in X_ITE. Revisit when the 4.1 UOM settles. (The 10 Nov hog finding saw the same gap.)

### HAnimPose children
- Only new HAnimJoint nodes (not USE), each with `name`, `center` and `rotation`. The linter enforces this.

### HAnimMotion as X_ITE plays it
- Channels look like `6 Xposition Yposition Zposition Zrotation Xrotation Yrotation 3 Zrotation Xrotation Yrotation …`.
- Values are degrees.
- The rotation order comes from the channel order.
- Position channels drive the joint's translation.

### Measured
Our exported performances play in X_ITE 16.8.1 under SwiftShader. The joints change between samples 1.7 s apart (`test/motion_check.mjs`).

## The suggested values do not agree with each other
Sources:
- **Joint names:** x3d.py's X3DUOM enumerations (146 joints, 146 segments, 118 feature points).
- **Hierarchy and centres:** John Carlson's spec-generated Humanoid1–4 / Humanoid4_1 (coderextreme/x3dschema @ 3c10248, Apache-2.0).
- **Cross-check:** Don Brutzman's HAnim2SpecificationLOA3Illustrated.

The Humanoid4 centres **match Table A.4 of 19774-1:2019 exactly** for the 10 rows checked against the spec page (`humanoid_root`, `sacroiliac`, `l_hip`, `l_knee`, `l_talocrural`, `r_shoulder`, `l_elbow`, `l_radiocarpal`, `skullbase`, `vl5`). But as anatomy:

| Problem in the LOA-4 values | Evidence | Rule applied (`hanim/spec.json` keeps `spec_center` raw) |
|---|---|---|
| Eyeballs, eyelids, eyebrows and jaw **below the shoulders** | `l_eyeball_joint` y = 1.3963; shoulder y = 1.4376 | **R1:** take them from the LOA-3 illustrated example (y = 1.6332). |
| Midcarpals **near the fingertips** | `l_midcarpal_1` y = 0.6975; dactylion site y = 0.6743 | **R2:** 35% of the way from the radiocarpal to the mean of its child carpometacarpals. |
| Feet about **12 cm short** | Toes end at z = 0.02, while the spec's toe-tip site is z = 0.1476 | **R3:** stretch each foot along z about the talocrural joint (k = 2.06). |
| `l/r_tarsal_interphalangeal_1` has **no centre** | 0 0 0 | **R0:** 2.4 cm ahead of the first MTP joint. |
| **27 leaf segments missing** (distal phalanges, eyes, jaw) | 119 of 146 | **R4:** add them by the spec's joint/segment naming pattern. |
| Sites attached to the **wrong joint**; 24 sites with **no position** | e.g. `l_tibiale_pt` under `l_hip`, at 0 0 0 | **R6:** attach each site to the bone it lies on (side-aware); tips go to their distal phalanx. **R7:** anatomical estimates for the 24 missing sites. |
| Right side is **asymmetric** (CAESAR body) in Table A.4, but mirrored in Brutzman's example | `r_shoulder` −0.1907 vs −0.2029 | We keep Table A.4 (the measured body). |

These look like errata candidates for HAnim 2.1 (Carol McDonald's revision list, Mantis 1495). Nothing has been filed; that waits for Jason's say-so.

## LOA membership
LOA-1 has 18 joints, LOA-2 71, LOA-3 94 and LOA-4 146 (from Humanoid1–4). The spec page's Table A.8 caption says LOA-3 is "89". The extra 5 in the models are face joints; the counts here follow the models, which also pass the linter.

## Joint limits
`ROM` in `hanim/humanoid.py` gives conservative adult range-of-motion values as `llimit`/`ulimit` (radians, X Y Z). The runtime clamps every pose to them; clamps per frame are a fitness term. HAnim 2.1's ROM constraints work is the place to align these.
