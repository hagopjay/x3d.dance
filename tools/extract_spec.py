"""Build hanim/spec.json: the full HAnim 2.0 skeleton (every joint, segment and
site, with LOA membership), from the reference models and the normative name
lists. Run with: python3 -I tools/extract_spec.py <examples-dir> <x3d.py> <out.json>

Sources (recorded in the output's "provenance"):
  * joint/segment/site names: x3d.py (X3DUOM-generated) enumerations
    HANIMJOINTNAMEVALUES / HANIMSEGMENTNAMEVALUES / HANIMFEATUREPOINTNAMEVALUES
  * hierarchy, centers, site translations: John Carlson's spec-generated
    Humanoid1..4.x3d / Humanoid4_1.x3d (coderextreme/x3dschema, Apache-2.0),
    which reproduce ISO/IEC 19774-1:2019 Annex A suggested values
  * cross-check: HAnim2SpecificationLOA3Illustrated.x3d (Brutzman, Web3D archive)
"""
import ast
import hashlib
import json
import re
import sys
import xml.etree.ElementTree as ET


def vec(s):
    return [round(float(v), 4) for v in s.replace(",", " ").split()] if s else None


def read_enum(x3dpy, name):
    src = open(x3dpy, encoding="utf-8").read()
    start = src.index(name + " = (")
    end = src.index("\n)", start) + 2
    return list(ast.literal_eval(src[start + len(name) + 3:end]))


def walk(path):
    root = ET.parse(path).getroot()
    joints, segs, sites = {}, {}, {}

    def rec(e, pj, pseg):
        for c in e:
            name = (c.get("name") or "").strip()
            if c.tag == "HAnimJoint" and c.get("DEF"):
                joints[name] = {"parent": pj, "center": vec(c.get("center")) or [0, 0, 0]}
                rec(c, name, pseg)
            elif c.tag == "HAnimSegment" and c.get("DEF"):
                segs[name] = {"joint": pj}
                rec(c, pj, name)
            elif c.tag == "HAnimSite" and c.get("DEF"):
                sites[name] = {"joint": pj, "segment": pseg,
                               "translation": vec(c.get("translation")) or [0, 0, 0]}
                rec(c, pj, pseg)
            else:
                rec(c, pj, pseg)

    rec(root, None, None)
    return joints, segs, sites


def sha(path):
    return hashlib.sha256(open(path, "rb").read()).hexdigest()[:16]


