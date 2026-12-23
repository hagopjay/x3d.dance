"""HAnim 2.0 humanoid builder: every joint, segment and site from spec.json,
at any level of articulation, as X3D 4.0 (or 4.1 with HAnimPose) XML.

    python3 -m hanim.humanoid --loa 4 --dancer ada --out out/Ada_LOA4.x3d

Geometry is a plain mannequin: one capsule per segment, laid out in humanoid
coordinates (HAnim joints rotate about `center`; they never translate), so
the same file is a valid HAnim figure in X_ITE, x3d.py and Blender.
"""
from __future__ import annotations

import argparse
import json
import math
import os
from dataclasses import dataclass, field
from xml.sax.saxutils import quoteattr

HERE = os.path.dirname(os.path.abspath(__file__))
SPEC_PATH = os.path.join(HERE, "spec.json")


def load_spec(path: str = SPEC_PATH) -> dict:
    with open(path, encoding="utf-8") as f:
        return json.load(f)


# ----------------------------------------------------------------- dancers --
@dataclass
class Dancer:
    key: str
    name: str
    gender: str
    height: float            # metres, top of head
    shoulder: float = 1.0    # half-width factor for the arm chains
    hip: float = 1.0         # half-width factor for the leg chains
    skin: tuple = (0.80, 0.66, 0.52)
    accent: tuple = (0.10, 0.55, 0.60)
    joint: tuple = (0.15, 0.15, 0.18)
    info: dict = field(default_factory=dict)


DANCERS = {
    "ada": Dancer("ada", "Ada", "female", 1.68, shoulder=0.94, hip=1.05,
                  skin=(0.86, 0.70, 0.58), accent=(0.85, 0.35, 0.42), joint=(0.30, 0.12, 0.25)),
    "rex": Dancer("rex", "Rex", "male", 1.80, shoulder=1.07, hip=0.98,
                  skin=(0.62, 0.46, 0.34), accent=(0.12, 0.55, 0.62), joint=(0.10, 0.16, 0.20)),
}

SPEC_HEIGHT = 1.7504  # skull_vertex_pt in the suggested values

# Range of motion, radians, as HAnimJoint llimit/ulimit (X Y Z Euler about
# the joint's local axes, figure facing +Z). Conservative adult values after
# AAOS-style normal ROM tables; the choreographer clamps to these.
D = math.radians
ROM = {
    "sacroiliac": ([-30, -30, -20], [30, 30, 20]),
    "l_hip": ([-120, -45, -30], [30, 45, 45]), "r_hip": ([-120, -45, -45], [30, 45, 30]),
    "l_knee": ([0, -10, -5], [150, 10, 5]), "r_knee": ([0, -10, -5], [150, 10, 5]),
    "l_talocrural": ([-50, -20, -25], [25, 20, 25]), "r_talocrural": ([-50, -20, -25], [25, 20, 25]),
    "vl5": ([-30, -15, -20], [45, 15, 20]), "vl1": ([-15, -10, -15], [25, 10, 15]),
    "vt6": ([-15, -15, -15], [20, 15, 15]), "vt1": ([-10, -10, -10], [10, 10, 10]),
    "vc4": ([-40, -40, -30], [50, 40, 30]), "skullbase": ([-25, -40, -20], [30, 40, 20]),
    "l_sternoclavicular": ([-15, -25, -10], [15, 25, 40]), "r_sternoclavicular": ([-15, -25, -40], [15, 25, 10]),
    "l_shoulder": ([-180, -90, -60], [60, 90, 180]), "r_shoulder": ([-180, -90, -180], [60, 90, 60]),
    "l_elbow": ([-150, -90, -5], [0, 90, 5]), "r_elbow": ([-150, -90, -5], [0, 90, 5]),
    "l_radiocarpal": ([-70, -20, -30], [80, 20, 20]), "r_radiocarpal": ([-70, -20, -20], [80, 20, 30]),
}


