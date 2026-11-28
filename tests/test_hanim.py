"""python3 -m unittest discover -s tests"""
import os, re, shutil, subprocess, sys, tempfile, unittest
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from hanim.humanoid import load_spec, humanoid_scene  # noqa: E402
from hanim.lint import lint  # noqa: E402

SPEC = load_spec()


class Spec(unittest.TestCase):
    def test_counts(self):
        c = SPEC["counts"]
        self.assertEqual((c["joints"], c["segments"], c["sites"]), (146, 146, 118))
        self.assertEqual(c["loa_joints"], {"1": 18, "2": 71, "3": 94, "4": 146})

    def test_names_are_normative(self):
        e = SPEC["enumerations"]
        self.assertEqual({j["name"] for j in SPEC["joints"]}, set(e["joints"]))
        self.assertEqual({s["name"] for s in SPEC["segments"]}, set(e["segments"]))

    def test_every_value_has_a_source(self):
        self.assertTrue(all(j["center_source"] for j in SPEC["joints"]))
        self.assertTrue(all(s["translation"] is not None and s["source"] for s in SPEC["sites"]))

    def test_table_a4_spot_values(self):  # ISO/IEC 19774-1:2019 Table A.4, verified against the spec page
        J = {j["name"]: j["spec_center"] for j in SPEC["joints"]}
        self.assertEqual(J["l_knee"], [0.104, 0.4867, 0.0308])
        self.assertEqual(J["r_shoulder"], [-0.1907, 1.4407, -0.0325])
        self.assertEqual(J["skullbase"], [0.0044, 1.6209, 0.0236])

    def test_anatomy_after_reconciliation(self):
        J = {j["name"]: j["center"] for j in SPEC["joints"]}
        self.assertGreater(J["l_eyeball_joint"][1], J["l_shoulder"][1])         # eyes above shoulders
        self.assertGreater(J["l_midcarpal_1"][1], J["l_carpometacarpal_1"][1])  # wrist above hand
        self.assertGreater(J["l_tarsal_distal_interphalangeal_2"][2], J["l_talocrural"][2] + 0.15)  # toes ahead of ankle


class Builder(unittest.TestCase):
    def test_every_loa_lints_clean(self):
        with tempfile.TemporaryDirectory() as d:
            for loa in range(5):
                for v in ("4.0", "4.1"):
                    p = os.path.join(d, f"a{loa}{v}.x3d")
                    open(p, "w").write(humanoid_scene(SPEC, "ada", loa, v)[1])
                    self.assertEqual(lint(p, SPEC), [], f"LOA-{loa} X3D {v}")

    def test_stages_lint_clean(self):
        for v in ("4.0", "4.1"):
            self.assertEqual(lint(os.path.join(ROOT, "web", f"stage-{v}.x3d"), SPEC), [])


class LintAnswerKey(unittest.TestCase):
    """Each defect must be caught (the linter's answer key)."""
    def setUp(self):
        self.src = humanoid_scene(SPEC, "rex", 2, "4.1")[1]

    def caught(self, mutate, pattern):
        with tempfile.NamedTemporaryFile("w", suffix=".x3d", delete=False) as f:
            f.write(mutate(self.src)); p = f.name
        errs = lint(p, SPEC); os.unlink(p)
        self.assertTrue(any(re.search(pattern, e) for e in errs), f"{pattern} not in {errs[:5]}")

    def test_unknown_joint_name(self):
        self.caught(lambda s: s.replace('name="l_knee"', 'name="l_kneee"', 1), "not an HAnim 2.0 joint")

    def test_missing_from_joints_list(self):
        self.caught(lambda s: s.replace("<HAnimJoint USE=\"Rex_l_knee\" containerField=\"joints\"/>", "", 1), "joints field lists")

    def test_wrong_hierarchy(self):
        def m(s):  # move r_knee's subtree under the left hip by renaming
            return s.replace('name="r_knee"', 'name="l_shoulder"', 1)
        self.caught(m, "spec says|duplicate|LOA")

    def test_bad_version(self):
        self.caught(lambda s: s.replace('version="2.0"', 'version="1.0"', 1), "version='2.0'")

    def test_pose_in_40(self):
        self.caught(lambda s: s.replace("version='4.1'", "version='4.0'").replace("<HAnimHumanoid", "<HAnimHumanoid", 1).replace(
            '<HAnimJoint USE="Rex_humanoid_root" containerField="joints"/>',
            '<HAnimJoint USE="Rex_humanoid_root" containerField="joints"/><HAnimPose name="p"><HAnimJoint name="l_knee" rotation="1 0 0 0.5"/></HAnimPose>', 1),
            "HAnimPose needs X3D 4.1")

    def test_motion_bookkeeping(self):
        mo = "<HAnimMotion name='m' joints='humanoid_root l_knee' channels='6 Xposition Yposition Zposition Zrotation Xrotation Yrotation 3 Zrotation Xrotation Yrotation' values='1 2 3 4 5 6 7 8'/>"
        self.caught(lambda s: s.replace("</HAnimHumanoid>", mo + "</HAnimHumanoid>", 1), "not a multiple of 9")

    def test_skin_weights(self):
        src = humanoid_scene(SPEC, "rex", 2, "4.0", body="skin")[1]
        with tempfile.NamedTemporaryFile("w", suffix=".x3d", delete=False) as f:
            f.write(src); p = f.name
        self.assertEqual(lint(p, SPEC), [], "clean skin")
        bad = re.sub(r'skinCoordWeight="([0-9. ]+)"', lambda m: 'skinCoordWeight="' + " ".join(str(float(w) * 0.5) for w in m.group(1).split()) + '"', src, count=1)
        open(p, "w").write(bad)
        self.assertTrue(any("not summing to 1" in e for e in lint(p, SPEC)))
        os.unlink(p)

    def test_unknown_field(self):
        self.caught(lambda s: s.replace('<HAnimHumanoid ', '<HAnimHumanoid bogus="1" ', 1), "no field 'bogus'")

    def test_bad_arity(self):
        self.caught(lambda s: s.replace('center="', 'center="1 ', 1), "wants 3 numbers")


@unittest.skipUnless(shutil.which("python3") and __import__("importlib").util.find_spec("bpy"), "bpy not installed")
class BlenderRoundTrip(unittest.TestCase):
    def test_lossless(self):
        import xml.etree.ElementTree as ET, collections
        with tempfile.TemporaryDirectory() as d:
            out = os.path.join(d, "rt.x3d")
            subprocess.run([sys.executable, "-m", "blender.x3d_dance_blender", "roundtrip", os.path.join(ROOT, "web", "stage-4.1.x3d"), out],
                           cwd=ROOT, check=True, capture_output=True)
            sig = lambda p: collections.Counter((e.tag, tuple(sorted(e.attrib.items()))) for e in ET.parse(p).getroot().find("Scene").iter())
            self.assertEqual(sig(os.path.join(ROOT, "web", "stage-4.1.x3d")), sig(out))
            self.assertEqual(lint(out, SPEC), [])


if __name__ == "__main__":
    unittest.main()
