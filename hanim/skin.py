"""Smooth skinned HAnim bodies.

The body is an implicit surface (smooth union of tapered capsules along the
bones plus pelvis/abdomen/chest/head volumes), meshed with marching cubes,
decimated, and bound to the LOA-4 joints with up to four weights per vertex.

HAnim's default pose has the arms hanging against the torso; a surface built
there would web arms to ribs. So the body is built in an A-pose (shoulders out
35°), weighted there, and then un-posed to the HAnim rest pose by inverse
linear-blend skinning. Hands are meshed separately at a finer voxel size so the
fingers stay apart; the two meshes are concatenated (one skinCoord).
"""
from __future__ import annotations

import math

import numpy as np

try:
    from skimage.measure import marching_cubes
except Exception:  # pragma: no cover
    marching_cubes = None
try:
    import fast_simplification
except Exception:  # pragma: no cover
    fast_simplification = None

from .humanoid import Figure, radius_for

A_POSE_DEG = 35.0


# ------------------------------------------------------------------ SDFs --
def sd_round_cone(p, a, b, r1, r2):
    """iq's exact round cone, vectorised. p: (N,3)."""
    ba = b - a
    l2 = float(ba @ ba)
    rr = r1 - r2
    a2 = l2 - rr * rr
    il2 = 1.0 / max(l2, 1e-12)
    pa = p - a
    y = pa @ ba
    z = y - l2
    q = pa * l2 - np.outer(y, ba)
    x2 = np.einsum("ij,ij->i", q, q)
    y2 = y * y * l2
    z2 = z * z * l2
    k = np.sign(rr) * rr * rr * x2
    out = (np.sqrt(np.maximum(x2 * a2 * il2, 0)) + y * rr) * il2 - r1
    c1 = np.sign(z) * a2 * z2 > k
    c2 = np.sign(y) * a2 * y2 < k
    out = np.where(c2, np.sqrt(x2 + y2) * il2 - r1, out)
    out = np.where(c1, np.sqrt(x2 + z2) * il2 - r2, out)
    return out


def sd_ellipsoid(p, c, r, R=None):
    q = (p - c) if R is None else (p - c) @ R
    q = q / r
    k0 = np.linalg.norm(q, axis=1)
    k1 = np.linalg.norm(q / r, axis=1)
    return k0 * (k0 - 1.0) / np.maximum(k1, 1e-9)


def smin(a, b, k):
    if k <= 0:
        return np.minimum(a, b)
    h = np.maximum(k - np.abs(a - b), 0.0) / k
    return np.minimum(a, b) - h * h * k * 0.25


