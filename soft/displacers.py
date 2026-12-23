"""Soft tissue as standard X3D: HAnimDisplacer nodes for the skin, and what a page needs to drive them.

A jiggle slide is a vector in one joint's axes, the same direction for every vertex and as large as that vertex is soft.
That is what an HAnimDisplacer on that joint does with one axis: displacement = softness along the axis, weight = metres.
So each soft region gets three displacers (x, y, z) for its main mass and three more for its ripple, and a page moves the
skin by setting 24 numbers.  With every weight at 0 the dancer is exactly the one without soft tissue."""
import json
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import jiggle  # noqa: E402

SMALLEST = 0.004     # softness below this moves a vertex by less than 0.2 mm, so it is left out


def body(skin, centres, spec, sex):
    """jiggle.Body from what hanim.mh.build() returns."""
    names = [j["name"] for j in spec["joints"]]; at = {n: i for i, n in enumerate(names)}; n = len(skin["coords"])
    per = [[] for _ in range(n)]
    for j, pairs in skin["joint_weights"].items():
        for v, w in pairs: per[v].append((at[j], w))
    k = max(map(len, per)); J, W = np.zeros((n, k), int), np.zeros((n, k))
    for v, own in enumerate(per):
        for i, (j, w) in enumerate(own): J[v, i], W[v, i] = j, w
    return jiggle.Body(dict(V=np.asarray(skin["coords"], float), J=J, W=W, joints=names, centres=np.array([centres[j] for j in names], float), sex=sex,
                            parents=np.array([at.get(j["parent"], -1) for j in spec["joints"]]), soft=json.dumps(skin["soft"])))


def displacers(b):
    """{joint: [{"name", "index", "vectors"}, ...]}, every weight 0 at rest."""
    out = {}
    for r, d in b.regions.items():
        for tip, w, g in (("", "weight", "gain"), ("_tip", "tip_weight", "tip_gain")):
            if tip and not d["feel"]["ripple"]: continue
            m = d[w] * d[g]; i = np.where(m >= SMALLEST)[0]
            for a, axis in enumerate("xyz"):
                v = np.zeros((len(i), 3)); v[:, a] = m[i]; out.setdefault(d["anchor"], []).append(dict(name=f"{r}{tip}_{axis}", index=i.tolist(), vectors=v))
    return out


def live(b):
    """What web/src/soft.js needs: where each region hangs, and how it feels."""
    return {"regions": {r: dict(anchor=d["anchor"], centre=[round(float(c), 6) for c in d["centre"]], pull={j: round(q, 6) for j, q in d["pull"].items()}) for r, d in b.regions.items()},
            "settings": {**{k: dict(b.regions[k + "_L"]["feel"], amount=1.0) for k in ("breast", "glute")}, **jiggle.WORLD}}
