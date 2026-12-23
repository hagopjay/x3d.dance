"""Soft tissue for the x3d.dance bodies: the fem01 spring solver on Ada and Rex's HAnim skeletons.

    import jiggle
    body = jiggle.Body("cast/ada.npz")                  # rest skeleton, skin weights, soft regions
    Y = body.dance("clips/salsa_Ada.npz", bpm=125)      # {region: [frames, 3] metres}, one seamless loop
    jiggle.attach(ob, body)                             # Blender: adds the four jiggle bones and their weights
    jiggle.bake(ob, body, 1, 960)                       # Blender: keys them from whatever the armature is doing
    body.use(json.load(open("settings.json")))          # settings copied from the lab page; before dance or bake

Bit exact: from the clip to the slides, everything is + - * / and sqrt in a fixed order, so jiggle-lab/spring.mjs gives
the same bits.  `python3 jiggle.py settings.json CAST_DIR CLIPS_DIR` prints the fingerprint the lab shows.

Axes are X3D's: +Y up, facing +Z, metres.  Displacements are in the anchor joint's own axes.

A jiggle bone is one of the body's joints plus a small slide, and it takes its skin weight only from that same joint.
So with no slide the body is exactly the one without jiggle, whatever the pose.  A region skinned to several joints gets
a bone on each of them, and those slide together.

Each region has two masses.  The first carries the whole region.  The second hangs on the first and carries only the
round of it, so the crown swings further and quivers after a hit: that is the ripple, named after its region with _tip."""
import math
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import solver as S  # noqa: E402
from exactmath import atan2, cos, sin  # noqa: E402

REGIONS = ("breast_L", "breast_R", "glute_L", "glute_R")
TIPS = tuple(r + "_tip" for r in REGIONS); ALL = REGIONS + TIPS
MIRROR = {"breast_L": "breast_R", "breast_R": "breast_L", "glute_L": "glute_R", "glute_R": "glute_L"}
# Joints that give up skin weight, "S" standing for the side.  The first is the anchor: slides are in its axes.
CARRIERS = {"breast": ("vt5", "vt10", "vl1"), "glute": ("sacroiliac", "S_hip")}
# freq (side, out, up) Hz, zeta, beta, limit m, radius: how far the skin stands out past the region's centre m (for arms
# touching it), taut, and the ripple: its size, Hz and zeta.  Tuned by eye for clothed, athletic bodies.
_K = ("freq", "zeta", "beta", "limit", "radius", "taut", "ripple", "ripple_hz", "ripple_zeta")
FEEL = {
    "female": {"breast": dict(zip(_K, ((3.4, 4.0, 3.1), 0.15, 0.6, 0.046, 0.022, 1.5, 1.0, 6.0, 0.14))),
               "glute": dict(zip(_K, ((4.0, 4.6, 3.8), 0.18, 0.8, 0.036, 0.020, 1.0, 0.8, 6.5, 0.16)))},
    "male": {"breast": dict(zip(_K, ((7.0, 8.0, 7.0), 0.30, 0.5, 0.015, 0.008, 1.0, 0.0, 9.0, 0.25))),
             "glute": dict(zip(_K, ((5.8, 6.5, 5.8), 0.28, 0.8, 0.020, 0.020, 1.0, 0.0, 8.0, 0.22)))},
}
TIP_LIMIT = 0.014  # m
SUB = 6            # solver steps per 1/60 s
STOP = 3.0         # m/s the soft stop is built for: dancing, not being thrown down stairs
G = 9.81
WORLD = {"gravity": 1.0, "substeps": SUB, "method": "EXACT", "friction": 0.2, "couple": 0.6, "arms": True, "stop": STOP}


def _mm(A, B):         # matrix product written out: numpy's own may fuse operations, which changes the last bit
    return A[..., :, 0:1] * B[..., 0:1, :] + A[..., :, 1:2] * B[..., 1:2, :] + A[..., :, 2:3] * B[..., 2:3, :]
