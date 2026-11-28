"""hanim-lint: X3D field checks (from x3d.py's X3DUOM-generated declarations)
plus HAnim 2.0 conformance rules that no schema expresses.

    python3 -m hanim.lint file.x3d [...]      exit 1 on any error
"""
from __future__ import annotations

import inspect
import re
import sys
import xml.etree.ElementTree as ET

from .humanoid import load_spec

try:
    import x3d.x3d as X3DPY  # x3d.py (X3D Python SAI), generated from X3DUOM
except Exception:  # pragma: no cover
    X3DPY = None

_FIELDS: dict = {}


def fields_of(tag):
    if tag in _FIELDS:
        return _FIELDS[tag]
    cls = getattr(X3DPY, tag, None) if X3DPY else None
    if cls is None or not inspect.isclass(cls):
        _FIELDS[tag] = None
        return None
    decl = {}
    for c in cls.__mro__:
        for fd in getattr(c, "FIELD_DECLARATIONS", lambda: [])() if hasattr(c, "FIELD_DECLARATIONS") else []:
            decl[fd[0]] = getattr(fd[2], "__name__", str(fd[2]))
    _FIELDS[tag] = decl
    return decl


ARITY = {"SFVec3f": 3, "SFRotation": 4, "SFColor": 3, "SFVec2f": 2}
MULTI = {"MFVec3f": 3, "MFRotation": 4, "MFColor": 3}
NONFIELD = {"DEF", "USE", "containerField", "class", "id", "style"}
SITE_SUFFIX = re.compile(r"^(?P<base>.+?)(_pt|_view)$")
TIP = re.compile(r"^[lr]_(carpal|tarsal)_distal_phalanx_\d_tip$")


def numbers(v):
    return [t for t in re.split(r"[\s,]+", v.strip()) if t]


