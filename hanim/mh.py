"""MakeHuman (CC0) bodies on HAnim skeletons.

Pipeline, per dancer:
  1. base mesh hm08 (base.obj) + macro targets (gender, age, muscle, weight,
     ethnic mix), all CC0 since Sept 2020;
  2. MakeHuman default rig joint positions (helper cubes) -> HAnim joint
     centres: rig-mapped joints take the rig's bone heads, the other HAnim
     joints are placed by a similarity transform between mapped anchors;
  3. proxies (clothes, hair, eyebrows, eyelashes, eyes) fitted with .mhclo
     barycentric+offset rules; body faces hidden under clothes are dropped;
  4. weights: the rig's artist-made weights (default_weights.mhw, CC0) mapped
     bone -> HAnim joint; proxy vertices interpolate their reference vertices;
  5. the mesh is posed from MakeHuman's A-pose to the HAnim rest pose (arms
     down) by linear-blend skinning, scaled to the dancer's height, feet on y=0.

Assets are read from MH_ROOT (makehuman/data) and MH_ASSETS (system assets).
"""
from __future__ import annotations

import json
import math
import os
import re
import shutil

import numpy as np

from . import refine

_TP = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "third_party")
MH_ROOT = os.environ.get("MH_ROOT", os.path.join(_TP, "makehuman", "makehuman", "data"))      # tools/fetch_mh_assets.sh
MH_ASSETS = os.environ.get("MH_ASSETS", os.path.join(_TP, "makehuman-core", "data"))

OUTFITS = {
    "ada": dict(refine="ada", gender="female", muscle=0.45, weight=0.35, ethnic=dict(african=0.5, caucasian=0.3, asian=0.2),
                skin=(0.62, 0.43, 0.32), proxies=["hair/ponytail01", "clothes/female_sportsuit01", "clothes/shoes01",
                                                   "eyebrows/eyebrow001", "eyelashes/eyelashes01"]),
    "rex": dict(refine="rex", gender="male", muscle=0.65, weight=0.2, ethnic=dict(caucasian=0.4, asian=0.35, african=0.25),
                skin=(0.80, 0.62, 0.50), proxies=["hair/short02", "clothes/male_casualsuit06", "clothes/shoes05",
                                                  "eyebrows/eyebrow001", "eyelashes/eyelashes01"]),
}

OUTFITS["ada_bra"] = {**OUTFITS["ada"], "bare": "female_sportsuit01", "bra": True, "skin_tex": "young_african_female"}
OUTFITS["rex_bare"] = {**OUTFITS["rex"], "bare": "male_casualsuit06", "skin_tex": "young_caucasian_male"}

# MakeHuman default rig bone -> HAnim joint (the joint that moves that bone's skin)
def bone_map():
    m = {"root": "sacroiliac", "spine05": "vl5", "spine04": "vl3", "spine03": "vl1", "spine02": "vt10",
         "spine01": "vt5", "neck01": "vc7", "neck02": "vc4", "neck03": "vc2", "head": "skullbase",
         "jaw": "temporomandibular"}
    for S, s in (("L", "l"), ("R", "r")):
        m.update({f"eye.{S}": f"{s}_eyeball_joint", f"breast.{S}": "vt5", f"clavicle.{S}": f"{s}_sternoclavicular",
                  f"shoulder01.{S}": f"{s}_acromioclavicular", f"upperarm01.{S}": f"{s}_shoulder",
                  f"upperarm02.{S}": f"{s}_shoulder", f"lowerarm01.{S}": f"{s}_elbow", f"lowerarm02.{S}": f"{s}_elbow",
                  f"wrist.{S}": f"{s}_radiocarpal", f"pelvis.{S}": "sacroiliac", f"upperleg01.{S}": f"{s}_hip",
                  f"upperleg02.{S}": f"{s}_hip", f"lowerleg01.{S}": f"{s}_knee", f"lowerleg02.{S}": f"{s}_knee",
                  f"foot.{S}": f"{s}_talocrural"})
        for i in range(1, 5):
            m[f"metacarpal{i}.{S}"] = f"{s}_carpometacarpal_{i + 1}"
        m[f"finger1-1.{S}"] = f"{s}_carpometacarpal_1"
        m[f"finger1-2.{S}"] = f"{s}_metacarpophalangeal_1"
        m[f"finger1-3.{S}"] = f"{s}_carpal_interphalangeal_1"
        for n in range(2, 6):
            m[f"finger{n}-1.{S}"] = f"{s}_metacarpophalangeal_{n}"
            m[f"finger{n}-2.{S}"] = f"{s}_carpal_proximal_interphalangeal_{n}"
            m[f"finger{n}-3.{S}"] = f"{s}_carpal_distal_interphalangeal_{n}"
        m[f"toe1-1.{S}"] = f"{s}_metatarsophalangeal_1"
        m[f"toe1-2.{S}"] = f"{s}_tarsal_interphalangeal_1"
        for n in range(2, 6):
            m[f"toe{n}-1.{S}"] = f"{s}_metatarsophalangeal_{n}"
            m[f"toe{n}-2.{S}"] = f"{s}_tarsal_proximal_interphalangeal_{n}"
            m[f"toe{n}-3.{S}"] = f"{s}_tarsal_distal_interphalangeal_{n}"
    return m