def _mv(A, v):
    return A[..., :, 0] * v[..., 0:1] + A[..., :, 1] * v[..., 1:2] + A[..., :, 2] * v[..., 2:3]
def _len(v):
    return np.sqrt(v[..., 0] * v[..., 0] + v[..., 1] * v[..., 1] + v[..., 2] * v[..., 2])


def _q2m(q):
    w, x, y, z = np.moveaxis(np.asarray(q, float), -1, 0)
    return np.stack([np.stack([1 - 2 * (y * y + z * z), 2 * (x * y - w * z), 2 * (x * z + w * y)], -1),
                     np.stack([2 * (x * y + w * z), 1 - 2 * (x * x + z * z), 2 * (y * z - w * x)], -1),
                     np.stack([2 * (x * z - w * y), 2 * (y * z + w * x), 1 - 2 * (x * x + y * y)], -1)], -2)


def _smooth(a, b, x):
    t = np.clip((x - a) / (b - a), 0, 1); return t * t * (3 - 2 * t)


class Body:
    def __init__(self, path, amount=1.0):
        """path: a cast file, or a dict of the same arrays.  amount: 1 is the default feel, 2 roughly doubles the travel."""
        z = path if isinstance(path, dict) else np.load(path); self.V = z["V"].astype(float); self.J, self.W = z["J"], z["W"].astype(float)
        self.names = [str(j) for j in z["joints"]]; self.at = {n: i for i, n in enumerate(self.names)}
        self.C, self.par, self.sex = z["centres"].astype(float), z["parents"], str(z["sex"])
        self.masks = self._bust(self._painted(z) or self._find(z))
        self.regions = {r: self._fit(r) for r in REGIONS}
        self.world = dict(WORLD)
        for r in REGIONS: self.set_feel(r, FEEL[self.sex][r.split("_")[0]], amount)

    @classmethod
    def from_object(cls, ob, sex, amount=1.0):
        """Read an armature (every bone along +Y, as person() makes) and its skinned meshes.  Masks come from vertex groups
        soft_breast_L, soft_breast_R, soft_glute_L, soft_glute_R."""
        self = cls.__new__(cls); bones = [b for b in ob.data.bones if not b.name.startswith("jiggle_")]
        self.names = [b.name for b in bones]; self.at = {n: i for i, n in enumerate(self.names)}; self.sex = sex
        self.C = np.array([X2B.T @ np.array(b.head_local) for b in bones]); self.par = np.array([self.at[b.parent.name] if b.parent else -1 for b in bones])
        V, J, W, M = [], [], [], []
        for o in (c for c in ob.children if c.type == "MESH" and any(m.type == "ARMATURE" for m in c.modifiers)):
            gn = {g.index: g.name for g in o.vertex_groups}; L = np.array(ob.matrix_world.inverted() @ o.matrix_world)
            for v in o.data.vertices:
                V.append(X2B.T @ (L[:3, :3] @ np.array(v.co) + L[:3, 3])); g = {gn[x.group]: x.weight for x in v.groups}
                for k in [k for k in g if k.startswith("jiggle_")]:      # already attached: that weight is its parent's
                    a = ob.data.bones[k].parent.name; g[a] = g.get(a, 0.0) + g.pop(k)
                own = sorted(((w, self.at[k]) for k, w in g.items() if k in self.at and w > 0), reverse=True)[:8]; own += [(0.0, 0)] * (8 - len(own))
                t = sum(w for w, _ in own) or 1.0; J.append([j for _, j in own]); W.append([w / t for w, _ in own])
                M.append([g.get("soft_" + r, 0.0) for r in REGIONS])
        self.V, self.J, self.W, M = np.array(V), np.array(J), np.array(W), np.array(M)
        if not (M.max(0) > 0.6).all(): raise ValueError("paint soft_breast_L/R and soft_glute_L/R on the visible meshes, or use Body(npz)")
        self.masks = self._bust({r: M[:, k] for k, r in enumerate(REGIONS)}); self.regions = {r: self._fit(r) for r in REGIONS}
        self.world = dict(WORLD)
        for r in REGIONS: self.set_feel(r, FEEL[sex][r.split("_")[0]], amount)
        return self

    @classmethod
    def from_lab(cls, path):
        """A body as the lab page loads it (export_lab.py): the same slides to the bit, without the cast file."""
        import json
        with open(path, "rb") as f: b = f.read()
        n = int.from_bytes(b[:4], "little"); h = json.loads(b[4:4 + n]); self = cls.__new__(cls)
        a = {k: np.frombuffer(b, "<" + t, size, 4 + n + at) for k, (t, at, size) in h["arrays"].items()}
        self.V = a["V"].reshape(-1, 3).astype(float); self.J, self.W = a["J"].reshape(len(self.V), -1), a["W"].reshape(len(self.V), -1).astype(float)
        self.names = h["joints"]; self.at = {n: i for i, n in enumerate(self.names)}; self.sex = h["sex"]
        self.C, self.par = np.array(h["centres"]), np.array(h["parents"]); face = lambda r: 1 if r.startswith("breast") else -1
        self.regions = {r: dict(h["regions"][r], centre=np.array(h["regions"][r]["centre"]), gain=1.0, tip_gain=1.0, weight=a["soft"][k::4].astype(float),
                                tip_weight=a["tip"][k::4].astype(float), axes=np.array([[1, 0, 0], [0, 0, face(r)], [0, 1, 0]], float)) for k, r in enumerate(REGIONS)}
        self.world = dict(WORLD); return self.use(h["settings"])

    def set_feel(self, r, feel, amount=1.0):
        s = math.sqrt(amount); self.regions[r]["feel"] = dict(feel, freq=tuple(f / s for f in feel["freq"]), limit=feel["limit"] * amount)

    def use(self, settings):
        """Take the settings copied from the lab page."""
        for r in REGIONS:
            k = settings[r.split("_")[0]]; self.set_feel(r, k, k.get("amount", 1.0))
        self.world.update({k: settings[k] for k in WORLD if k in settings}); return self

    def _painted(self, z):
        """Masks stored with the body: {"l_breast" or "l_pec", "r_glute", ...: [[vertex, weight], ...]} as JSON."""
        if "soft" not in z: return None
        import json
        out = {r: np.zeros(len(self.V)) for r in REGIONS}
        for name, pairs in json.loads(str(z["soft"])).items():
            i, w = np.array(pairs, float).T; r = ("glute" if "glute" in name else "breast") + ("_L" if name[0] == "l" else "_R")
            out[r][i.astype(int)] = w
        missing = [r for r in REGIONS if out[r].max() < 0.6]
        if missing: raise ValueError(f"no soft mask for {missing}")
        return out

    def _find(self, z):
        """Soft regions from the shape itself, for a body that comes without painted masks."""
        import json
        mats = json.loads(str(z["mats"])); soft = np.zeros(len(self.V), bool)
        of = np.repeat(z["mi"], z["sizes"])
        for k, m in enumerate(mats):
            if m["kind"] in ("body", "clothes") and "shoes" not in m["name"]: soft[z["loops"][of == k]] = True
        V, C, at = self.V, self.C, self.at; h = C[at["skullbase"]][1]; out = {}
        for r in REGIONS:
            g = 1.0 if r.endswith("L") else -1.0; x = V[:, 0] * g
            if r.startswith("breast"):
                mid = C[at["vt5"]][1] if self.sex == "male" else C[at["vt6"]][1]
                pick = soft & (abs(V[:, 1] - mid) < 0.035 * h) & (x > 0.045) & (x < 0.13); face = 1.0; size = 0.062 * h
            else:
                mid = C[at["l_hip"]][1]; pick = soft & (abs(V[:, 1] - mid) < 0.05 * h) & (x > 0.03) & (x < 0.13); face = -1.0; size = 0.068 * h
            i = np.where(pick)[0]; d = V[i, 2] * face; w = np.exp((d - d.max()) / 0.008); c = (V[i] * w[:, None]).sum(0) / w.sum()
            m = 1 - _smooth(0.25, 1.0, np.linalg.norm((V - c) * [1, 1, 0.8], axis=1) / size)
            m *= _smooth(0.0, 0.03, x) * _smooth(-0.075, -0.035, (V[:, 2] - c[2]) * face)      # own side; the surface, not the far wall
            out[r] = np.where(soft, m, 0.0)
        return out

    def _bust(self, masks):
        """A woman's chest masks from the shape, in place of painted ones: a dome that is 1 at the fullest point and fades
        up to the collarbone and down past the fold.  It depends on position alone, so cloth and the skin under it agree."""
        if self.sex != "female": return masks
        V, h = self.V, self.C[self.at["skullbase"]][1]; x, y, z = V.T; at = np.zeros(2); u = V / h
        zone = (abs(u[:, 1] - self.C[self.at["vt5"]][1] / h) < 0.10) & (abs(u[:, 0]) > 0.025) & (abs(u[:, 0]) < 0.085)
        for g in (1.0, -1.0):                            # the fullest point, the same on both sides
            i = np.where(zone & (x * g > 0))[0]; w = np.maximum(0.0, 1 - (z[i].max() - z[i]) / 0.010); w = w * w
            at += np.array([(abs(x[i]) * w).sum(), (y[i] * w).sum()]) / w.sum() / 2
        at[0] = max(at[0], 0.054 * h); self.bust = at; front = _smooth(0.02, 0.07, z); out = dict(masks)
        for r, g in (("breast_L", 1.0), ("breast_R", -1.0)):
            a = (x * g - at[0]) / 0.105; b = y - at[1]; b = np.where(b > 0, b / 0.128, b / 0.105)
            out[r] = (1 - _smooth(0.12, 1.0, np.sqrt(a * a + b * b))) * front       # wide and flat on top, so the round keeps its shape
        return out

    def share(self, joint):
        return np.where(self.J == self.at[joint], self.W, 0).sum(1)

    def _fit(self, r):
        m = self.masks[r]; core = m > 0.6; joints = [j.replace("S", r[-1].lower()) for j in CARRIERS[r.split("_")[0]]]
        parts = {j: self.share(j) for j in joints}; s = sum(parts.values()); usable = max(float(np.percentile(s[core], 25)), 0.15)
        t = _smooth(0.1, 0.9, m)                                                             # the ripple: the round, not its rim
        a, b = 0.65 * usable, 0.35 * usable; w = m * a + t * b                              # skin weight moved to the two masses
        fit = np.where(w > s, s / np.maximum(w, 1e-9), 1.0) / np.maximum(s, 1e-9); w = m * a * fit; tip = t * b * fit
        pull = {j: float((p * w * m).sum()) for j, p in parts.items()}; whole = sum(pull.values())   # how far each joint carries it
        c = (self.V * m[:, None]).sum(0) / m.sum(); c[2] = self.V[core][:, 2].mean()
        return {"anchor": joints[0], "gain": 1 / a, "tip_gain": 1 / b, "weight": w * s, "tip_weight": tip * s, "centre": c,
                "parts": {j: w * p for j, p in parts.items()}, "tip_parts": {j: tip * p for j, p in parts.items()},
                "pull": {j: q / whole for j, q in pull.items()},
                "axes": np.array([[1, 0, 0], [0, 0, 1 if r.startswith("breast") else -1], [0, 1, 0]], float)}   # side, out, up

    # ---------------------------------------------------------------------------------------- motion in
    def fk(self, root, quats, joints):
        """World rotation and position of every joint.  root [T, 3] is an offset from rest; quats are w x y z."""
        T = len(root); R = np.empty((T, len(self.names), 3, 3)); P = np.empty((T, len(self.names), 3)); local = {}
        for k, n in enumerate(joints):
            for b in ([f"{n[0]}_metatarsophalangeal_{i}" for i in range(1, 6)] if n.endswith("_toes") else [n]):
                if b in self.at: local[self.at[b]] = _q2m(quats[:, k])
        done = set()
        def go(i):
            if i in done: return
            p = int(self.par[i])
            if p < 0: R[:, i] = np.eye(3); P[:, i] = self.C[i] + root
            else: go(p); R[:, i] = R[:, p]; P[:, i] = P[:, p] + _mv(R[:, p], self.C[i] - self.C[p])
            if i in local: R[:, i] = _mm(R[:, i], local[i])
            done.add(i)
        for i in range(len(self.names)): go(i)
        return R, P

    def dance(self, clip, bpm=125.0, warm_seconds=4.0):
        """One loop of a clip, already in stride: the end runs into the start."""
        z = np.load(clip) if isinstance(clip, (str, os.PathLike)) else clip
        R, P = self.fk(z["root"].astype(float), z["quats"].astype(float), [str(j) for j in z["joints"]])
        seconds = int(z["beats"]) * 60 / bpm
        return self.simulate(R, P, len(P) / seconds, loop=math.ceil(warm_seconds / seconds))

    # -------------------------------------------------------------------------------------- the springs
    def simulate(self, R, P, fps, loop=0):
        """R [T, joints, 3, 3], P [T, joints, 3] -> {region: [T, 3] slide in the anchor's axes}.  Entries may be
        read only for the joints in each region's "pull", forearms and wrists.  loop: warm-up laps before the recorded one."""
        run = Run(self, R, P, fps, loop); T = run.T; out = {r: np.zeros((T, 3)) for r in ALL}; self.gap = 0.0; first = {}
        for step in range(1, T * (loop + 1) + 1 if loop else T):
            Y = run.frame(step)
            if loop and step == T * loop:
                first = Y
                for g in run.regs.values(): g.clamped = 0
            if loop and step == T * (loop + 1): self.gap = max(S.length(S.sub(Y[r], first[r])) for r in ALL)
            if step >= T * loop:
                for r in ALL: out[r][run.idx(step)] = Y[r]
        self.clamped = {r: run.regs[r].clamped for r in REGIONS}; self.skips = run.skips
        return out

    def slides(self, r, R, y):
        """{joint: [T, 3]}: what to add to that joint's jiggle bone, in the joint's own axes.  R as in simulate, y = Y[r]."""
        d = self.regions[r[:-4] if r in TIPS else r]; w = _mv(R[:, self.at[d["anchor"]]], y) * d["tip_gain" if r in TIPS else "gain"]
        return {j: _mv(R[:, self.at[j]].transpose(0, 2, 1), w) for j in d["parts"]}

    def skin(self, R, P, Y=None):
        """Skinned vertices for one frame (R [joints, 3, 3], P [joints, 3], Y {region: [3]}): for checks and for exporters."""
        out = np.zeros_like(self.V)
        for k in range(self.J.shape[1]):
            j = self.J[:, k]; out += self.W[:, k:k + 1] * (np.einsum("nij,nj->ni", R[j], self.V - self.C[j]) + P[j])
        for r, y in (Y or {}).items():
            tip = r in TIPS; d = self.regions[r[:-4] if tip else r]
            out += d["tip_weight" if tip else "weight"][:, None] * (R[self.at[d["anchor"]]] @ (np.asarray(y) * d["tip_gain" if tip else "gain"]))
        return out