# ------------------------------------------------------------- body shapes --
def radius_for(seg: str) -> float:
    s = seg
    if s in ("sacrum",): return 0.11
    if s == "pelvis": return 0.13
    if s.startswith(("l1", "l2", "l3", "l4", "l5")): return 0.115
    if s.startswith("t") and s[1:].isdigit():
        n = int(s[1:]); return 0.10 + 0.045 * math.sin(math.pi * min(n, 12) / 12)
    if s.startswith("c") and s[1:].isdigit(): return 0.05
    if s == "skull": return 0.095
    if s == "jaw": return 0.03
    if "eyeball" in s: return 0.012
    if "eyelid" in s or "eyebrow" in s: return 0.006
    if s.endswith("thigh"): return 0.072
    if s.endswith("calf"): return 0.052
    if s.endswith("clavicle"): return 0.028
    if s.endswith("scapula"): return 0.03
    if s.endswith("upperarm"): return 0.045
    if s.endswith("forearm"): return 0.035
    if "carpal" in s and "phalanx" in s: return 0.0085 if not s.endswith("_1") else 0.0105
    if "metacarpal" in s or "carpal" in s or s.endswith("hand") or "trapezium" in s or "trapezoid" in s or "capitate" in s or "hamate" in s: return 0.014
    if "tarsal" in s and "phalanx" in s: return 0.009 if not s.endswith("_1") else 0.012
    if "metatarsal" in s: return 0.016
    if s.endswith(("talus", "navicular", "cuboid", "calcaneus")) or "cuneiform" in s or s.endswith("foot"): return 0.026
    return 0.02


def sub(a, b): return [a[i] - b[i] for i in range(3)]
def add(a, b): return [a[i] + b[i] for i in range(3)]
def mul(a, k): return [v * k for v in a]
def norm(a): return math.sqrt(sum(v * v for v in a))
def f(v): return " ".join(f"{x:.4f}".rstrip("0").rstrip(".") if abs(x) > 1e-9 else "0" for x in v)


def y_to(d):
    """SFRotation turning +Y onto direction d."""
    L = norm(d) or 1.0
    d = [v / L for v in d]
    ax = [d[2], 0.0, -d[0]]  # (0,1,0) x d
    s = norm(ax)
    c = max(-1.0, min(1.0, d[1]))
    if s < 1e-8:
        return [1, 0, 0, 0 if c > 0 else math.pi]
    return [ax[0] / s, ax[1] / s, ax[2] / s, math.acos(c)]