# ------------------------------------------------------------------- io --
def load_obj(path):
    V, VT, faces, group = [], [], {}, "default"
    for line in open(path, encoding="utf-8", errors="ignore"):
        if line.startswith("v "):
            V.append([float(x) for x in line.split()[1:4]])
        elif line.startswith("vt "):
            VT.append([float(x) for x in line.split()[1:3]])
        elif line.startswith("g "):
            group = line.split()[1] if len(line.split()) > 1 else "default"
        elif line.startswith("f "):
            vs, ts = [], []
            for tok in line.split()[1:]:
                p = tok.split("/")
                vs.append(int(p[0]) - 1)
                ts.append(int(p[1]) - 1 if len(p) > 1 and p[1] else -1)
            faces.setdefault(group, []).append((vs, ts))
    return np.array(V), np.array(VT) if VT else np.zeros((0, 2)), faces


def load_target(path):
    idx, d = [], []
    for line in open(path):
        if line.startswith("#") or not line.strip():
            continue
        p = line.split()
        idx.append(int(p[0])); d.append([float(x) for x in p[1:4]])
    return np.array(idx, dtype=np.int64), np.array(d).reshape(-1, 3)


def parse_ranges(tokens):
    out, i = [], 0
    while i < len(tokens):
        if i + 2 < len(tokens) and tokens[i + 1] == "-":
            out += list(range(int(tokens[i]), int(tokens[i + 2]) + 1)); i += 3
        else:
            out.append(int(tokens[i])); i += 1
    return out


def load_mhclo(path):
    hdr, refs, delete, mode = {}, [], [], None
    for line in open(path, encoding="utf-8", errors="ignore"):
        if line.startswith("#") or not line.strip():
            continue
        t = line.split()
        if t[0] == "verts":
            mode = "verts"; continue
        if t[0] == "delete_verts":
            mode = "delete"; continue
        if mode == "verts":
            if len(t) >= 9 and re.match(r"^-?\d", t[0]):
                refs.append(([int(t[0]), int(t[1]), int(t[2])], [float(t[3]), float(t[4]), float(t[5])], [float(t[6]), float(t[7]), float(t[8])]))
            elif len(t) == 1 and t[0].isdigit():
                refs.append(([int(t[0]), int(t[0]), int(t[0])], [1.0, 0, 0], [0, 0, 0]))
            else:  # header lines may sit inside the verts block (e.g. material)
                hdr.setdefault(t[0], t[1:])
        elif mode == "delete":
            if re.match(r"^\d", t[0]):
                delete += parse_ranges(t)
            else:
                mode = None
                hdr.setdefault(t[0], t[1:])
        else:
            hdr[t[0]] = t[1:]
    return hdr, refs, delete