class Run:
    """The four springs playing one motion, frame by frame.  spring.mjs has the same class."""

    def __init__(self, body, R, P, fps, loop=0):
        at, w = body.at, body.world; self.T = len(P); self.loop = loop; self.fps = fps; self.world = w; self.regs, self.tips, self.ripple, self.path, self.rot = {}, {}, {}, {}, {}
        rows = lambda a: [tuple(v) for v in np.asarray(a, float).tolist()]
        for r, d in body.regions.items():
            k = d["feel"]; lim = k["limit"]
            g = S.Region(r, freq=k["freq"], zeta=k["zeta"], beta=k["beta"], max_disp=lim, stop_speed=w["stop"], radius=k["radius"], wall=0.4 * lim, taut=k["taut"])
            g.f_couple = w["couple"]; g.g_rest = (0.0, 0.0, -G); self.regs[r] = g; self.ripple[r] = k["ripple"]
            g = S.Region(r + "_tip", freq=(k["ripple_hz"],) * 3, zeta=k["ripple_zeta"], beta=0.5, max_disp=TIP_LIMIT, stop_speed=w["stop"], radius=0.0, wall=TIP_LIMIT)
            g.g_rest = (0.0, 0.0, -G); self.tips[r] = g
            p = None                                     # where the skin over this region goes without jiggle
            for j, q in d["pull"].items():
                v = q * (P[:, at[j]] + _mv(R[:, at[j]], d["centre"] - body.C[at[j]])); p = v if p is None else p + v
            self.path[r] = p; A = R[:, at[d["anchor"]]]; s = -1.0 if r.startswith("breast") else 1.0        # right-handed: side, out, up
            self.rot[r] = list(zip(rows(A[:, :, 0] * s), rows(A[:, :, 2] * -s), rows(A[:, :, 1])))
        for r in REGIONS: self.regs[r].partner = self.regs[MIRROR[r]]
        self.sign = {r: -1.0 if r.startswith("breast") else 1.0 for r in REGIONS}
        self.n = max(1, math.ceil(w["substeps"] * 60 / fps - 1e-9)); self.h = 1 / fps / self.n
        J = teleports(P[:, at["sacroiliac"]], fps, loop); self.skips = int((abs(J).sum(1) > 0).sum())
        i = np.arange(self.T); i1 = (i + 1) % self.T if loop else np.minimum(i + 1, self.T - 1); i0 = (i - 1) % self.T if loop else np.maximum(i - 1, 0)
        self.vel = {r: rows((p[i1] - p[i0] - J - J[i1]) * fps / 2) for r, p in self.path.items()}
        self.path = {r: rows(p) for r, p in self.path.items()}; self.J = rows(J)
        self.arms = [(rows(P[:, at[s + "_elbow"]]), rows(P[:, at[s + "_radiocarpal"]]), 0.035) for s in "lr"] if w["arms"] else []

    def idx(self, i):
        return i % self.T if self.loop else min(max(i, 0), self.T - 1)

    def frame(self, step):
        """Go from frame step - 1 to frame step.  Returns {region: slide in the anchor's axes}."""
        w, regs, fps, n, h = self.world, self.regs, self.fps, self.n, self.h
        i1, i0 = self.idx(step), self.idx(step - 1); caps = []; skip = self.J[i1]       # a skip moves springs and arms along with it
        for g in list(regs.values()) + list(self.tips.values()):
            if g.t_prev is not None: g.t_prev = S.add(g.t_prev, skip)
        for a, b, rad in self.arms:
            a0, b0 = S.add(a[i0], skip), S.add(b[i0], skip); caps.append((a0, b0, rad, S.mul(S.sub(a[i1], a0), fps), S.mul(S.sub(b[i1], b0), fps)))
        turn = {r: _between(self.rot[r][i0], self.rot[r][i1], n) for r in REGIONS}
        for k in range(1, n + 1):
            items = []; tk = k * h
            cols = [("capsule", S.add(a, S.mul(va, tk)), S.add(b, S.mul(vb, tk)), rad, va, vb) for a, b, rad, va, vb in caps]
            for r in REGIONS:
                t = S.hermite(S.add(self.path[r][i0], skip), self.vel[r][i0], self.path[r][i1], self.vel[r][i1], 1 / fps, k / n)
                items.append((regs[r], turn[r][k - 1], t, (0.0, -G * w["gravity"], 0.0), cols if r.startswith("breast") else ()))
            S.step_group(items, h, w["method"], restitution=0.0, friction=w["friction"])
            S.step_group([(self.tips[r], R, S.add(t, regs[r].y), g, ()) for r, (_, R, t, g, _) in zip(REGIONS, items)], h, w["method"])     # hung on the first mass
        out = {}
        for r in REGIONS:                                # from side, out, up to the anchor's x, y, z
            s = self.sign[r]; y = S.mat_t_vec(self.rot[r][i1], regs[r].y); out[r] = (y[0] * s, y[2], y[1] * -s)
            y = S.mul(S.mat_t_vec(self.rot[r][i1], self.tips[r].y), self.ripple[r]); out[r + "_tip"] = (y[0] * s, y[2], y[1] * -s)
        return out