# ------------------------------------------------------------- the figure --
class Body:
    def __init__(self, fig: Figure):
        self.fig = fig
        self.k = fig._k
        self.seg_of = {s["joint"]: s["name"] for s in fig.spec["segments"]}
        # A-pose: rotate each arm subtree about its shoulder
        self.apose = {}
        for side, sgn in (("l", 1), ("r", -1)):
            c = np.array(fig.J[f"{side}_shoulder"]["center"])
            a = math.radians(A_POSE_DEG) * sgn
            R = np.array([[math.cos(a), -math.sin(a), 0], [math.sin(a), math.cos(a), 0], [0, 0, 1]])
            for n in self.subtree(f"{side}_shoulder"):
                self.apose[n] = (R, c)
        self.P = {n: self.pose_pt(np.array(j["center"]), n) for n, j in fig.J.items()}
        self.shape = {"ada": dict(chest=0.84, waist=0.126, pelvis=0.072, hair="bob"),
                      "rex": dict(chest=1.06, waist=0.172, pelvis=0.03, hair="crop")}.get(fig.dancer.key, dict(chest=0.9, waist=0.135, pelvis=0.06, hair="crop"))

    def subtree(self, root):
        out, st = [], [root]
        while st:
            n = st.pop(); out.append(n); st += self.fig.kids.get(n, [])
        return out

    def pose_pt(self, p, joint):
        if joint in self.apose:
            R, c = self.apose[joint]
            return R @ (p - c) + c
        return p

    def M(self, joint):
        """A-pose transform of a joint as (R, t): x -> R x + t."""
        if joint in self.apose:
            R, c = self.apose[joint]
            return R, c - R @ c
        return np.eye(3), np.zeros(3)

    # bones: (owner joint, a, b, ra, rb, k, part)
    def bones(self, hands: bool):
        fig, P, k = self.fig, self.P, self.k
        out = []
        for j in fig.joints:
            n = j["name"]
            in_hand = any(s in n for s in ("carpal", "metacarpal", "trapez", "capitate", "hamate")) and n != "l_radiocarpal" and n != "r_radiocarpal"
            if hands != in_hand and not (hands and n.endswith("_radiocarpal")):
                continue
            seg = self.seg_of.get(n, "")
            for c in fig.kids.get(n, []):
                if hands and n.endswith("_radiocarpal") and "midcarpal" not in c and "carpometacarpal" not in c:
                    continue
                if not hands and ("midcarpal" in c or "carpometacarpal" in c):
                    continue
                cseg = self.seg_of.get(c, seg)
                ra, rb = radius_for(seg) * k, radius_for(cseg) * k
                part = "skin"
                if any(t in seg for t in ("thigh", "calf", "pelvis", "sacrum")):
                    part = "pants"
                if n.startswith(("v", "l_sterno", "r_sterno", "l_acro", "r_acro")) or seg.startswith(("t", "l")) and seg[1:].isdigit():
                    part = "top"
                if any(t in seg for t in ("talus", "navicular", "cuboid", "calcaneus", "cuneiform", "metatarsal", "tarsal")):
                    part = "shoes"
                if seg.endswith("upperarm"):
                    part = "top"
                spine = n.startswith(("vl", "vt", "vc", "sacroiliac", "humanoid_root"))
                if spine:
                    ra = rb = (0.04 if n.startswith("vc") or n == "skullbase" else 0.055) * k
                elif not hands:
                    ra, rb = ra * 1.12, rb * 1.12
                if "eye" in n or "eyelid" in n or "eyebrow" in n or n == "temporomandibular":
                    continue
                if hands:
                    ra, rb = max(0.0088, ra * 0.95), max(0.0082, rb * 0.95)
                    if "carpometacarpal" in c or "midcarpal" in c:
                        ra, rb = 0.02 * k, 0.017 * k
                kk = 0.002 if hands else (0.035 if spine else 0.012)
                out.append((n, P[n], P[c], ra, rb, kk, part))
            if not fig.kids.get(n) and not hands and n.endswith(("_tarsal_distal_interphalangeal_2",)):
                pass
        return out

    def volumes(self, hands=False):
        """(owner joint, centre, radii, k, part, R) in A-pose space."""
        P, k, sh = self.P, self.k, self.shape
        if hands:
            out = []
            for side in "lr":
                rc, m3 = P[f"{side}_radiocarpal"], P.get(f"{side}_metacarpophalangeal_3", P[f"{side}_radiocarpal"])
                R, _ = self.M(f"{side}_radiocarpal")
                L = np.linalg.norm(m3 - rc)
                out.append((f"{side}_radiocarpal", rc + (m3 - rc) * 0.55, np.array([0.016 * k, L * 0.58 + 0.006, 0.042 * k]), 0.008, "skin", R))
            return out
        hips = (P["l_hip"] + P["r_hip"]) / 2
        half = abs(P["l_hip"][0] - P["r_hip"][0]) / 2
        sw = abs(P["l_acromioclavicular"][0] - P["r_acromioclavicular"][0]) / 2
        chest_c = (P["vt9"] + P["vt3"]) / 2
        I = None
        vols = [
            ("sacroiliac", hips + np.array([0, 0.03 * k, -0.025 * k]), np.array([half + sh["pelvis"] * k, 0.11 * k, 0.098 * k]), 0.04, "pants", I),
            ("vl3", P["vl3"] + np.array([0, 0.01 * k, 0.07 * k]), np.array([sh["waist"] * k, 0.13 * k, 0.098 * k]), 0.07, "top", I),
            ("vt6", chest_c + np.array([0, 0.0, 0.085 * k]), np.array([sw * sh["chest"], 0.16 * k, 0.112 * k]), 0.05, "top", I),
            ("vt1", (P["l_acromioclavicular"] + P["r_acromioclavicular"]) / 2 + np.array([0, -0.035 * k, 0.03 * k]),
             np.array([sw * 0.86, 0.06 * k, 0.075 * k]), 0.04, "top", I),
            ("skullbase", P["skullbase"] + np.array([0, 0.105 * k, 0.012 * k]), np.array([0.078, 0.1, 0.098]) * k, 0.03, "skin", I),
            ("skullbase", P["skullbase"] + np.array([0, 0.05 * k, 0.04 * k]), np.array([0.046, 0.042, 0.052]) * k, 0.025, "skin", I),
            ("skullbase", P["skullbase"] + np.array([0, 0.085 * k, 0.11 * k]), np.array([0.012, 0.022, 0.02]) * k, 0.012, "skin", I),
        ]
        if sh["hair"] == "bob":
            vols.append(("skullbase", P["skullbase"] + np.array([0, 0.115 * k, -0.012 * k]), np.array([0.088, 0.1, 0.1]) * k, 0.02, "hair", I))
            vols.append(("skullbase", P["skullbase"] + np.array([0, 0.03 * k, -0.06 * k]), np.array([0.075, 0.06, 0.05]) * k, 0.03, "hair", I))
        else:
            vols.append(("skullbase", P["skullbase"] + np.array([0, 0.135 * k, -0.01 * k]), np.array([0.082, 0.08, 0.094]) * k, 0.015, "hair", I))
        for side in "lr":
            R, _ = self.M(f"{side}_shoulder")
            sgn = 1 if side == "l" else -1
            vols.append((f"{side}_shoulder", P[f"{side}_shoulder"] + R @ np.array([sgn * 0.008, -0.03, 0]) * k, np.array([0.05, 0.068, 0.055]) * k, 0.03, "top", R))  # deltoid
            a, t = P[f"{side}_talocrural"], P[f"{side}_tarsal_distal_interphalangeal_2"]
            c = (a + t) / 2 + np.array([0, -0.025 * k, -0.01 * k])
            vols.append((f"{side}_talocrural", c, np.array([0.045 * k, 0.035 * k, abs(t[2] - a[2]) / 2 + 0.05 * k]), 0.02, "shoes", I))
        return vols

    # ---------------------------------------------------------- meshing --
    def field(self, prims, lo, hi, h):
        nx, ny, nz = (np.ceil((hi - lo) / h).astype(int) + 1)
        F = np.full((nx, ny, nz), 1.0, dtype=np.float32)
        for pr in prims:
            kind = pr[0]
            if kind == "cone":
                _, a, b, ra, rb, kk = pr
                plo = np.minimum(a, b) - max(ra, rb) - kk - 2 * h
                phi = np.maximum(a, b) + max(ra, rb) + kk + 2 * h
            else:
                _, c, r, kk, R = pr
                ext = np.max(r)
                plo, phi = c - ext - kk - 2 * h, c + ext + kk + 2 * h
            i0 = np.clip(np.floor((plo - lo) / h).astype(int), 0, [nx - 1, ny - 1, nz - 1])
            i1 = np.clip(np.ceil((phi - lo) / h).astype(int) + 1, 1, [nx, ny, nz])
            if np.any(i1 <= i0):
                continue
            gx, gy, gz = (lo[d] + h * np.arange(i0[d], i1[d]) for d in range(3))
            G = np.stack(np.meshgrid(gx, gy, gz, indexing="ij"), -1).reshape(-1, 3)
            v = sd_round_cone(G, a, b, ra, rb) if kind == "cone" else sd_ellipsoid(G, c, r, R)
            sub = F[i0[0]:i1[0], i0[1]:i1[1], i0[2]:i1[2]]
            F[i0[0]:i1[0], i0[1]:i1[1], i0[2]:i1[2]] = smin(sub, v.reshape(sub.shape).astype(np.float32), kk)
        V, Fc, _, _ = marching_cubes(F, 0.0, spacing=(h, h, h))
        return V + lo, Fc[:, ::-1].astype(np.int64)  # outward winding

    def mesh(self, hands: bool, h: float, target_faces: int):
        bones = self.bones(hands)
        prims = [("cone", a, b, ra, rb, kk) for (_, a, b, ra, rb, kk, _) in bones]
        prims += [("ell", c, r, kk, R) for (_, c, r, kk, _, R) in self.volumes(hands)]
        pts = np.array([p for pr in prims for p in ((pr[1], pr[2]) if pr[0] == "cone" else (pr[1],))])
        lo, hi = pts.min(0) - 0.14 * self.k, pts.max(0) + 0.14 * self.k
        if hands:
            lo, hi = pts.min(0) - 0.03, pts.max(0) + 0.03
        V, F = self.field(prims, lo, hi, h)
        if fast_simplification is not None and len(F) > target_faces:
            V, F = fast_simplification.simplify(V.astype(np.float32), F.astype(np.int32), 1 - target_faces / len(F))
        return np.asarray(V, dtype=np.float64), np.asarray(F, dtype=np.int64), bones

    # ---------------------------------------------------------- weights --
    def weights(self, V, bones, hands: bool, sigma=0.012):
        fig = self.fig
        owners = sorted({b[0] for b in bones})
        D = np.full((len(V), len(bones)), np.inf)
        for i, (_, a, b, ra, rb, kk, _) in enumerate(bones):
            D[:, i] = sd_round_cone(V, a, b, ra, rb)
        # per joint: min over its bones
        J = np.full((len(V), len(owners)), np.inf)
        oi = {o: i for i, o in enumerate(owners)}
        for i, bn in enumerate(bones):
            J[:, oi[bn[0]]] = np.minimum(J[:, oi[bn[0]]], D[:, i])
        # volumes vote for their owner joint as primary; the generating primitive gives the colour part
        vols = self.volumes(hands)
        Sp = np.column_stack([D] + [sd_ellipsoid(V, c, r, R)[:, None] for (_, c, r, kk, _, R) in vols]) if vols else D
        prim_parts = [b[6] for b in bones] + [v[4] for v in vols]
        gen = Sp.argmin(1)
        for (owner, c, r, kk, _, R) in vols:
            if owner in oi:
                J[:, oi[owner]] = np.minimum(J[:, oi[owner]], sd_ellipsoid(V, c, r, R) + 0.004)
        prim = J.argmin(1)
        neigh = {}
        for o in owners:
            s = {o}
            p = fig.J[o]["parent"]
            if p in oi:
                s.add(p)
                gp = fig.J[p]["parent"] if p else None
            s.update(c for c in fig.kids.get(o, []) if c in oi)
            neigh[o] = [oi[x] for x in s]
        W = np.zeros((len(V), 4)); I = np.zeros((len(V), 4), dtype=np.int64)
        parts = []
        for v in range(len(V)):
            o = owners[prim[v]]
            cand = neigh[o]
            d = J[v, cand]
            w = np.exp(-(d - d.min()) / sigma)
            order = np.argsort(-w)[:4]
            w = w[order]; w /= w.sum()
            idx = [cand[i] for i in order]
            I[v, :len(idx)] = idx; W[v, :len(idx)] = w
            parts.append(prim_parts[gen[v]])
        return owners, I, W, parts

    def unpose(self, V, owners, I, W):
        """Inverse LBS from the A-pose back to the HAnim rest pose."""
        out = np.zeros_like(V)
        Ms = [self.M(o) for o in owners]
        for v in range(len(V)):
            acc = np.zeros(3)
            for k in range(4):
                w = W[v, k]
                if w <= 0:
                    continue
                R, t = Ms[I[v, k]]
                acc += w * (R.T @ (V[v] - t))
            out[v] = acc
        return out