# ------------------------------------------------------------ the skeleton --
class Figure:
    """Joint/segment/site tables for one dancer at one LOA."""

    def __init__(self, spec: dict, dancer: Dancer, loa: int, centres: dict | None = None):
        self.spec, self.dancer, self.loa = spec, dancer, loa
        self.centres = centres
        alljoints = {j["name"]: j for j in spec["joints"]}
        keep = (lambda j: j["loa"] <= loa) if loa >= 1 else (lambda j: j["name"] == "humanoid_root")
        self.joints = [dict(j) for j in spec["joints"] if keep(j)]
        names = {j["name"] for j in self.joints}
        for j in self.joints:  # re-parent to the nearest kept ancestor
            p = j["parent"]
            while p is not None and p not in names:
                p = alljoints[p]["parent"]
            j["parent"] = p
        self.J = {j["name"]: j for j in self.joints}
        self.kids: dict = {}
        for j in self.joints:
            self.kids.setdefault(j["parent"], []).append(j["name"])
        self._shape(alljoints)
        # segments: one per kept joint; at LOA-0 the sacrum carries the body
        self.segments = [s for s in spec["segments"] if s["joint"] in names]
        if loa == 0:
            self.segments = [s for s in spec["segments"] if s["name"] == "sacrum"]
        self.seg_of = {s["joint"]: s["name"] for s in self.segments}
        self.sites = []
        for s in spec["sites"]:
            j = s["joint"]
            while j is not None and j not in names:
                j = alljoints[j]["parent"]
            t = self.p(s["translation"], s["joint"])
            if centres:  # move each site with its (fitted) joint
                b = self._base[s["joint"]]
                t = [round(centres[s["joint"]][i] + (s["translation"][i] - b[i]) * self._k, 4) for i in range(3)]
            self.sites.append({**s, "joint": j, "segment": self.seg_of.get(j, "sacrum"), "translation": t})

    # scale to the dancer's height and shoulder/hip widths
    def _shape(self, alljoints):
        k = self.dancer.height / SPEC_HEIGHT
        chains = {}
        for side in "lr":
            for root, fac in ((f"{side}_sternoclavicular", self.dancer.shoulder), (f"{side}_hip", self.dancer.hip)):
                stack = [root]
                while stack:
                    n = stack.pop()
                    chains[n] = (root, fac)
                    stack += [c["name"] for c in self.spec["joints"] if c["parent"] == n]
        self._chains, self._k = chains, k
        base = {n: j["center"] for n, j in alljoints.items()}
        self._base = base
        for j in self.joints:
            j["center"] = list(self.centres[j["name"]]) if self.centres else self.p(base[j["name"]], j["name"])

    def p(self, v, joint_name):
        """Spec-space point → dancer space."""
        x, y, z = v
        if joint_name in self._chains:
            root, fac = self._chains[joint_name]
            x += (fac - 1.0) * self._base[root][0]
        return [round(x * self._k, 4), round(y * self._k, 4), round(z * self._k, 4)]

    def bone_end(self, joint):
        """Far end of the bone that starts at `joint` (child or site tip)."""
        c = self.J[joint]["center"]
        kids = self.kids.get(joint, [])
        if kids:
            ends = [self.J[k]["center"] for k in kids]
            if len(ends) > 1:  # branch: aim at the mean child, keep it short
                m = mul([sum(e[i] for e in ends) for i in range(3)], 1 / len(ends))
                return m
            return ends[0]
        tips = [s["translation"] for s in self.sites if s["joint"] == joint and "_tip" in s["name"]]
        if tips:
            return tips[0]
        if joint == "skullbase" or joint.startswith("vc1"):
            return add(c, [0, 0.12 * self._k, 0.01])
        return add(c, [0, 0.02, 0.02])


# ----------------------------------------------------------------- writer --
class X:
    def __init__(self):
        self.lines: list[str] = []
        self.depth = 0

    def open(self, tag, **a):
        self.lines.append("  " * self.depth + f"<{tag}{self._a(a)}>")
        self.depth += 1

    def close(self, tag):
        self.depth -= 1
        self.lines.append("  " * self.depth + f"</{tag}>")

    def leaf(self, tag, **a):
        self.lines.append("  " * self.depth + f"<{tag}{self._a(a)}/>")

    def raw(self, s):
        self.lines.append("  " * self.depth + s)

    @staticmethod
    def _a(a):
        out = []
        for k, v in a.items():
            if v is None:
                continue
            k = {"DEF_": "DEF", "USE_": "USE", "cf": "containerField"}.get(k, k)
            out.append(f" {k}={quoteattr(str(v))}")
        return "".join(out)


def mfstring(items):
    return " ".join('"' + s.replace('"', '\\"') + '"' for s in items)


def metadata_set(x: X, name: str, entries: dict, cf="metadata", reference=None):
    x.open("MetadataSet", name=name, cf=cf, reference=reference)
    for k, v in entries.items():
        if isinstance(v, dict):
            metadata_set(x, k, v, cf="value")
        elif isinstance(v, bool):
            x.leaf("MetadataBoolean", name=k, value="true" if v else "false", cf="value")
        elif isinstance(v, int):
            x.leaf("MetadataInteger", name=k, value=v, cf="value")
        elif isinstance(v, float):
            x.leaf("MetadataFloat", name=k, value=f"{v:g}", cf="value")
        elif isinstance(v, (list, tuple)) and v and all(isinstance(e, (int, float)) for e in v):
            x.leaf("MetadataFloat", name=k, value=" ".join(f"{e:g}" for e in v), cf="value")
        elif isinstance(v, (list, tuple)):
            x.leaf("MetadataString", name=k, value=mfstring([str(e) for e in v]), cf="value")
        else:
            x.leaf("MetadataString", name=k, value=mfstring([str(v)]), cf="value")
    x.close("MetadataSet")