def teleports(p, fps, loop, speed=1.5):
    """[T, 3]: the part of each frame's move that is a skip, not motion.  A skip is one frame far faster than both of its
    neighbours; a kick or a landing changes speed and stays changed.  Some dance clips skip up to 25 cm in a frame."""
    s = p - np.roll(p, 1, 0); a, b = np.roll(s, 1, 0), np.roll(s, -1, 0)
    if not loop: s[0] = s[1]; a[0] = a[1] = s[1]; b[-1] = s[-1]
    J = s - (a + b) / 2; one = lambda q: _len(s - q) * fps > speed
    J[~(one(a) & one(b))] = 0.0
    return J


def _between(A, B, n):
    """n rotations from A (left out) to B along the shortest turn.  Rotations are their three columns."""
    D = [S.mat_t_vec(A, b) for b in B]                   # D[j][i]: column j of A^T B
    v = (0.5 * (D[1][2] - D[2][1]), 0.5 * (D[2][0] - D[0][2]), 0.5 * (D[0][1] - D[1][0])); s = S.length(v)
    if s < 1e-9: return [B] * n
    a = atan2(s, 0.5 * (D[0][0] + D[1][1] + D[2][2] - 1.0)); x, y, z = S.mul(v, 1.0 / s); out = []
    for k in range(1, n):
        c, q = cos(a * k / n), sin(a * k / n); e = 1.0 - c
        E = ((c + e * x * x, e * x * y + q * z, e * x * z - q * y), (e * x * y - q * z, c + e * y * y, e * y * z + q * x),
             (e * x * z + q * y, e * y * z - q * x, c + e * z * z))
        out.append(tuple(S.mat_vec(A, col) for col in E))
    return out + [B]