def vertex_normals(V, F):
    n = np.zeros_like(V)
    fn = np.cross(V[F[:, 1]] - V[F[:, 0]], V[F[:, 2]] - V[F[:, 0]])
    for i in range(3):
        np.add.at(n, F[:, i], fn)
    L = np.linalg.norm(n, axis=1, keepdims=True)
    return n / np.maximum(L, 1e-12)


def build_skin(fig: Figure, body_h=0.0085, hand_h=0.0032, body_faces=26000, hand_faces=3200):
    """Returns dict(coords, normals, tris, colors, joint_weights{joint:[(i,w)]})."""
    if marching_cubes is None:
        raise RuntimeError("scikit-image is required for skinned bodies (pip install scikit-image fast-simplification)")
    B = Body(fig)
    d = fig.dancer
    palette = {"skin": d.skin, "pants": d.accent, "top": tuple(0.55 * c + 0.45 * 0.95 for c in d.joint) if d.key == "ada" else (0.92, 0.9, 0.86),
               "shoes": (0.12, 0.12, 0.14)}
    if d.key == "ada":
        palette["top"] = (0.16, 0.14, 0.2)
    palette["hair"] = (0.09, 0.06, 0.05) if d.key == "ada" else (0.05, 0.04, 0.04)
    Vs, Fs, Cs, JW = [], [], [], {}
    base = 0
    for hands, h, tf in ((False, body_h, body_faces), (True, hand_h, hand_faces * 2)):
        V, F, bones = B.mesh(hands, h, tf)
        owners, I, W, parts = B.weights(V, bones, hands)
        R = B.unpose(V, owners, I, W)
        if not hands:  # a straight hem: torso skin is pants below the waist line, top above
            waist = fig.J["vl5"]["center"][1] + 0.035 * fig._k
            core = ("humanoid_root", "sacroiliac", "vl", "vt", "l_hip", "r_hip")
            for v in range(len(V)):
                o = owners[I[v, 0]]
                if parts[v] in ("top", "pants") and o.startswith(core):
                    parts[v] = "pants" if R[v, 1] < waist else "top"
        for v in range(len(V)):
            for k in range(4):
                if W[v, k] > 1e-3:
                    JW.setdefault(owners[I[v, k]], []).append((base + v, float(W[v, k])))
        Vs.append(R); Fs.append(F + base); Cs += [palette.get(p, d.skin) for p in parts]
        base += len(V)
    V = np.vstack(Vs); F = np.vstack(Fs)
    # renormalise after the 1e-3 cut
    tot = np.zeros(len(V))
    for lst in JW.values():
        for i, w in lst:
            tot[i] += w
    JW = {j: [(i, w / tot[i]) for i, w in lst] for j, lst in JW.items()}
    return {"coords": V, "tris": F, "normals": vertex_normals(V, F), "colors": np.array(Cs), "joint_weights": JW}