def main(exdir, x3dpy, out):
    jn = read_enum(x3dpy, "HANIMJOINTNAMEVALUES")
    sn = read_enum(x3dpy, "HANIMSEGMENTNAMEVALUES")
    fn = read_enum(x3dpy, "HANIMFEATUREPOINTNAMEVALUES")
    levels = {}
    for loa in (1, 2, 3, 4):
        levels[loa] = walk(f"{exdir}/Humanoid{loa}.x3d")
    full_j, full_s, full_t = walk(f"{exdir}/Humanoid4_1.x3d")
    ref4_j, _, _ = levels[4]
    illus_j, illus_s, illus_t = walk(f"{exdir}/HAnim2SpecificationLOA3Illustrated.x3d")

    report = {}
    # centers in Humanoid4_1 must match Humanoid4 (same generator)
    report["center_mismatch_4_vs_4_1"] = [n for n in ref4_j if ref4_j[n]["center"] != full_j.get(n, {}).get("center")]
    report["joints_not_in_enum"] = sorted(set(full_j) - set(jn))
    report["enum_joints_not_in_model"] = sorted(set(jn) - set(full_j))
    report["segments_not_in_enum"] = sorted(set(full_s) - set(sn))
    report["enum_segments_not_in_model"] = sorted(set(sn) - set(full_s))
    report["sites_not_in_enum"] = sorted({s[:-3] if s.endswith("_pt") else s for s in full_t} - set(fn))
    report["loa3_vs_illustrated_joints"] = {
        "only_carlson": sorted(set(levels[3][0]) - set(illus_j)),
        "only_brutzman": sorted(set(illus_j) - set(levels[3][0])),
    }
    # cross-check centers with the illustrated LOA-3 example (mm tolerance)
    diffs = []
    for n, j in illus_j.items():
        if n in full_j:
            d = max(abs(a - b) for a, b in zip(j["center"], full_j[n]["center"]))
            if d > 0.001:
                diffs.append([n, round(d, 4)])
    report["loa3_center_diffs_over_1mm"] = diffs

    def loa_of(n, idx):
        for loa in (1, 2, 3, 4):
            if n in levels[loa][idx]:
                return loa
        return 4

    order = list(ref4_j)  # document order == depth-first spec order
    joints = []
    for n in order:
        raw = ref4_j[n]["center"]
        joints.append({"name": n, "parent": ref4_j[n]["parent"], "spec_center": raw,
                       "center": list(raw), "center_source": "spec", "loa": loa_of(n, 0)})
    J = {j["name"]: j for j in joints}
    kids = {}
    for j in joints:
        kids.setdefault(j["parent"], []).append(j["name"])

    # --- reconciliation (documented in docs/HANIM-SPEC-NOTES.md) ---
    # R1 face joints: the LOA-4 table puts eyeballs/jaw below the shoulders;
    #    use the Web3D LOA-3 illustrated example instead.
    for n in ["l_eyeball_joint", "r_eyeball_joint", "l_eyelid_joint", "r_eyelid_joint",
              "l_eyebrow_joint", "r_eyebrow_joint", "temporomandibular"]:
        if n in illus_j:
            J[n]["center"] = illus_j[n]["center"]; J[n]["center_source"] = "R1:loa3-illustrated"
    # R2 midcarpals sit near the fingertips; place them 35% of the way from the
    #    radiocarpal joint to the mean of their child carpometacarpals.
    for n in [j for j in J if "midcarpal" in j]:
        rc = J[J[n]["parent"]]["center"]
        ch = [J[k]["center"] for k in kids.get(n, [])]
        m = [sum(c[i] for c in ch) / len(ch) for i in range(3)]
        J[n]["center"] = [round(rc[i] + 0.35 * (m[i] - rc[i]), 4) for i in range(3)]
        J[n]["center_source"] = "R2:interpolated"
    # R0 the big-toe interphalangeal joint has no center in the source: put it
    #    2.4 cm ahead of the first metatarsophalangeal joint.
    for side in "lr":
        n = f"{side}_tarsal_interphalangeal_1"
        if J[n]["spec_center"] == [0, 0, 0]:
            m = J[f"{side}_metatarsophalangeal_1"]["center"]
            J[n]["center"] = [m[0], round(m[1] - 0.002, 4), round(m[2] + 0.024, 4)]
            J[n]["center_source"] = "R0:missing-in-source"
    # R3 feet are ~12 cm short (toes end at z=0.02 while the spec's toe-tip site
    #    is z=0.1476): stretch each foot along z about its talocrural joint so the
    #    second toe's distal joint lands 2.5 cm behind the tip.
    for side in "lr":
        ank = J[f"{side}_talocrural"]["center"]
        dip = J[f"{side}_tarsal_distal_interphalangeal_2"]["center"]
        k = ((0.1476 - 0.025) - ank[2]) / (dip[2] - ank[2])
        stack = list(kids.get(f"{side}_talocrural", []))
        while stack:
            n = stack.pop(); stack += kids.get(n, [])
            c = J[n]["center"]
            J[n]["center"] = [c[0], c[1], round(ank[2] + k * (c[2] - ank[2]), 4)]
            J[n]["center_source"] = f"R3:foot-stretch-k={k:.3f}"

    # segments: HAnim pairs each joint with one segment; the reference model
    # omits the 27 leaf segments, so add them by the spec's naming pattern.
    seg_joint = {n: s["joint"] for n, s in full_s.items()}
    leaf_rule = {"jaw": "temporomandibular"}
    for side in "lr":
        for part in ("eyeball", "eyelid", "eyebrow"):
            leaf_rule[f"{side}_{part}"] = f"{side}_{part}_joint"
        for d in range(1, 6):
            leaf_rule[f"{side}_carpal_distal_phalanx_{d}"] = (
                f"{side}_carpal_interphalangeal_1" if d == 1 else f"{side}_carpal_distal_interphalangeal_{d}")
            leaf_rule[f"{side}_tarsal_distal_phalanx_{d}"] = (
                f"{side}_tarsal_interphalangeal_1" if d == 1 else f"{side}_tarsal_distal_interphalangeal_{d}")
    segments = []
    for n in sn:
        jn_ = seg_joint.get(n) or leaf_rule.get(n)
        assert jn_ in J, (n, jn_)
        segments.append({"name": n, "joint": jn_, "loa": J[jn_]["loa"],
                         "source": "model" if n in seg_joint else "R4:leaf-rule"})

    # sites: prefer the illustrated spec example, then Humanoid4_1; tips that
    # the models leave at the origin are extrapolated from the last phalanx.
    sites = []
    seg_of_joint = {s["joint"]: s["name"] for s in segments}
    for n, s in full_t.items():
        t, src, jnt = s["translation"], "Humanoid4_1", s["joint"]
        if n in illus_t:
            t, src, jnt = illus_t[n]["translation"], "loa3-illustrated", illus_t[n]["joint"]
        if "_tip" in n or t == [0, 0, 0]:
            m = re.match(r"([lr])_(carpal|tarsal)_distal_phalanx_(\d)_tip(?:_pt)?", n)
            if m:
                side, kind, d = m.groups()
                last = f"{side}_{kind}_interphalangeal_1" if d == "1" else f"{side}_{kind}_distal_interphalangeal_{d}"
                prev = J[last]["parent"]
                a, b = J[prev]["center"], J[last]["center"]
                L = sum((b[i] - a[i]) ** 2 for i in range(3)) ** 0.5 or 1
                ext = 0.75 if kind == "carpal" else 0.9
                t = [round(b[i] + ext * (b[i] - a[i]), 4) for i in range(3)]
                if kind == "tarsal":  # toes: forward and on the floor
                    t = [b[0], 0.0016, round(b[2] + 0.025, 4)]
                jnt, src = last, "R5:tip-extrapolated"
        sites.append({"name": n, "joint": jnt, "segment": None, "translation": t, "source": src})

    # R6 attach every site to the bone it lies on: nearest point on any
    # joint→child-joint segment (the reference files attach many sites to the
    # wrong joint). Sites with no position at all are reported as `null`.
    def seg_dist(p, a, b):
        ab = [b[i] - a[i] for i in range(3)]; ap = [p[i] - a[i] for i in range(3)]
        L2 = sum(v * v for v in ab) or 1e-9
        u = max(0.0, min(1.0, sum(ab[i] * ap[i] for i in range(3)) / L2))
        return sum((ap[i] - u * ab[i]) ** 2 for i in range(3)) ** 0.5
    bones = [(j["name"], j["center"], J[c]["center"]) for j in joints for c in kids.get(j["name"], [])]
    S = {x["name"]: x for x in sites}
    c = lambda n: J[n]["center"]
    t_ = lambda n: S[n]["translation"]
    add = lambda a, d: [round(a[i] + d[i], 4) for i in range(3)]
    # R7 anatomical estimates for sites with no position in any source
    est = {"buttocks_standing_wall_contact_point_pt": lambda: [0.0, 0.86, -0.145],
           "waist_preferred_anterior_pt": lambda: [0.0, round(t_("navel_pt")[1] + 0.02, 4), round(t_("navel_pt")[2] - 0.005, 4)],
           "spine_1_middle_back_pt": lambda: add(c("vt6"), [0, 0, -0.06]),
           "spine_2_middle_back_pt": lambda: add(c("vl3"), [0, 0, -0.07]),
           "mesosternale_pt": lambda: [0.0, t_("l_thelion_pt")[1], round(t_("l_thelion_pt")[2] - 0.01, 4)],
           "l_chest_midsagittal_plane_pt": lambda: [0.05, t_("l_thelion_pt")[1], t_("l_thelion_pt")[2]],
           "r_chest_midsagittal_plane_pt": lambda: [-0.05, t_("r_thelion_pt")[1], t_("r_thelion_pt")[2]],
           "rear_center_midsagittal_plane_pt": lambda: [0.0, t_("l_thelion_pt")[1], round(c("vt6")[2] - 0.07, 4)],
           "adams_apple_pt": lambda: add(c("vc4"), [0, 0, 0.065]),
           "glabella_pt": lambda: [0.0, round(c("l_eyeball_joint")[1] + 0.018, 4), round(t_("sellion_pt")[2] + 0.004, 4)],
           "opisthocranion_pt": lambda: [0.0, round(c("l_eyeball_joint")[1] + 0.01, 4), round(c("skullbase")[2] - 0.12, 4)],
           "menton_pt": lambda: [0.0, round(c("temporomandibular")[1] - 0.085, 4), round(t_("sellion_pt")[2] - 0.01, 4)]}
    for side, sg in (("l", 1), ("r", -1)):
        est[f"{side}_suprapatella_pt"] = lambda side=side: add(c(f"{side}_knee"), [0, 0.06, 0.055])
        est[f"{side}_tibiale_pt"] = lambda side=side, sg=sg: add(c(f"{side}_knee"), [-sg * 0.04, -0.01, 0.02])
        est[f"{side}_axilla_posterior_folds_pt"] = lambda side=side, sg=sg: add(c(f"{side}_shoulder"), [-sg * 0.03, -0.08, -0.07])
        est[f"{side}_ectocanthus_pt"] = lambda side=side, sg=sg: add(c(f"{side}_eyeball_joint"), [sg * 0.02, 0, 0.008])
        est[f"{side}_bideltoid_pt"] = lambda side=side, sg=sg: add(c(f"{side}_shoulder"), [sg * 0.045, -0.04, 0])
        est[f"{side}_metacarpal_phalanx_3_pt"] = lambda side=side: add(c(f"{side}_metacarpophalangeal_3"), [0, 0, 0.012])
    for x in sites:
        if x["translation"] == [0, 0, 0] and x["name"] in est:
            x["translation"], x["source"] = est[x["name"]](), "R7:estimated"
    central = lambda n: not n.startswith(("l_", "r_"))
    for x in sites:
        if x["translation"] in (None, [0, 0, 0]):
            x["translation"], x["source"] = None, "missing"
            continue
        if x["source"].startswith("R5"):  # tips belong to their distal phalanx
            x["segment"] = seg_of_joint[x["joint"]]
            continue
        side = x["name"][:2] if not central(x["name"]) else None
        cand = [b for b in bones if central(b[0]) or (side and b[0].startswith(side))]
        best = min(cand, key=lambda b: seg_dist(x["translation"], b[1], b[2]))
        if best[0] != x["joint"]:
            x["source"] += f"+R6:reattached-from-{x['joint']}"
        x["joint"] = best[0]
        x["segment"] = seg_of_joint[best[0]]
        x["bone_distance"] = round(seg_dist(x["translation"], best[1], best[2]), 4)
    spec = {
        "standard": "ISO/IEC 19774-1:2019 HAnim 2.0 (Annex A suggested values)",
        "units": "metres, +Y up, figure faces +Z, +X is the figure's left",
        "counts": {"joints": len(joints), "segments": len(segments), "sites": len(sites),
                   "loa_joints": {l: len(levels[l][0]) for l in levels},
                   "loa_segments": {l: len(levels[l][1]) for l in levels},
                   },
        "enumerations": {"joints": jn, "segments": sn, "featurePoints": fn},
        "joints": joints, "segments": segments, "sites": sites,
        "checks": report,
        "provenance": {
            "x3d.py": {"file": x3dpy.split("/")[-1], "sha256_16": sha(x3dpy)},
            "models": {f: sha(f"{exdir}/{f}") for f in
                       ["Humanoid1.x3d", "Humanoid2.x3d", "Humanoid3.x3d", "Humanoid4.x3d",
                        "Humanoid4_1.x3d", "HAnim2SpecificationLOA3Illustrated.x3d"]},
            "repo": "coderextreme/x3dschema (Apache-2.0)",
        },
    }
    json.dump(spec, open(out, "w"), indent=1)
    print(json.dumps(spec["counts"]))
    print(json.dumps(report, indent=1)[:3000])


if __name__ == "__main__":
    main(*sys.argv[1:4])