def fingerprint(Y):
    """The first 16 hex digits of the SHA-256 of every slide, all 64 bits of each number."""
    import hashlib
    return hashlib.sha256(b"".join(np.ascontiguousarray(Y[r], "<f8").tobytes() for r in ALL)).hexdigest()[:16]


# =========================================================================================== Blender
X2B = np.array([[1, 0, 0], [0, 0, -1], [0, 1, 0]], float)          # X3D (x, y, z) -> Blender (x, -z, y)


def bone(r, joint, anchor):
    return "jiggle_" + r + ("" if joint == anchor else "_" + joint.split("_")[-1])


def attach(ob, body, meshes=None):
    """Add the jiggle bones to an armature made by body.py's person() and move their weights over.  Safe to repeat."""
    import bpy
    meshes = meshes or [c for c in ob.children if c.type == "MESH"]
    bones = [(bone(r + t, j, d["anchor"]), j, d["centre"], w) for r, d in body.regions.items() for t, k in (("", "parts"), ("_tip", "tip_parts")) for j, w in d[k].items()]
    bpy.context.view_layer.objects.active = ob; bpy.ops.object.mode_set(mode="EDIT"); eb = ob.data.edit_bones
    for name, j, c, _ in bones:
        if name in eb: continue
        e = eb.new(name); c = X2B @ c; e.head = c; e.tail = c + np.array([0, 0.04, 0]); e.roll = 0; e.parent = eb[j]
    bpy.ops.object.mode_set(mode="OBJECT")
    # match by rest position: the Blender mesh may hold only some of the vertices, in another order
    where = {tuple(p): i for i, p in reversed(list(enumerate(np.round(body.V @ X2B.T, 5).tolist())))}; moved = {}
    for o in meshes:
        ids = [where.get(tuple(round(c, 5) for c in v.co)) for v in o.data.vertices]
        for name, j, _, weight in bones:
            src = o.vertex_groups.get(j)
            if src is None or o.vertex_groups.get(name): continue
            g = o.vertex_groups.new(name=name)
            for v, i in zip(o.data.vertices, ids):
                w = 0.0 if i is None else float(weight[i])
                if w < 1e-4: continue
                have = next((x.weight for x in v.groups if x.group == src.index), 0.0); w = min(w, have)
                src.add([v.index], have - w, "REPLACE"); g.add([v.index], w, "REPLACE"); moved[name] = moved.get(name, 0) + 1
    for b in ob.pose.bones:
        if b.name.startswith("jiggle_"): b.rotation_mode = "QUATERNION"
    return moved