# ---------------------------------------------------------------- build --
def macro_mesh(V0, o):
    """Apply MakeHuman macro targets (young adult; muscle/weight/ethnic mix)."""
    md = os.path.join(MH_ROOT, "targets", "macrodetails")
    V = V0.copy()
    g = o["gender"]
    mus = {"averagemuscle": 1 - o["muscle"], "maxmuscle": o["muscle"]}
    wt = {"averageweight": 1 - o["weight"], "minweight": o["weight"]}
    for mk, mw in mus.items():
        for wk, ww in wt.items():
            f = os.path.join(md, f"universal-{g}-young-{mk}-{wk}.target")
            i, d = load_target(f)
            V[i] += d * (mw * ww)
    for eth, w in o["ethnic"].items():
        i, d = load_target(os.path.join(md, f"{eth}-{g}-young.target"))
        V[i] += d * w
    return V


def rig_positions(V, skel):
    J = {name: V[np.array(idx)].mean(0) for name, idx in skel["joints"].items()}
    return {b: (J[d["head"]], J[d["tail"]]) for b, d in skel["bones"].items()}


def fit_centres(spec, bones, bmap):
    """HAnim centres: mapped joints at rig bone heads; the rest by a similarity
    transform between the nearest mapped ancestor and descendant (spec→fit)."""
    sj = {j["name"]: np.array(j["center"], dtype=float) for j in spec["joints"]}
    parent = {j["name"]: j["parent"] for j in spec["joints"]}
    kids = {}
    for n, p in parent.items():
        kids.setdefault(p, []).append(n)
    fit = {}
    for b, hj in bmap.items():
        if b in bones and hj not in fit:
            fit[hj] = bones[b][0]
    # humanoid_root at the rig root; sacroiliac sits a little above it
    root_head = bones["root"][0]
    fit["humanoid_root"] = root_head
    fit["sacroiliac"] = root_head + (sj["sacroiliac"] - sj["humanoid_root"]) * 0.5
    scale = np.linalg.norm(bones["head"][0] - bones["root"][0]) / np.linalg.norm(sj["skullbase"] - sj["humanoid_root"])

    def mapped_desc(n):
        st = list(kids.get(n, []))
        while st:
            c = st.pop(0)
            if c in fit:
                return c
            st += kids.get(c, [])
        return None

    for j in spec["joints"]:  # depth-first order: ancestors placed first
        n = j["name"]
        if n in fit:
            continue
        a = parent[n]
        while a not in fit:
            a = parent[a]
        d = mapped_desc(n)
        if d is not None:
            sa, sd, fa, fd = sj[a], sj[d], fit[a], fit[d]
            v0, v1 = sd - sa, fd - fa
            s = np.linalg.norm(v1) / max(np.linalg.norm(v0), 1e-9)
            R = rot_between(v0, v1)
            fit[n] = fa + s * (R @ (sj[n] - sa))
        else:
            fit[n] = fit[a] + (sj[n] - sj[a]) * scale
    return fit


def rot_between(a, b):
    a = a / np.linalg.norm(a); b = b / np.linalg.norm(b)
    v = np.cross(a, b); c = float(a @ b)
    if np.linalg.norm(v) < 1e-9:
        return np.eye(3) if c > 0 else -np.eye(3)
    K = np.array([[0, -v[2], v[1]], [v[2], 0, -v[0]], [-v[1], v[0], 0]])
    return np.eye(3) + K + K @ K * (1 / (1 + c))


