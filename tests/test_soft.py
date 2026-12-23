"""Soft tissue (soft/): the solver, the bodies the jiggle lab loads, and the displacers in the stages."""
import json
import math
import os
import random
import sys
import unittest

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT); sys.path.insert(0, os.path.join(ROOT, "soft"))
import exactmath as E  # noqa: E402
import jiggle  # noqa: E402

DATA = os.path.join(ROOT, "web", "jiggle", "data")
with open(os.path.join(DATA, "lab.json")) as _f: LAB = json.load(_f)


def clip(name, sex):
    """One of the lab's dances, in the form Body.dance takes."""
    with open(os.path.join(DATA, "clips", name + ".bin"), "rb") as f: b = f.read()
    at, k = 0, len(LAB["joints"])
    for who in ("female", "male"):
        n = int.from_bytes(b[at:at + 4], "little"); root = np.frombuffer(b, "<f4", 3 * n, at + 4).reshape(n, 3); quats = np.frombuffer(b, "<f4", 4 * k * n, at + 4 + 12 * n).reshape(n, k, 4)
        if who == sex: return dict(joints=LAB["joints"], root=root, quats=quats, beats=next(m["beats"] for m in LAB["moves"] if m["id"] == name))
        at += 4 + 12 * n + 16 * k * n


def far(a, b): return 1000 * max(float(np.linalg.norm(a[r] - b[r], axis=1).max()) for r in a)


class Soft(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.body = {w: jiggle.Body.from_lab(os.path.join(DATA, w + ".bin")) for w in ("ada", "ada_bra", "rex", "rex_bare")}
        cls.run_ada = cls.body["ada"].dance(clip("running_man", "female"))

    def test_fingerprints(self):
        self.assertEqual(jiggle.fingerprint(self.run_ada), LAB["prints"]["ada"]["running_man"])
        for w, c in (("ada_bra", "sway"), ("rex", "charleston")):
            b = self.body[w]; self.assertEqual(jiggle.fingerprint(b.dance(clip(c, b.sex))), LAB["prints"][w][c], (w, c)); self.assertLess(b.gap, 1e-5, "the loop closes")

    def test_the_round_of_the_bust_is_what_moves(self):
        for w in ("ada", "ada_bra"):
            b = self.body[w]; V = b.V; d = b.regions["breast_L"]; Y = self.run_ada
            i = np.where((V[:, 0] > 0.03) & (V[:, 0] < 0.13) & (abs(V[:, 1] - d["centre"][1]) < 0.06))[0]; top = i[V[i, 2].argmax()]
            self.assertGreater(d["weight"][top], 0.9, "the point that stands out furthest gets the whole slide")
            y = 1000 * (d["weight"][top] * Y["breast_L"][:, 1] + d["tip_weight"][top] * Y["breast_L_tip"][:, 1])
            self.assertTrue(45 < np.ptp(y) < 100, f"{w}: {np.ptp(y):.0f} mm from highest to lowest")

    def test_finer_steps_change_little(self):
        b = self.body["ada"]; c = clip("charleston", "female"); a = b.dance(c); b.world["substeps"] *= 4
        try: self.assertLess(far(a, b.dance(c)), 1.5)
        finally: b.world["substeps"] = jiggle.SUB

    def test_portable_maths(self):
        random.seed(1)
        for f, g, lo, hi in ((E.exp, math.exp, -8, 1), (E.sin, math.sin, 1e-6, 3), (E.cos, math.cos, 0, 1.4)):
            for _ in range(5000):
                x = random.uniform(lo, hi); self.assertLessEqual(abs(f(x) - g(x)), 2 * math.ulp(g(x)))

    def test_skips_are_found_and_kicks_are_not(self):
        t = np.arange(100) / 50; p = np.stack([0.1 * np.sin(6 * t), 0 * t, 0 * t], 1); p[60:] += [0.2, 0, 0]; J = jiggle.teleports(p, 50, 0)
        self.assertEqual((abs(J).sum(1) > 0).sum(), 1); self.assertAlmostEqual(J[60, 0], 0.2, delta=0.002)
        kick = np.cumsum(np.where(t < 1, 0, 4.0)) / 50; self.assertFalse(jiggle.teleports(np.stack([kick] * 3, 1), 50, 0).any())


class Displacers(unittest.TestCase):
    def test_displacers_are_the_slides(self):
        """Moving the skin with displacer weights is the same as moving it with the slides."""
        from hanim import mh
        if not os.path.isdir(os.path.join(mh.MH_ROOT, "targets", "cheek")): self.skipTest("MakeHuman assets not fetched")
        from hanim.humanoid import DANCERS, load_spec
        from soft import displacers as D
        spec = load_spec(); sk = mh.build(spec, "ada", DANCERS["ada"].height); b = D.body(sk, sk["centres"], spec, "female"); rng = np.random.default_rng(2)
        Y = {r: rng.normal(0, 0.02, 3) for r in jiggle.ALL}; R = np.tile(np.eye(3), (len(b.names), 1, 1)); want = b.skin(R, b.C, Y) - b.skin(R, b.C); got = np.zeros_like(want)
        for joint, all_ in D.displacers(b).items():
            for d in all_: got[d["index"]] += d["vectors"] * Y[d["name"][:-2]]["xyz".index(d["name"][-1])]
        self.assertLess(1000 * abs(got - want).max(), 0.6); self.assertGreater(1000 * abs(want).max(), 10)


if __name__ == "__main__":
    unittest.main()