def bake(ob, body, f0, f1, preroll=24, loop=0):
    """Key the jiggle bones over f0..f1 from the armature's own animation (NLA, blends and all).

    The object must not be scaled.  preroll: frames before f0 played first so the tissue is already moving.
    loop: for an animation whose last frame f1 repeats f0, laps to play first (4 is plenty) instead of the preroll."""
    import bpy
    sc = bpy.context.scene; fps = sc.render.fps / sc.render.fps_base; now = sc.frame_current
    need = sorted({j for d in body.regions.values() for j in d["parts"]} | {s + e for s in "lr" for e in ("_elbow", "_radiocarpal")})
    if loop: preroll = 0
    fr = list(range(f0 - preroll, f1 + 1)); n = len(body.names)
    R, P = np.tile(np.eye(3), (len(fr), n, 1, 1)), np.zeros((len(fr), n, 3))
    for i, f in enumerate(fr):
        sc.frame_set(f); e = ob.evaluated_get(bpy.context.evaluated_depsgraph_get())
        for j in need:
            M = np.array(e.matrix_world @ e.pose.bones[j].matrix); k = body.at[j]
            R[i, k] = X2B.T @ M[:3, :3] @ X2B; P[i, k] = X2B.T @ M[:3, 3]
    if loop:
        ends = max(max(abs(R[0, body.at[j]] - R[-1, body.at[j]]).max(), abs(P[0, body.at[j]] - P[-1, body.at[j]]).max()) for j in need)
        if ends > 0.005: raise ValueError(f"frames {f0} and {f1} are not the same pose, so this does not loop")
        Y = body.simulate(R[:-1], P[:-1], fps, loop=loop); Y = {r: np.concatenate([y, y[:1]]) for r, y in Y.items()}
    else: Y = body.simulate(R, P, fps)
    if not ob.animation_data or not ob.animation_data.action:
        ob.animation_data_create().action = bpy.data.actions.new(ob.name + " jiggle")
    act = ob.animation_data.action
    for r in ALL:
        d = body.regions[r[:-4] if r in TIPS else r]
        for j, y in body.slides(r, R, Y[r]).items():
            L = y[preroll:] @ X2B.T; path = f'pose.bones["{bone(r, j, d["anchor"])}"].location'
            for i in range(3):
                fc = act.fcurve_ensure_for_datablock(ob, path, index=i); fc.keyframe_points.clear(); fc.keyframe_points.add(len(L))
                fc.keyframe_points.foreach_set("co", np.stack([np.arange(f0, f1 + 1), L[:, i]], 1).astype(np.float32).ravel()); fc.update()
    sc.frame_set(now); return Y


if __name__ == "__main__":
    import json
    if len(sys.argv) != 4: sys.exit("python3 jiggle.py settings.json CAST_DIR CLIPS_DIR")
    st = json.load(open(sys.argv[1])); b = Body(os.path.join(sys.argv[2], st["who"] + ".npz")).use(st)
    Y = b.dance(os.path.join(sys.argv[3], f'{st["clip"]}_{"Ada" if b.sex == "female" else "Rex"}.npz'), bpm=st["bpm"])
    print(fingerprint(Y), " ".join(f"{r} {1000 * _len(y).max():.1f} mm" for r, y in Y.items()))
