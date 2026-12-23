"""Muscle-aware topology (hanim/refine.py). Skipped until tools/fetch_mh_assets.sh has been run."""
import os, sys, unittest
import numpy as np
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from hanim import mh, refine  # noqa: E402
from hanim.humanoid import DANCERS, load_spec  # noqa: E402

READY = os.path.isdir(os.path.join(mh.MH_ROOT, "targets", "cheek"))


@unittest.skipUnless(READY, "MakeHuman assets not fetched")
class Refine(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        spec = load_spec(); cls.built = {k: mh.build(spec, k, DANCERS[k[:3]].height) for k in ("ada", "ada_bra", "rex", "rex_bare")}
        plain = mh.OUTFITS["rex"]; mh.OUTFITS["plain"] = {k: v for k, v in plain.items() if k != "refine"}
        cls.plain = mh.build(spec, "plain", DANCERS["rex"].height); del mh.OUTFITS["plain"]

    def test_quads_and_edges(self):
        for k, r in self.built.items():
            for s in r["shapes"]:
                if s["kind"] in ("body", "clothes"):
                    seen = [(a, b) for f in s["faces"] for a, b in zip(f, f[1:] + f[:1])]
                    self.assertEqual({len(f) for f in s["faces"]}, {4}, (k, s["name"]))
                    self.assertEqual(len(seen), len(set(seen)), (k, s["name"], "an edge is used twice in one direction"))

    def test_masks(self):
        for k, r in self.built.items():
            want = {f"{s}_{n}" for s in "lr" for n in (("breast" if k.startswith("ada") else "pec"), "glute")}
            self.assertEqual(set(r["soft"]), want, k)
            for name, m in r["soft"].items():
                w = np.array([x for _, x in m]); x = r["coords"][[i for i, _ in m]][:, 0]
                self.assertGreater(w.max(), .95); self.assertGreaterEqual(w.min(), 0)
                self.assertTrue((x > 0).all() if name[0] == "l" else (x < 0).all(), (k, name))

    def test_weights(self):
        for k, r in self.built.items():
            t = np.zeros(len(r["coords"]))
            for lst in r["joint_weights"].values():
                for i, w in lst: t[i] += w
            self.assertTrue(np.allclose(t, 1), k)

    def test_skeleton_is_kept(self):
        a, b = self.plain["centres"], self.built["rex"]["centres"]
        self.assertLess(max(np.linalg.norm(np.subtract(a[j], b[j])) for j in a), 5e-4)

    def test_ogrid_is_a_disc(self):
        for n, rings, core, split in ((28, 3, .5, False), (34, 2, .5, False), (30, 2, .62, True)):
            nv, F, a, b = refine._ogrid(n, rings, core, split); L = refine._loops(F)
            self.assertEqual([len(x) for x in L], [n]); self.assertEqual({v for f in F for v in f}, set(range(nv)))


if __name__ == "__main__":
    unittest.main()
