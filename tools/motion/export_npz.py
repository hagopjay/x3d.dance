"""python3 tools/motion/export_npz.py <out dir>   one .npz per clip and dancer, plus moves.json.

joints [23]; quats [frames, 23, 4] w x y z, local rotations from the HAnim rest pose, X3D axes
(+Y up, facing +Z); root [frames, 3] metres, offset of humanoid_root from rest; beats (loop
length). 24 poses a beat; frame 0 follows the last frame. "l_toes" and "r_toes" turn all five
metatarsophalangeal joints of that foot. Couples share one origin.
"""
import json
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
from blender import dance_moves as dm  # noqa: E402  (needs numpy only; bpy is imported when a body is built)

PB = 24
CMU = "The data used in this project was obtained from mocap.cs.cmu.edu. The database was created with funding from NSF EIA-0196217."

out = sys.argv[1]
os.makedirs(out, exist_ok=True)
names = dm._json("captured.json")["joints"]
clips, rows = dm.clips(), []
for cid, kind, beats, far, name in dm.table():
    speed = []
    for who in ("Ada", "Rex"):
        P, Q = dm.sample(cid, who, np.arange(beats * PB) / PB, centred=kind != "couple")
        np.savez_compressed(os.path.join(out, f"{cid}_{who}.npz"), joints=np.array(names), quats=Q[..., [3, 0, 1, 2]].astype("f4"), root=P.astype("f4"), beats=beats)
        turn = 2 * np.arccos(np.clip(np.abs((Q * np.roll(Q, -1, 0)).sum(-1)), 0, 1)) * PB  # radians a beat
        limbs = [i for i, n in enumerate(names) if n.split("_")[-1] in ("shoulder", "elbow", "hip", "knee") or n == "humanoid_root"]
        speed.append(np.sqrt((turn[:, limbs] ** 2).mean()) + 2 * np.sqrt((((np.roll(P, -1, 0) - P) * PB) ** 2).sum(1).mean()))
    rows.append(dict(id=cid, name=name, kind=kind, beats=beats, travels=far > 0.6, wander_m=far, files=[f"{cid}_Ada.npz", f"{cid}_Rex.npz"], _s=float(np.mean(speed)), credit=CMU))
order = sorted(r["_s"] for r in rows)
for r in rows:
    r["energy"] = 1 + min(4, int(5 * order.index(r["_s"]) / len(order)))
    del r["_s"]
json.dump(dict(poses_per_beat=PB, axes="X3D: +Y up, facing +Z, metres", quats="w x y z, local, from the HAnim rest pose", moves=rows), open(os.path.join(out, "moves.json"), "w"), indent=1)
print(len(rows), "moves,", {e: [r["id"] for r in rows if r["energy"] == e] for e in range(1, 6)})