def build(spec, dancer_key, height, asset_out=None):
    o = OUTFITS[dancer_key]
    V0, VT0, groups = load_obj(os.path.join(MH_ROOT, "3dobjs", "base.obj"))
    V = macro_mesh(V0, o); Vm = V.copy()  # the skeleton is fitted to the unshaped body, so motion clips keep their joints
    V = refine.shape(V, o.get("refine"), load_target, MH_ROOT)
    skel = json.load(open(os.path.join(MH_ROOT, "rigs", "default.mhskel")))
    wts = json.load(open(os.path.join(MH_ROOT, "rigs", "default_weights.mhw")))["weights"]
    bones = rig_positions(Vm, skel)
    bmap = bone_map()
    centres = fit_centres(spec, bones, bmap)
    hj = [j["name"] for j in spec["joints"]]
    hidx = {n: i for i, n in enumerate(hj)}
    # base-vertex weights over HAnim joints (sparse dict per vertex)
    BW = [dict() for _ in range(len(V))]
    for b, lst in wts.items():
        j = bmap.get(b, "skullbase" if not b.endswith((".L", ".R")) or b.startswith(("levator", "oris", "orbicularis", "risorius", "special", "temporalis", "tongue", "oculi")) else None)
        if b.startswith(("levator", "oris", "orbicularis", "risorius", "special", "temporalis", "tongue", "oculi")):
            j = "temporomandibular" if b.startswith(("oris", "tongue", "levator06", "risorius")) else "skullbase"
        if j is None:
            continue
        for vi, w in lst:
            BW[vi][j] = BW[vi].get(j, 0.0) + w

    # ---- meshes: body (minus faces under clothes) + proxies ----
    deleted = set()
    proxies = []
    for p in o["proxies"]:
        d = os.path.join(MH_ASSETS, p)
        name = os.path.basename(p)
        hdr, refs, dele = load_mhclo(os.path.join(d, f"{name}.mhclo"))
        deleted |= set(dele)
        PV, PVT, pf = load_obj(os.path.join(d, hdr.get("obj_file", [f"{name}.obj"])[0]))
        sc = np.ones(3)
        for ax, key in enumerate(("x_scale", "y_scale", "z_scale")):
            if key in hdr:
                a, b, den = int(hdr[key][0]), int(hdr[key][1]), float(hdr[key][2])
                sc[ax] = abs(V[a][ax] - V[b][ax]) / den
        P = np.zeros((len(refs), 3)); PW = []
        for k, (vi, w, off) in enumerate(refs):
            P[k] = w[0] * V[vi[0]] + w[1] * V[vi[1]] + w[2] * V[vi[2]] + np.array(off) * sc
            acc = {}
            for v_, w_ in zip(vi, w):
                if w_ <= 0:
                    continue
                for jn, jw in BW[v_].items():
                    acc[jn] = acc.get(jn, 0.0) + jw * w_
            PW.append(acc)
        faces = [f for g in pf.values() for f in g]
        if "refine" in o and name == refine.REFINE[o["refine"]]["garment"]:
            fs = [f for f, _ in faces]; part = refine._charts(fs, fs, len(P))
            y = {k: np.mean([P[f][:, 1].mean() for f, q in zip(fs, part) if q == k]) for k in set(part.tolist())}
            low, high = min(y, key=y.get), max(y, key=y.get); on = lambda c: P[sorted({v for f, q in zip(fs, part) if q == c for v in f})]
            if o.get("bare") or o["gender"] == "female":  # the waist shows
                refine.waistband(P, PW, sorted({v for f, q in zip(fs, part) if q == low for v in f}), V, BW)
                show, hide = refine.reclaim(V, on(low), None if o.get("bare") else on(high)); deleted = deleted - show | hide
            else:
                refine.untuck(P, sorted({v for f, q in zip(fs, part) if q == low for v in f}), on(high))
            if not o.get("bare") and o["gender"] == "female":  # the stock list leaves two islands of skin on the chest that would show through a closer fit
                deleted |= set(np.where((V[:, 2] > 0.5) & (V[:, 1] > 3.15) & (V[:, 1] < 4.2) & (np.abs(V[:, 0]) > 0.35) & (np.abs(V[:, 0]) < 1.5))[0].tolist())
            if o.get("bare"):  # top off: keep only the trousers of the suit
                faces = [f for f, q in zip(faces, part) if q == low]
                keep = sorted({v for f, _ in faces for v in f}); at = {v: i for i, v in enumerate(keep)}
                P, PW, faces = P[keep], [PW[v] for v in keep], [([at[v] for v in f], t) for f, t in faces]
        kind = p.split("/")[0]
        proxies.append(dict(name=name, kind=kind, V=P, W=PW, VT=PVT, faces=faces, dir=d))
    if o.get("bra"):  # a sports bra grown from the skin; the skin it covers is removed
        top, cover, V = refine.bra(V, groups["body"], BW)
        proxies.append(top); deleted |= cover
    body_faces = [f for f in groups.get("body", []) if not any(v in deleted for v in f[0])]
    used = sorted({v for f, _ in body_faces for v in f})
    remap = {v: i for i, v in enumerate(used)}
    meshes = [dict(name="body", kind="body", V=V[used], W=[BW[v] for v in used], VT=VT0, bare=bool(o.get("bare")) and not o.get("bra"),
                   faces=[([remap[v] for v in f], t) for f, t in body_faces], dir=os.path.join(MH_ASSETS, "skins", o["skin_tex"]) if o.get("skin_tex") else None)]
    meshes += proxies
    # eyes (low-poly proxy from the core data)
    ed = os.path.join(MH_ROOT, "eyes", "low-poly")
    if os.path.exists(os.path.join(ed, "low-poly.mhclo")):
        hdr, refs, _ = load_mhclo(os.path.join(ed, "low-poly.mhclo"))
        EV, EVT, ef = load_obj(os.path.join(ed, "low-poly.obj"))
        P = np.array([w[0] * V[vi[0]] + w[1] * V[vi[1]] + w[2] * V[vi[2]] + np.array(off) * 0 for vi, w, off in refs])
        EW = [{("l_eyeball_joint" if P[k][0] > 0 else "r_eyeball_joint"): 1.0} for k in range(len(P))]
        meshes.append(dict(name="eyes", kind="eyes", V=P, W=EW, VT=EVT, faces=[f for g in ef.values() for f in g], dir=ed))

    refine.refine(meshes, o.get("refine"))  # loops around the pecs, breasts and glutes; soft-tissue masks

    # ---- pose: MakeHuman A-pose -> HAnim rest (arms down, legs under the hips) by LBS ----
    R_of = {}
    for s in "lr":
        S = centres[f"{s}_shoulder"]; Wr = centres[f"{s}_radiocarpal"]
        R = rot_between(Wr - S, np.array([0.13 if s == "l" else -0.13, -1.0, -0.02]))  # hands clear of the thighs
        for n in subtree(spec, f"{s}_shoulder"):
            R_of[n] = (R, S)
        # legs: MakeHuman stands with the feet ~35-40 cm apart (ankles 6 deg out from the
        # hips), too wide for the hips to travel over a foot when the other one steps
        # (DM15, balance witness). Bring each ankle under its hip, 3.5% outward.
        H = centres[f"{s}_hip"]; A = centres[f"{s}_talocrural"]; d = A - H
        R = rot_between(d, np.array([(0.035 if s == "l" else -0.035) * abs(d[1]), d[1], d[2]]))
        for n in subtree(spec, f"{s}_hip"):
            R_of[n] = (R, H)
    def pose_pt(p, n):
        if n in R_of:
            R, S = R_of[n]
            return R @ (p - S) + S
        return p
    for m in meshes:
        out = np.zeros_like(m["V"])
        for i, (p, w) in enumerate(zip(m["V"], m["W"])):
            tot = sum(w.values()) or 1.0
            if not w:
                out[i] = p; continue
            acc = np.zeros(3)
            for jn, jw in w.items():
                acc += jw / tot * pose_pt(p, jn)
            out[i] = acc
        m["V"] = out
    centres = {n: pose_pt(c, n) for n, c in centres.items()}

    # ---- units: decimetres -> metres; height; feet on the floor ----
    allV = np.vstack([m["V"] for m in meshes if m["kind"] in ("body",)])
    top, bottom = allV[:, 1].max(), min(m["V"][:, 1].min() for m in meshes if m["kind"] in ("body", "clothes"))
    k = height / (top - bottom)
    shift = np.array([0.0, -bottom, 0.0])
    for m in meshes:
        m["V"] = (m["V"] + shift) * k
    centres = {n: ((c + shift) * k).round(4).tolist() for n, c in centres.items()}

    # ---- weights: top 4, normalised, as joint -> [(global index, w)] ----
    coords, normals, shapes, jw = [], [], [], {}
    base, soft = 0, {}
    for m in meshes:
        n = len(m["V"])
        for region, mask in m.get("soft", {}).items():
            soft[region] = [(base + i, round(w, 4)) for i, w in sorted(mask.items())]
        for i, w in enumerate(m["W"]):
            items = sorted(w.items(), key=lambda x: -x[1])[:4] or [("skullbase", 1.0)]
            t = sum(x for _, x in items)
            for jn, x in items:
                jw.setdefault(jn, []).append((base + i, x / t))
        tris = []
        for f, _ in m["faces"]:
            for a in range(1, len(f) - 1):
                tris.append((f[0], f[a], f[a + 1]))
        coords.append(m["V"]); normals.append(vertex_normals(m["V"], np.array(tris)))
        tex = None
        if m["dir"] and asset_out:
            tex = copy_texture(m, asset_out, dancer_key)
        shapes.append(dict(name=m["name"], kind=m["kind"], base=base, dir=m["dir"],
                           faces=[[base + v for v in f] for f, _ in m["faces"]],
                           tfaces=[t for _, t in m["faces"]] if m["VT"] is not None and len(m["VT"]) else None,
                           VT=m["VT"], texture=tex))
        base += n
    return {"coords": np.vstack(coords), "normals": np.vstack(normals), "shapes": shapes, "joint_weights": jw,
            "centres": centres, "soft": soft, "skin_color": o["skin"], "outfit": o["proxies"]}