def write_humanoid(x: X, fig: Figure, prefix: str, x3d_version="4.0", poses=None, motions=None,
                   provenance=None, skin=None):
    d = fig.dancer
    P = lambda n: f"{prefix}_{n}"
    info = [f"authorName=x3d.dance", f"gender={d.gender}", f"height={d.height}",
            "usageRestrictions=CC BY 4.0 mannequin; HAnim suggested values per ISO/IEC 19774-1:2019 Annex A",
            f"humanoidVersion=0.1"]
    x.open("HAnimHumanoid", DEF_=P("humanoid"), name=prefix, version="2.0", loa=fig.loa,
           skeletalConfiguration="BASIC", info=mfstring(info),
           description=f"{d.name}: HAnim 2.0 LOA-{fig.loa} mannequin ({len(fig.joints)} joints)")
    metadata_set(x, "HAnimHumanoid.info", {"gender": d.gender, "height": d.height,
                                           "x3d.dance": {"dancer": d.key, "spec": fig.spec["standard"],
                                                         "centerSources": "see hanim/spec.json checks + docs/HANIM-SPEC-NOTES.md",
                                                         **(provenance or {})}})

    def appearance(kind):
        col = {"skin": d.skin, "accent": d.accent, "joint": d.joint}[kind]
        key = P(f"look_{kind}")
        if key in seen_look:
            x.leaf("Appearance", USE_=key)
        else:
            seen_look.add(key)
            x.open("Appearance", DEF_=key)
            x.leaf("Material", diffuseColor=f(col), specularColor="0.2 0.2 0.2", shininess=0.3)
            x.close("Appearance")

    seen_look: set = set()
    accent_parts = ("thigh", "calf", "pelvis", "sacrum", "upperarm", "forearm")

    def segment(jn):
        seg = fig.seg_of.get(jn)
        if not seg:
            return
        x.open("HAnimSegment", DEF_=P(seg), name=seg)
        if skin is not None:
            pass  # the skin is the body; segments keep their sites
        elif fig.loa == 0:
            # LOA-0: the whole body is one rigid segment
            for j in fig.spec["joints"]:
                body_bone(j["name"], use_spec=True)
        else:
            body_bone(jn)
        for s in fig.sites:
            if s["segment"] == seg:
                x.leaf("HAnimSite", DEF_=P(s["name"]), name=s["name"], translation=f(s["translation"]))
        x.close("HAnimSegment")

    def body_bone(jn, use_spec=False):
        if use_spec:
            c = fig.p(fig._base[jn], jn)
            kids = [j["name"] for j in fig.spec["joints"] if j["parent"] == jn]
            e = fig.p(fig._base[kids[0]], kids[0]) if kids else add(c, [0, 0.02, 0.02])
            seg = next((s["name"] for s in fig.spec["segments"] if s["joint"] == jn), "x")
        else:
            c, e, seg = fig.J[jn]["center"], fig.bone_end(jn), fig.seg_of[jn]
        r = radius_for(seg) * fig._k
        dv = sub(e, c)
        L = norm(dv)
        kind = "accent" if seg.endswith(accent_parts) else "skin"
        if seg == "skull":
            top = add(c, [0, 0.11 * fig._k, 0.01 * fig._k])
            x.open("Transform", translation=f(top), scale="0.9 1.1 1")
            x.open("Shape"); appearance("skin"); x.leaf("Sphere", radius=f"{r:.4f}"); x.close("Shape")
            x.close("Transform")
            return
        if L < 1e-4:
            return
        mid = add(c, mul(dv, 0.5))
        flat = seg in ("pelvis", "sacrum") or (seg[:1] in "lt" and seg[1:].isdigit())
        x.open("Transform", translation=f(mid), rotation=f(y_to(dv)), scale="1.35 1 0.85" if flat else None)
        x.open("Shape"); appearance(kind)
        x.leaf("Cylinder", radius=f"{r:.4f}", height=f"{L:.4f}", top="false", bottom="false")
        x.close("Shape")
        x.close("Transform")
        if seg == "pelvis":  # one rounded basin instead of a short tube
            x.open("Transform", translation=f(add(c, [0, -0.03 * fig._k, 0])), scale="1.25 0.75 0.85")
            x.open("Shape"); appearance("accent"); x.leaf("Sphere", radius=f"{r:.4f}"); x.close("Shape")
            x.close("Transform")
        elif 0.007 < r and not flat:
            x.open("Transform", translation=f(c))
            x.open("Shape"); appearance("joint"); x.leaf("Sphere", radius=f"{r * 1.02:.4f}"); x.close("Shape")
            x.close("Transform")

    def joint(jn, cf):
        j = fig.J[jn]
        lim = ROM.get(jn)
        jw = (skin or {}).get("joint_weights_loa", {}).get(jn)
        x.open("HAnimJoint", DEF_=P(jn), name=jn, center=f(j["center"]), cf=cf,
               llimit=f([D(v) for v in lim[0]]) if lim else None,
               ulimit=f([D(v) for v in lim[1]]) if lim else None,
               skinCoordIndex=" ".join(str(i) for i, _ in jw) if jw else None,
               skinCoordWeight=" ".join(f"{w:.4f}".rstrip("0").rstrip(".") for _, w in jw) if jw else None)
        segment(jn)
        for d in (skin or {}).get("displacers", {}).get(jn, []):  # soft tissue: weight = metres along one axis (soft/displacers.py)
            x.leaf("HAnimDisplacer", DEF_=P(d["name"]), cf="displacers", name=d["name"] + "_action", weight="0",
                   coordIndex=" ".join(map(str, d["index"])),
                   displacements=" ".join(" ".join(f"{c:.3f}".rstrip("0").rstrip(".") for c in v) for v in d["vectors"]))
        for k in fig.kids.get(jn, []):
            joint(k, "children")
        x.close("HAnimJoint")

    if skin is not None and "shapes" in skin:
        write_mh_skin(x, P, skin)
    elif skin is not None:
        V, N, T, C = skin["coords"], skin["normals"], skin["tris"], skin["colors"]
        x.leaf("Coordinate", DEF_=P("skinCoord"), cf="skinCoord", point=", ".join(f(v) for v in V))
        x.leaf("Normal", DEF_=P("skinNormal"), cf="skinNormal", vector=", ".join(f(v) for v in N))
        x.open("Shape", DEF_=P("skinShape"), cf="skin")
        x.open("Appearance"); x.leaf("Material", diffuseColor="1 1 1", specularColor="0.25 0.25 0.25", shininess=0.35); x.close("Appearance")
        x.open("IndexedTriangleSet", index=" ".join(str(i) for i in T.reshape(-1)), normalPerVertex="true", colorPerVertex="true", solid="true")
        x.leaf("Coordinate", USE_=P("skinCoord"))
        x.leaf("Normal", USE_=P("skinNormal"))
        x.leaf("Color", color=", ".join(f(c) for c in C))
        x.close("IndexedTriangleSet"); x.close("Shape")
    joint("humanoid_root", "skeleton")
    for j in fig.joints:
        x.leaf("HAnimJoint", USE_=P(j["name"]), cf="joints")
    for s in fig.segments:
        x.leaf("HAnimSegment", USE_=P(s["name"]), cf="segments")
    for s in fig.sites:
        x.leaf("HAnimSite", USE_=P(s["name"]), cf="sites")
    for m in motions or []:
        x.raw(m)
    if x3d_version == "4.1":
        for p in poses or []:
            x.raw(p)
    x.close("HAnimHumanoid")


