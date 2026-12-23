"""blender/dance_moves.py: the clips as Blender gets them."""
import json
import os
import sys
import unittest

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from blender import dance_moves as dm  # noqa: E402

try:
    import bpy
except ImportError:
    bpy = None


def rot(q, v):
    u = q[:3]
    return v + 2 * np.cross(u, np.cross(u, v) + q[3] * v)


def heads(who, p, q):
    """Joint centres by plain forward kinematics on web/data/skeleton_*.json."""
    names = dm._json("captured.json")["joints"]; J = {j["name"]: j for j in dm._json(f"skeleton_{who.lower()}.json")["joints"]}
    local = {n: q[i] for i, n in enumerate(names) if not n.endswith("_toes")}; W, C = {}, {}

    def go(n):
        if n in C:
            return
        c, up = np.array(J[n]["center"], float), J[n]["parent"]
        if up is None:
            C[n] = c + p; W[n] = local.get(n, np.array([0, 0, 0, 1.0])); return
        go(up); C[n] = C[up] + rot(W[up], c - np.array(J[up]["center"], float)); W[n] = dm._mul(W[up], local[n]) if n in local else W[up]
    for n in ("skullbase", "l_radiocarpal", "r_radiocarpal", "l_talocrural", "r_talocrural"):
        go(n)
    return {n: C[n] for n in ("skullbase", "l_radiocarpal", "r_radiocarpal", "l_talocrural", "r_talocrural")}


class DanceMoves(unittest.TestCase):
    def test_loops_and_unit_quaternions(self):
        for cid, _, beats, _, _ in dm.table():
            P, Q = dm.sample(cid, "Ada", [0.3, beats + 0.3])
            np.testing.assert_allclose(P[0], P[1], atol=1e-9); np.testing.assert_allclose(Q[0], Q[1], atol=1e-9)
            np.testing.assert_allclose(np.linalg.norm(Q, axis=-1), 1, atol=1e-9)

    def test_crossfade_starts_and_ends_on_the_clips(self):
        P, _ = dm.sequence("Rex", [(0, "running_man"), (8, "twist")], [2.0, 12.0])
        np.testing.assert_allclose(P[0], dm.sample("running_man", "Rex", [2.0])[0][0], atol=1e-9)
        np.testing.assert_allclose(P[1], dm.sample("twist", "Rex", [4.0])[0][0], atol=1e-9)

    def test_unknown_move_is_named(self):
        with self.assertRaisesRegex(KeyError, "no such move: moonwalk"):
            dm.sample("moonwalk", "Ada", [0])

    @unittest.skipUnless(bpy, "bpy not installed")
    def test_blender_puts_the_joints_where_the_library_does(self):
        bpy.ops.wm.read_factory_settings(use_empty=True)
        ob = dm.dancer("Ada"); dm.dance(ob, [(0, "charleston_kick")], end=4, bpm=120, fps=30)
        for frame in (1, 11, 38):
            bpy.context.scene.frame_set(frame); P, Q = dm.sample("charleston_kick", "Ada", [(frame - 1) / 15])
            for name, want in heads("Ada", P[0], Q[0]).items():
                x, y, z = ob.matrix_world @ ob.pose.bones[name].head
                np.testing.assert_allclose([x, z, -y], want, atol=2e-3, err_msg=f"{name} frame {frame}")


if __name__ == "__main__":
    unittest.main()