def subtree(spec, root):
    kids = {}
    for j in spec["joints"]:
        kids.setdefault(j["parent"], []).append(j["name"])
    out, st = [], [root]
    while st:
        n = st.pop(); out.append(n); st += kids.get(n, [])
    return out


def vertex_normals(V, F):
    n = np.zeros_like(V)
    if len(F):
        fn = np.cross(V[F[:, 1]] - V[F[:, 0]], V[F[:, 2]] - V[F[:, 0]])
        for i in range(3):
            np.add.at(n, F[:, i], fn)
    L = np.linalg.norm(n, axis=1, keepdims=True)
    n = np.where(L > 1e-12, n / np.maximum(L, 1e-12), np.array([0, 0, 1.0]))
    return n


def copy_texture(m, out_dir, key):
    """Diffuse texture, downsized to 1024; JPEG unless it needs alpha."""
    from PIL import Image
    d = m["dir"]
    cands = [f for f in os.listdir(d) if f.endswith((".png", ".jpg")) and ("diffuse" in f or "texture" in f or f.startswith(("brown", "eyebrow", "eyelash")))]
    if not cands and m["kind"] == "eyes":
        md = os.path.join(d, "..", "materials")
        cands = [os.path.join("..", "materials", f) for f in os.listdir(md) if f.endswith("eye.png")]
    if not cands:
        return None
    src = os.path.join(d, sorted(cands)[0])
    im = Image.open(src)
    alpha = m["kind"] in ("hair", "eyebrows", "eyelashes")
    im = im.convert("RGBA" if alpha else "RGB")
    im.thumbnail((1024, 1024))
    os.makedirs(out_dir, exist_ok=True)
    name = f"{m['name'] if m['kind'] != 'body' else os.path.basename(d)}.{'png' if alpha else 'jpg'}"
    dst = os.path.join(out_dir, name)
    if not os.path.exists(dst):
        im.save(dst, quality=88) if not alpha else im.save(dst, optimize=True)
    return {"file": name, "alpha": alpha}