def lint(path: str, spec: dict | None = None) -> list[str]:
    spec = spec or load_spec()
    errs: list[str] = []
    E = lambda m: errs.append(f"{path}: {m}")
    tree = ET.parse(path)
    root = tree.getroot()
    version = root.get("version")
    defs: dict = {}
    if X3DPY is None:
        E("x3d.py not importable: field checks skipped")

    # ---- generic X3D checks -------------------------------------------------
    for el in root.iter():
        tag = el.tag
        if tag in ("X3D", "head", "meta", "component", "unit", "Scene", "ROUTE", "IMPORT", "EXPORT", "field", "fieldValue"):
            continue
        decl = fields_of(tag)
        if decl is None:
            E(f"unknown node <{tag}>")
            continue
        if el.get("USE"):
            ref = el.get("USE")
            if ref not in defs:
                E(f"USE='{ref}' before its DEF")
            elif defs[ref] != tag:
                E(f"USE='{ref}' is a {defs[ref]}, used as {tag}")
            extra = set(el.attrib) - {"USE", "containerField"}
            if extra:
                E(f"USE='{ref}' carries attributes {sorted(extra)}")
            continue
        if el.get("DEF"):
            if el.get("DEF") in defs:
                E(f"duplicate DEF '{el.get('DEF')}'")
            defs[el.get("DEF")] = tag
        for k, v in el.attrib.items():
            if k in NONFIELD or k.startswith("{"):
                continue
            ft = decl.get(k)
            if ft is None:
                E(f"<{tag}> has no field '{k}' (x3d.py {getattr(X3DPY, '__version__', '?')})")
                continue
            n = numbers(v) if ft[:2] in ("SF", "MF") and ft[2:] not in ("String", "Bool", "Node") else None
            if n is not None:
                try:
                    [float(t) for t in n]
                except ValueError:
                    E(f"<{tag} {k}> not numeric: {v[:40]}")
                    continue
                if ft in ARITY and len(n) != ARITY[ft]:
                    E(f"<{tag} {k}> wants {ARITY[ft]} numbers, has {len(n)}")
                if ft in MULTI and len(n) % MULTI[ft]:
                    E(f"<{tag} {k}> length {len(n)} not a multiple of {MULTI[ft]}")

    # ---- HAnim 2.0 rules ----------------------------------------------------
    jnames = set(spec["enumerations"]["joints"])
    snames = set(spec["enumerations"]["segments"])
    fpts = set(spec["enumerations"]["featurePoints"])
    spec_parent = {j["name"]: j["parent"] for j in spec["joints"]}
    loa_of = {j["name"]: j["loa"] for j in spec["joints"]}
    for hum in root.iter("HAnimHumanoid"):
        hn = hum.get("name") or "?"
        if hum.get("USE"):
            continue
        if version and version.startswith("4") and hum.get("version") != "2.0":
            E(f"{hn}: X3D 4 requires HAnimHumanoid version='2.0'")
        loa = int(hum.get("loa", "-1"))
        skel = [c for c in hum if c.tag == "HAnimJoint" and c.get("containerField") == "skeleton"]
        if len(skel) != 1 or skel[0].get("name") != "humanoid_root":
            E(f"{hn}: skeleton must hold exactly one HAnimJoint named humanoid_root")
        prefix = hum.get("DEF", "").rsplit("_", 1)[0]
        tree_j, tree_s, tree_t = [], [], []

        def walk(e, parent):
            for c in e:
                if c.tag == "HAnimJoint" and not c.get("USE"):
                    n = c.get("name")
                    tree_j.append(n)
                    if n not in jnames:
                        E(f"{hn}: joint name '{n}' is not an HAnim 2.0 joint")
                    # parent must be the nearest present spec ancestor
                    p = spec_parent.get(n)
                    while p is not None and p not in present:
                        p = spec_parent.get(p)
                    if n != "humanoid_root" and p != parent:
                        E(f"{hn}: {n} is under {parent}, spec says {p}")
                    for lim in ("llimit", "ulimit"):
                        if c.get(lim) and len(numbers(c.get(lim))) not in (0, 3):
                            E(f"{hn}: {n} {lim} must have 0 or 3 values")
                    walk(c, n)
                elif c.tag == "HAnimSegment" and not c.get("USE"):
                    tree_s.append(c.get("name"))
                    if c.get("name") not in snames:
                        E(f"{hn}: segment name '{c.get('name')}' is not an HAnim 2.0 segment")
                    walk(c, parent)
                elif c.tag == "HAnimSite" and not c.get("USE"):
                    n = c.get("name")
                    tree_t.append(n)
                    m = SITE_SUFFIX.match(n)
                    if not (TIP.match(n) or (m and (m.group("base") in fpts or m.group(2) == "_view")) or n.endswith("_pt")):
                        E(f"{hn}: site '{n}' must end _pt/_view (or be a phalanx _tip)")
                    walk(c, parent)
                elif c.tag in ("HAnimPose", "HAnimMotion"):
                    continue
                else:
                    walk(c, parent)

        present = {c.get("name") for c in hum.iter("HAnimJoint") if not c.get("USE")}
        for c in skel:
            walk([c], None)
        if loa >= 1:
            need = {n for n, l in loa_of.items() if l <= loa}
            missing = need - present
            if missing:
                E(f"{hn}: LOA-{loa} is missing {len(missing)} joints, e.g. {sorted(missing)[:4]}")
        lists = {"joints": "HAnimJoint", "segments": "HAnimSegment", "sites": "HAnimSite"}
        for cf, tag in lists.items():
            listed = [c.get("USE") for c in hum if c.tag == tag and c.get("containerField") == cf]
            want = {"joints": tree_j, "segments": tree_s, "sites": tree_t}[cf]
            want_defs = {e.get("DEF") for e in hum.iter(tag) if e.get("DEF") and e.get("name") in set(want)}
            if set(listed) != want_defs or len(listed) != len(set(listed)):
                E(f"{hn}: {cf} field lists {len(listed)} USEs, skeleton has {len(want_defs)}")
        for e in hum.iter():
            if e.tag.startswith("HAnim") and e.get("DEF") and prefix and not e.get("DEF").startswith(prefix + "_"):
                E(f"{hn}: DEF '{e.get('DEF')}' lacks the humanoid prefix '{prefix}_'")
        # skinning: indices in range, every skin vertex weighted, weights sum to 1
        sc = next((c for c in hum if c.get("containerField") == "skinCoord" and c.tag.startswith("Coordinate")), None)
        if sc is not None and not sc.get("USE"):
            nv = len(numbers(sc.get("point", ""))) // 3
            tot = [0.0] * nv
            for jn_ in hum.iter("HAnimJoint"):
                if jn_.get("USE") or not jn_.get("skinCoordIndex"):
                    continue
                ii = [int(t) for t in numbers(jn_.get("skinCoordIndex"))]
                ww = [float(t) for t in numbers(jn_.get("skinCoordWeight", ""))]
                if len(ii) != len(ww):
                    E(f"{hn}: {jn_.get('name')} has {len(ii)} skinCoordIndex but {len(ww)} weights")
                    continue
                for i, w in zip(ii, ww):
                    if not 0 <= i < nv:
                        E(f"{hn}: {jn_.get('name')} skinCoordIndex {i} outside skinCoord (0..{nv - 1})"); break
                    tot[i] += w
            unw = sum(1 for t in tot if t == 0)
            bad = sum(1 for t in tot if t and abs(t - 1) > 0.01)
            if unw:
                E(f"{hn}: {unw} of {nv} skin vertices have no joint weight")
            if bad:
                E(f"{hn}: {bad} skin vertices have weights not summing to 1")
            for its in hum.iter("IndexedTriangleSet"):
                idx = [int(t) for t in numbers(its.get("index", ""))]
                if idx and (max(idx) >= nv or min(idx) < 0 or len(idx) % 3):
                    E(f"{hn}: skin IndexedTriangleSet index out of range or not triples")
            for ifs in hum.iter("IndexedFaceSet"):
                idx = [int(t) for t in numbers(ifs.get("coordIndex", "")) if t != "-1"]
                if idx and (max(idx) >= nv or min(idx) < 0):
                    E(f"{hn}: skin IndexedFaceSet coordIndex outside skinCoord")
                tci = ifs.get("texCoordIndex")
                if tci is not None and len(numbers(tci)) != len(numbers(ifs.get("coordIndex", ""))):
                    E(f"{hn}: texCoordIndex length differs from coordIndex")
        # HAnimPose (X3D 4.1): independent HAnimJoint children only
        for pose in hum.iter("HAnimPose"):
            if version != "4.1":
                E(f"{hn}: HAnimPose needs X3D 4.1 (file is {version})")
            for c in pose:
                if c.tag.startswith("Metadata"):
                    continue
                if c.tag != "HAnimJoint" or c.get("USE"):
                    E(f"{hn}: HAnimPose '{pose.get('name')}' may only hold new HAnimJoint nodes")
                elif c.get("name") not in present:
                    E(f"{hn}: pose joint '{c.get('name')}' not in the skeleton")
        # HAnimMotion (19774-2): channel/value bookkeeping
        for mo in hum.iter("HAnimMotion"):
            ch = mo.get("channels", "").strip()
            groups = [g.split() for g in re.split(r"(?:^|\s)\d+\s", " " + ch) if g.strip()]
            counts = [int(t) for t in re.findall(r"(?:^|\s)(\d+)(?=\s)", " " + ch)]
            joints = mo.get("joints", "").split()
            nvals = len(numbers(mo.get("values", "")))
            per = sum(len(g) for g in groups)
            if [len(g) for g in groups] != counts:
                E(f"{hn}: motion '{mo.get('name')}' channel counts {counts} do not match names")
            if len(joints) != len(groups):
                E(f"{hn}: motion '{mo.get('name')}' has {len(joints)} joints, {len(groups)} channel groups")
            if per and nvals % per:
                E(f"{hn}: motion '{mo.get('name')}' {nvals} values is not a multiple of {per}")
            for jn in joints:
                if jn not in present:
                    E(f"{hn}: motion joint '{jn}' not in the skeleton")
    return errs


def main(argv):
    spec = load_spec()
    bad = 0
    for p in argv:
        errs = lint(p, spec)
        print(f"{p}: {'OK' if not errs else str(len(errs)) + ' errors'}")
        for e in errs[:40]:
            print("  " + e)
        bad += bool(errs)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