SKIN_LOOK = {  # PhysicalMaterial per part (linear colours, roughness)
    "body": dict(rough=0.55), "hair": dict(rough=0.45), "clothes": dict(rough=0.8),
    "eyebrows": dict(rough=0.9), "eyelashes": dict(rough=0.9), "eyes": dict(rough=0.15),
}


def write_mh_skin(x: X, P, skin):
    """One skinCoord/skinNormal; one textured Shape per mesh (body, hair, clothes…)."""
    V, N = skin["coords"], skin["normals"]
    x.leaf("Coordinate", DEF_=P("skinCoord"), cf="skinCoord", point=", ".join(f(v) for v in V))
    x.leaf("Normal", DEF_=P("skinNormal"), cf="skinNormal", vector=", ".join(f(v) for v in N))
    pre = skin.get("tex_prefix", "assets/mh/")
    # draw order: opaque first, alpha-masked hair/brows/lashes last
    order = sorted(skin["shapes"], key=lambda sh: sh["kind"] in ("hair", "eyebrows", "eyelashes"))
    first = True
    for sh in order:
        look = SKIN_LOOK.get(sh["kind"], SKIN_LOOK["clothes"])
        tex = sh.get("texture")
        x.open("Shape", DEF_=P(f"skin_{sh['name']}"), cf="skin")
        alpha = tex and tex["alpha"]
        x.open("Appearance", alphaMode="MASK" if alpha else None, alphaCutoff="0.35" if alpha else None)
        col = tuple(c ** 2.2 for c in skin["skin_color"]) if sh["kind"] == "body" and not tex else (1, 1, 1)  # sRGB -> linear
        x.open("PhysicalMaterial", baseColor=f(col), roughness=look["rough"], metallic="0")
        if tex:
            x.leaf("ImageTexture", cf="baseTexture", url=f'"{pre}{tex["file"]}"', repeatS="false", repeatT="false")
        x.close("PhysicalMaterial")
        x.close("Appearance")
        idx = " ".join(" ".join(str(v) for v in face) + " -1" for face in sh["faces"])
        uv = tex and sh.get("tfaces") is not None
        x.open("IndexedFaceSet", coordIndex=idx, normalPerVertex="true", creaseAngle="3.14",
               solid="false" if sh["kind"] in ("hair", "eyebrows", "eyelashes", "clothes") else "true",
               texCoordIndex=" ".join(" ".join(str(t) for t in tf) + " -1" for tf in sh["tfaces"]) if uv else None)
        if first:
            x.leaf("Coordinate", USE_=P("skinCoord")); first = False
        else:
            x.leaf("Coordinate", USE_=P("skinCoord"))
        x.leaf("Normal", USE_=P("skinNormal"))
        if uv:
            x.leaf("TextureCoordinate", point=", ".join(f"{u:.4f} {v:.4f}" for u, v in sh["VT"]))
        x.close("IndexedFaceSet")
        x.close("Shape")


