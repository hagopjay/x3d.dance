"""python3 export_lab.py CAST_DIR CLIPS_DIR OUT_DIR: what the lab page loads.  Bodies, dance clips and the Python fingerprints."""
import json
import os
import sys
from multiprocessing import Pool

import numpy as np

import jiggle

WHO = ("ada", "ada_bra", "rex", "rex_bare"); cast, clips, out = sys.argv[1:4]


def settings(b, who, clip, bpm=125):
    k = {}
    for n in ("breast", "glute"):
        k[n] = dict(jiggle.FEEL[b.sex][n], freq=list(jiggle.FEEL[b.sex][n]["freq"]), amount=1.0)
    return dict(who=who, clip=clip, bpm=bpm, **k, **jiggle.WORLD)


def print_of(job):
    who, clip = job; b = jiggle.Body(os.path.join(cast, who + ".npz")); b.use(settings(b, who, clip))
    return who, clip, jiggle.fingerprint(b.dance(os.path.join(clips, f'{clip}_{"Ada" if b.sex == "female" else "Rex"}.npz')))


def body(who):
    """Header (JSON) + arrays.  Numbers the springs use are written in full, so the page reads back the same 64 bits."""
    b = jiggle.Body(os.path.join(cast, who + ".npz")); z = np.load(os.path.join(cast, who + ".npz")); sizes, loops, mi = z["sizes"], z["loops"], z["mi"]
    corner = np.unique(np.concatenate([loops[:, None].astype(np.float64), z["uv"].astype(np.float64)], 1), axis=0, return_inverse=True); uniq, inv = corner[0], corner[1].ravel()
    start = np.concatenate([[0], np.cumsum(sizes)[:-1]]); tri, parts = [], []
    for m in range(len(json.loads(str(z["mats"])))):
        t = [(start[f], start[f] + i, start[f] + i + 1) for f in np.where(mi == m)[0] for i in range(1, sizes[f] - 1)]; parts.append(3 * len(t)); tri += t
    soft = np.stack([b.regions[r]["weight"] * b.regions[r]["gain"] for r in jiggle.REGIONS], 1)
    tip = np.stack([b.regions[r]["tip_weight"] * b.regions[r]["tip_gain"] for r in jiggle.REGIONS], 1)
    arrays = dict(V=z["V"].astype("<f4"), J=z["J"].astype("u1"), W=z["W"].astype("<f4"), soft=soft.astype("<f4"), tip=tip.astype("<f4"), at=uniq[:, 0].astype("<u4"), uv=uniq[:, 1:].astype("<f4"), tri=inv[np.array(tri)].astype("<u4"))
    head = dict(who=who, sex=b.sex, joints=b.names, parents=b.par.tolist(), centres=b.C.tolist(), parts=parts, mats=json.loads(str(z["mats"])), settings=settings(b, who, "running_man"),
                regions={r: dict(anchor=d["anchor"], pull=d["pull"], centre=d["centre"].tolist()) for r, d in b.regions.items()}, arrays={})
    data = b""
    for k, a in arrays.items(): head["arrays"][k] = [a.dtype.str[1:], len(data), a.size]; data += a.tobytes(); data += b"\0" * (-len(data) % 4)
    h = json.dumps(head, separators=(",", ":")).encode(); h += b" " * (-len(h) % 4)
    open(os.path.join(out, who + ".bin"), "wb").write(len(h).to_bytes(4, "little") + h + data); print(who, len(uniq), "corners", len(tri), "triangles", len(data) >> 10, "KB")


if __name__ == "__main__":
    os.makedirs(os.path.join(out, "clips"), exist_ok=True); moves = json.load(open(os.path.join(clips, "moves.json")))["moves"]
    for w in WHO: body(w)
    names = None
    for m in moves:
        with open(os.path.join(out, "clips", m["id"] + ".bin"), "wb") as f:
            for who in ("Ada", "Rex"):
                z = np.load(os.path.join(clips, f'{m["id"]}_{who}.npz')); names = [str(j) for j in z["joints"]]; assert z["root"].dtype == z["quats"].dtype == np.float32
                f.write(len(z["root"]).to_bytes(4, "little") + z["root"].astype("<f4").tobytes() + z["quats"].astype("<f4").tobytes())
    with Pool() as p: prints = p.map(print_of, [(w, m["id"]) for w in WHO for m in moves], chunksize=2)
    json.dump(dict(joints=names, moves=[{k: m[k] for k in ("id", "name", "beats", "energy") if k in m} for m in moves], credit=moves[0].get("credit", ""),
                   prints={w: {c: h for a, c, h in prints if a == w} for w in WHO}, curl=json.load(open(os.path.join(clips, "finger_curl.json")))), open(os.path.join(out, "lab.json"), "w"), separators=(",", ":"))