def mh_skin_for(spec, dancer_key, loa, tex_dir, outfit=None):
    """MakeHuman body for a dancer: (centres, skin) with weights folded to the LOA."""
    from .mh import build
    d = DANCERS[dancer_key]
    sk = build(spec, outfit or dancer_key, d.height, tex_dir)
    alljoints = {j["name"]: j for j in spec["joints"]}
    keep = {j["name"] for j in spec["joints"] if j["loa"] <= loa}
    folded = {}
    for jn, lst in sk["joint_weights"].items():
        t = jn
        while t is not None and t not in keep:
            t = alljoints[t]["parent"]
        acc = folded.setdefault(t, {})
        for i, w in lst:
            acc[i] = acc.get(i, 0.0) + w
    sk["joint_weights_loa"] = {j: sorted(dd.items()) for j, dd in folded.items()}
    return sk["centres"], sk


def document(body: str, title: str, x3d_version="4.0", description="", extra_meta=None) -> str:
    comps = "<component name='HAnim' level='3'/>" if x3d_version == "4.1" else "<component name='HAnim' level='2'/>"
    if "<PhysicalMaterial" in body:
        # PhysicalMaterial is Shape level 2 and is not in the Immersive profile's node list
        # (X3DUOM 4.0; x3d_mcp validate_semantic 'profile-component'). X_ITE 16.8.1 loads it anyway.
        comps += "\n    <component name='Shape' level='2'/>"
    meta = [("title", title), ("description", description), ("creator", "x3d.dance"),
            ("generator", "x3d.dance hanim/humanoid.py"), ("license", "CC BY 4.0 (models); MIT (code)"),
            ("reference", "ISO/IEC 19774-1:2019 HAnim 2.0; X3D 4.0 clause 26"
                          + ("; X3D 4.1 CD HAnimPose (experimental)" if x3d_version == "4.1" else ""))]
    meta += list((extra_meta or {}).items())
    head = "\n".join(f"    <meta name={quoteattr(k)} content={quoteattr(str(v))}/>" for k, v in meta)
    return (f"<?xml version='1.0' encoding='UTF-8'?>\n"
            f"<!DOCTYPE X3D PUBLIC 'ISO//Web3D//DTD X3D {x3d_version}//EN' 'https://www.web3d.org/specifications/x3d-{x3d_version}.dtd'>\n"
            f"<X3D profile='Immersive' version='{x3d_version}' xmlns:xsd='http://www.w3.org/2001/XMLSchema-instance' "
            f"xsd:noNamespaceSchemaLocation='https://www.web3d.org/specifications/x3d-{x3d_version}.xsd'>\n"
            f"  <head>\n    {comps}\n{head}\n  </head>\n  <Scene>\n{body}\n  </Scene>\n</X3D>\n")


def skin_for(fig):
    """Build the smooth skin (LOA-4 weights folded onto the figure's LOA joints)."""
    from .skin import build_skin
    full = Figure(fig.spec, fig.dancer, 4)
    sk = build_skin(full)
    alljoints = {j["name"]: j for j in fig.spec["joints"]}
    folded = {}
    for jn, lst in sk["joint_weights"].items():
        t = jn
        while t is not None and t not in fig.J:
            t = alljoints[t]["parent"]
        acc = folded.setdefault(t, {})
        for i, w in lst:
            acc[i] = acc.get(i, 0.0) + w
    sk["joint_weights_loa"] = {j: sorted(d.items()) for j, d in folded.items()}
    return sk


def humanoid_scene(spec, dancer_key="ada", loa=4, x3d_version="4.0", poses=None, motions=None, body="mannequin",
                   tex_dir=None, tex_prefix="assets/mh/", outfit=None):
    if body == "mh":
        centres, skin = mh_skin_for(spec, dancer_key, loa, tex_dir or "out/assets/mh", outfit)
        skin["tex_prefix"] = tex_prefix
        fig = Figure(spec, DANCERS[dancer_key], loa, centres)
    else:
        fig = Figure(spec, DANCERS[dancer_key], loa)
        skin = skin_for(fig) if body == "skin" and loa >= 1 else None
    x = X(); x.depth = 2
    x.leaf("WorldInfo", title=f"{fig.dancer.name} LOA-{loa}", info=mfstring(["x3d.dance HAnim mannequin"]))
    x.leaf("NavigationInfo", type=mfstring(["EXAMINE", "ANY"]))
    x.leaf("Viewpoint", description="front", position=f([0, 1.0, 3.2]), centerOfRotation=f([0, 0.95, 0]))
    write_humanoid(x, fig, fig.dancer.name, x3d_version, poses=poses, motions=motions, skin=skin)
    return fig, document("\n".join(x.lines), f"{fig.dancer.name}_LOA{loa}.x3d", x3d_version,
                         f"{fig.dancer.name}, HAnim 2.0 LOA-{loa} mannequin, all spec joints/segments/sites for that LOA")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--loa", type=int, default=4)
    ap.add_argument("--dancer", default="ada", choices=sorted(DANCERS))
    ap.add_argument("--x3d", default="4.0", choices=["4.0", "4.1"])
    ap.add_argument("--body", default="mannequin", choices=["mannequin", "skin", "mh"])
    ap.add_argument("--outfit", help="with --body mh: another entry of hanim/mh.py OUTFITS, e.g. ada_bra or rex_bare")
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    out_dir = os.path.dirname(os.path.abspath(a.out))
    fig, xml = humanoid_scene(load_spec(), a.dancer, a.loa, a.x3d, body=a.body,
                              tex_dir=os.path.join(out_dir, "assets", "mh"), tex_prefix="assets/mh/", outfit=a.outfit)
    os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
    open(a.out, "w", encoding="utf-8").write(xml)
    print(f"{a.out}: {len(fig.joints)} joints, {len(fig.segments)} segments, {len(fig.sites)} sites")


if __name__ == "__main__":
    main()
