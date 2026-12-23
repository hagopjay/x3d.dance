"""Muscle-aware topology for the MakeHuman dancers (numpy only).

Two steps, called from mh.build() in MakeHuman's A-pose, in decimetres:
  1. shape():   CC0 MakeHuman targets reshape the base body, so every garment fitted afterwards follows it;
  2. retopo():  inside each muscle region the garment's grid is replaced by an O-grid: closed loops around the
                muscle and a square core, all quads, four 3-poles at the corners of the core. The patch keeps the
                region's border vertices, so the mesh stays watertight. A tangential relax then evens the cells and
                carries UVs and skin weights with them, read from the original surface.
Each region also gets a soft-tissue mask: 1 at the crown of the muscle, 0 with zero slope at its border, for
springs, HAnimDisplacers or vertex groups.
"""
from __future__ import annotations

import math
import os

import numpy as np

# centre = where the muscle's crown is searched for, as (x, y) of the left side; back: look from behind.
# axes = half sizes in dm along the fibre and across it; tilt = degrees of the fibre axis above horizontal, going outward.
# split doubles the density inside the first loop; core is the share of the core's cells along the fibre.
def _pair(**t):
    """One weight for a left and a right target."""
    return {f"{k.split('/')[0]}/{s}-{k.split('/')[1]}": w for k, w in t["t"].items() for s in "lr"}


REFINE = {
    "ada": dict(
        garment="female_sportsuit01",
        shape={"breast/female-young-averagemuscle-averageweight-maxcup-maxfirmness": 0.32, "breast/breast-trans-up": 0.40,
               "buttocks/buttocks-volume-incr": 0.45,
               # face: higher cheekbones over a slimmer cheek, a lifted brow and outer eye, fuller lips, a finer nose tip and jaw
               **_pair(t={"cheek/cheek-bones-incr": 0.55, "cheek/cheek-volume-decr": 0.30, "cheek/cheek-trans-up": 0.30, "eyes/eye-scale-incr": 0.30,
                          "eyes/eye-corner2-up": 0.45, "eyes/eye-bag-decr": 0.40}),
               "eyebrows/eyebrows-angle-up": 0.35, "eyebrows/eyebrows-trans-up": 0.15, "mouth/mouth-upperlip-volume-incr": 0.40, "mouth/mouth-lowerlip-volume-incr": 0.40,
               "mouth/mouth-cupidsbow-incr": 0.35, "nose/nose-point-up": 0.25, "nose/nose-point-width-decr": 0.30, "nose/nose-hump-decr": 0.25,
               "chin/chin-triangle": 0.35, "chin/chin-jaw-drop-decr": 0.25, "head/head-fat-decr": 0.25, "neck/neck-double-decr": 0.40},
        regions={"breast": dict(centre=(0.86, 3.45), axes=(0.80, 0.80), tilt=0, back=False, smooth=14),
                 "glute": dict(centre=(0.84, 0.35), axes=(0.95, 1.10), tilt=-35, back=True)}),
    "rex": dict(
        garment="male_casualsuit06",
        shape={"buttocks/buttocks-volume-incr": 0.55,
               # face: a wider, squarer jaw with a light cleft, cheekbones, hollow cheeks, a straighter nose, a lower brow
               **_pair(t={"cheek/cheek-bones-incr": 0.55, "cheek/cheek-volume-decr": 0.50, "cheek/cheek-inner-decr": 0.25, "eyes/eye-bag-decr": 0.50, "eyes/eye-corner2-up": 0.15}),
               "chin/chin-width-incr": 0.40, "chin/chin-bones-incr": 0.60, "chin/chin-prominent-incr": 0.35, "chin/chin-cleft-incr": 0.35, "chin/chin-height-incr": 0.15,
               "eyebrows/eyebrows-trans-down": 0.25, "eyebrows/eyebrows-trans-forward": 0.25, "nose/nose-hump-decr": 0.30, "nose/nose-point-width-decr": 0.25,
               "nose/nose-width2-decr": 0.20, "mouth/mouth-upperlip-volume-decr": 0.20, "head/head-fat-decr": 0.35, "neck/neck-double-decr": 0.60,
               "neck/neck-scale-horiz-incr": 0.25,
               # a torso to match: shoulders, arms, back
               **_pair(t={"armslegs/upperarm-shoulder-muscle-incr": 0.60, "armslegs/upperarm-muscle-incr": 0.60, "armslegs/lowerarm-muscle-incr": 0.35}),
               "torso/torso-muscle-dorsi-incr": 0.45, "torso/torso-vshape-incr": 0.30},
        pecs=0.13, abs=0.085,
        regions={"abs": dict(centre=(0.0, 2.62), axes=(1.36, 0.86), tilt=90, back=False, cross=True, split=True, core=0.62, rings=2, soft=False, skin=True),
                 "pec": dict(centre=(0.84, 4.72), axes=(0.86, 0.74), tilt=18, back=False),
                 "glute": dict(centre=(0.84, 0.70), axes=(0.95, 1.10), tilt=-35, back=True)}),
}


def shape(V, key, load, root):
    """Add the dancer's sculpt targets to the base mesh."""
    for t, w in REFINE.get(key, {}).get("shape", {}).items():
        i, d = load(os.path.join(root, "targets", t + ".target"))
        V[i] += d * w
    a = REFINE.get(key, {}).get("pecs")
    return _pecs(V, a) if a else V


def _step(a, b, x):
    t = np.clip((x - a) / (b - a), 0, 1)
    return t * t * (3 - 2 * t)


def _pecs(V, depth):
    """Pectoral plates, up to `depth` dm forward: a firm lower edge that climbs toward the armpit, flat across the middle,
    a groove at the breastbone, fading out below the collarbone and into the shoulder."""
    x, y, z = np.abs(V[:, 0]), V[:, 1], V[:, 2]
    low = 4.20 + 0.55 * np.clip(x - 0.95, 0, None) ** 1.3
    h = _step(0, 0.42, y - low) * (1 - _step(0.55, 1.60, y - low)) * (0.35 + 0.65 * _step(0.0, 0.42, x)) * (1 - _step(1.15, 1.75, x)) * _step(0.25, 0.65, z)
    V = V.copy(); V[:, 2] += depth * h; V[:, 0] += np.sign(V[:, 0]) * 0.18 * depth * h * _step(0.5, 1.2, x)
    return V


def abdomen(V, depth, rows=6, top=4.02, foot=1.58):
    """Rectus abdominis in A-pose dm: two columns of `rows` blocks between the ribs and the waistband, split by the
    linea alba, a groove between rows and a step down to the obliques."""
    x, y, z = np.abs(V[:, 0]), V[:, 1], V[:, 2]
    half = 0.50 + 0.10 * _step(1.6, 3.4, y); u = x / half                          # half width of one column
    t = np.clip((y - 0.10 * u * (0.4 + _step(2.0, 3.8, y)) - foot) / (top - foot), -1, 2); t = (t + 0.05 * np.sin(np.pi * np.clip(t, 0, 1))) * rows; row = t - np.floor(t)         # rows rise a little toward the side
    block = np.clip(1 - np.abs(2 * np.clip(u, 0, 1) - 1) ** 3.0, 0, 1) * np.clip(1 - np.abs(2 * row - 1) ** 3.5, 0, 1)
    fade = _step(-0.05, 0.5, t) * (1 - _step(rows - 0.2, rows + 0.15, t)) * _step(0.4, 0.8, z)
    side = np.exp(-((u - 1.12) / 0.16) ** 2)                                       # the line down the outer edge
    V = V.copy(); V[:, 2] += depth * fade * ((u < 1) * (0.25 * (1 - u ** 4) + block) - 0.22 * np.exp(-(x / 0.09) ** 2) - 0.35 * side)
    return V


# ------------------------------------------------------------- mesh helpers --
def _normals(V, F):
    n = np.zeros_like(V)
    for f in F:
        p = V[f]; k = np.cross(p[2] - p[0], p[3 % len(f)] - p[1]) if len(f) == 4 else np.cross(p[1] - p[0], p[2] - p[0])
        n[f] += k
    return n / np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-12)


def _blend(ws, cs):
    out = {}
    for w, c in zip(ws, cs):
        if c:
            for j, x in w.items():
                out[j] = out.get(j, 0.0) + x * c
    return out


def _phong(P, N, c, a=0.7):
    """Points at barycentric rows c on triangles with corners P[k,3,3] and corner normals N, bulged toward the tangent planes."""
    p = (c[..., None] * P).sum(1)
    q = p[:, None] - ((p[:, None] - P) * N).sum(-1, keepdims=True) * N
    return (1 - a) * p + a * (c[..., None] * q).sum(1)


def _charts(F, T, nt):
    """UV island of each face."""
    par = list(range(nt))

    def find(i):
        while par[i] != i:
            par[i] = par[par[i]]; i = par[i]
        return i
    for t in T:
        for k in t[1:]:
            par[find(k)] = find(t[0])
    return np.array([find(t[0]) for t in T])


def _loops(F):
    """Directed border loops of a set of faces."""
    E = {(a, b) for f in F for a, b in zip(f, f[1:] + f[:1])}; nxt = {}
    for a, b in E:
        if (b, a) not in E:
            nxt.setdefault(a, []).append(b)
    if any(len(v) > 1 for v in nxt.values()):
        return None                                                           # the border touches itself
    nxt = {a: v[0] for a, v in nxt.items()}; out = []
    while nxt:
        a = next(iter(nxt)); L = [a]; b = nxt.pop(a)
        while b != a:
            L.append(b); b = nxt.pop(b)
        out.append(L)
    return out


def _tris(F):
    return np.array([t for f in F for t in ((f[0], f[1], f[2]), (f[0], f[2], f[3]))])


def _harmonic(nv, F, fixed, pos):
    """Tutte embedding: fixed vertices at pos, every other one at the mean of its neighbours."""
    A = np.zeros((nv, nv))
    for f in F:
        for a, b in zip(f, f[1:] + f[:1]):
            A[a, b] = A[b, a] = 1
    L = np.diag(A.sum(1)) - A; b = np.zeros((nv, 2)); L[fixed] = 0; L[fixed, fixed] = 1; b[fixed] = pos
    return np.linalg.solve(L, b)


def _ogrid(n, rings, core=0.5, split=False):
    """All-quad disc: n border points, `rings` closed loops inside it, then an a x b core. Border points come first.
    split turns every second border edge into three, so the loops inside carry 2n points."""
    F, o, base = [], 0, 0
    if split:
        q, i0, m = n, n + n, 2 * n                                                 # n helper points, then the first inner loop
        for k in range(0, n, 2):
            A, B, C = k, k + 1, (k + 2) % n; I = [i0 + (2 * k + j) % m for j in range(5)]; Q, P = q + k, q + k + 1
            F += [[A, Q, I[1], I[0]], [Q, P, I[2], I[1]], [P, B, I[3], I[2]], [A, B, P, Q], [B, C, I[4], I[3]]]
        o, n = i0, m
    a = round(n / 2 * core); a = min((x for x in range(2, n // 2 - 1) if (n // 2 - x) % 2 == 0 and (x + (n // 2 - x) // 2) % 2 == 0), key=lambda x: abs(x - a), default=a + (n // 2 - a) % 2); b = n // 2 - a                  # b even: an edge loop runs down the middle
    if not split and core == 0.5:
        a = n // 4; b = n // 2 - a
    for r in range(rings):
        for i in range(n):
            j = (i + 1) % n; F.append([o + r * n + i, o + r * n + j, o + (r + 1) * n + j, o + (r + 1) * n + i])
    base = o + rings * n; grid = -np.ones((a + 1, b + 1), int)
    rim = [(i, 0) for i in range(a)] + [(a, j) for j in range(b)] + [(a - i, b) for i in range(a)] + [(0, b - j) for j in range(b)]
    for k, (i, j) in enumerate(rim):
        grid[i, j] = base + k
    nv = base + n
    for i in range(1, a):
        for j in range(1, b):
            grid[i, j] = nv; nv += 1
    for i in range(a):
        for j in range(b):
            F.append([grid[i, j], grid[i + 1, j], grid[i + 1, j + 1], grid[i, j + 1]])
    return nv, F, a, b


def _closest(P, A, B, C):
    """Closest point of each P on the triangles ABC: (triangle index, barycentrics)."""
    if len(A) > 48:                                                           # only the triangles whose centres are nearest
        M = (A + B + C) / 3; d = (P * P).sum(1)[:, None] - 2 * P @ M.T + (M * M).sum(1); near = np.argpartition(d, 24, axis=1)[:, :24]
    else:
        near = np.tile(np.arange(len(A)), (len(P), 1))
    A, B, C = A[near], B[near], C[near]; ab, ac = B - A, C - A; ap = P[:, None] - A
    d1, d2 = (ap * ab).sum(-1), (ap * ac).sum(-1); aa, bb, cc = (ab * ab).sum(-1), (ab * ac).sum(-1), (ac * ac).sum(-1)
    den = np.maximum(aa * cc - bb * bb, 1e-18); v = (cc * d1 - bb * d2) / den; w = (aa * d2 - bb * d1) / den
    cand = [(np.where((v >= 0) & (w >= 0) & (v + w <= 1), v, np.nan), w)]
    t = np.clip(d1 / np.maximum(aa, 1e-18), 0, 1); cand.append((t, 0 * t))
    t = np.clip(d2 / np.maximum(cc, 1e-18), 0, 1); cand.append((0 * t, t))
    t = np.clip(((d2 - d1) - (bb - aa)) / np.maximum(aa - 2 * bb + cc, 1e-18), 0, 1); cand.append((1 - t, t))
    v = np.stack([c[0] for c in cand], -1); w = np.stack([np.broadcast_to(c[1], v.shape[:2]) for c in cand], -1)
    D = ((ap[..., None, :] - v[..., None] * ab[:, :, None] - w[..., None] * ac[:, :, None]) ** 2).sum(-1); D = np.where(np.isnan(D), np.inf, D)
    k = D.reshape(len(P), -1).argmin(1); tri, c = np.divmod(k, D.shape[-1]); i = np.arange(len(P))
    v, w = v[i, tri, c], w[i, tri, c]
    return near[i, tri], np.stack([1 - v - w, v, w], 1)


# ----------------------------------------------------------------- the patch --
def _region(m, F, T, chart, N, spec, side, twin):
    """Faces of one muscle: an ellipse on the surface, one UV island, grown and trimmed to a clean disc."""
    V = m["V"]; s = 1 if side == "l" else -1; look = -1.0 if spec["back"] else 1.0
    cx, cy = spec["centre"]; near = np.hypot(V[:, 0] - s * cx, V[:, 1] - cy) + 9 * (N[:, 2] * look < .25)
    comp = _charts(F, F, len(V)); ymean = {k: np.mean([V[f][:, 1].mean() for f, q in zip(F, comp) if q == k]) for k in set(comp.tolist())}
    part = (min if spec["back"] else max)(ymean, key=ymean.get); F_in = comp == part      # trousers for the glutes, the top for the chest
    used = np.zeros(len(V), bool); used[[v for f, k in zip(F, F_in) if k for v in f]] = True; near[~used] = 9e9
    c = int(near.argmin()); n = N[c]
    e1 = np.array([s * math.cos(math.radians(spec["tilt"])), math.sin(math.radians(spec["tilt"])), 0]); e1 -= n * (e1 @ n); e1 /= np.linalg.norm(e1); e2 = np.cross(n, e1)
    C = np.array([V[f].mean(0) for f in F]) - V[c]; h = np.linalg.norm(C, axis=1)
    u, v = C @ e1, C @ e2; flat = np.maximum(np.hypot(u, v), 1e-9)
    d = np.hypot(u / spec["axes"][0], v / spec["axes"][1]) * (h / flat)       # chord length, so curved muscles are not cut short
    border = _border(F, T) | m.get("pin", set()); mid = np.array([V[f].mean(0) for f in F]); up = np.array([N[f].mean(0) for f in F]); free = np.array([not border & set(f) for f in F])

    def usable(s, crown, n):                                                  # one UV island, facing the same way, off the seams and the midline
        home = chart[np.linalg.norm(mid - crown, axis=1).argmin()]
        return (chart == home) & (up @ n > 0) & free & np.array([spec.get("cross", False) or (V[f][:, 0] * s).min() > 0.04 for f in F])
    ok = usable(s, V[c], n)
    if twin is None:                                                          # only faces whose mirror image can be used as well
        flip = np.array([-1, 1, 1]); k = np.linalg.norm(mid[:, None] - (mid * flip)[None], axis=2).argmin(0)
        ok &= usable(-s, V[c] * flip, n * flip)[k]
    edge = {}
    for i, f in enumerate(F):
        for a, b in zip(f, f[1:] + f[:1]):
            edge.setdefault((min(a, b), max(a, b)), []).append(i)
    adj = [[j for a, b in zip(f, f[1:] + f[:1]) for j in edge[min(a, b), max(a, b)] if j != i] for i, f in enumerate(F)]

    def disc(size):
        sel = set(np.where(ok & (d < size))[0])
        for _ in range(12):                                                   # majority vote: no teeth, no notches
            add = {j for i in sel for j in adj[i] if j not in sel and ok[j] and sum(k in sel for k in adj[j]) >= 3}
            cut = {i for i in sel if sum(k in sel for k in adj[i]) <= 1}
            if not add and not cut:
                break
            sel = (sel | add) - cut
        L = _loops([F[i] for i in sel]) if sel else None
        return sel if L and len(L) == 1 else None
    sel = next(x for x in map(disc, (1, 1.05, .95, 1.1, .9, 1.15, .85, .8, .75)) if x)      # nearest size that is a clean disc
    if twin is not None:                                                      # the same faces as on the other side, where the mesh is mirrored
        D = np.linalg.norm(mid[:, None] - twin * [-1, 1, 1], axis=2); j = D.argmin(0)
        if D.min(0).max() < .25 and len(set(j.tolist())) == len(twin) and ok[j].all():
            pair = _loops([F[i] for i in set(j.tolist())])
            sel = set(j.tolist()) if pair and len(pair) == 1 else sel
    L = _loops([F[i] for i in sel])
    assert L and len(L) == 1, f"region is not a disc: {spec}"
    assert len(L[0]) % 2 == 0
    return sel, L[0], c, e1


def _border(F, T):
    """Vertices on a UV seam or an open edge: these never move."""
    uv, cnt = {}, {}
    for f, t in zip(F, T):
        for a, k in zip(f, t):
            uv.setdefault(a, set()).add(k)
        for a, b in zip(f, f[1:] + f[:1]):
            e = (min(a, b), max(a, b)); cnt[e] = cnt.get(e, 0) + 1
    return {v for v, k in uv.items() if len(k) > 1} | {v for e, c in cnt.items() if c == 1 for v in e}


def retopo(m, name, spec, side, twin=None, relax=100, halo=4):
    """Replace one region of mesh m by an O-grid. Returns the centres of the faces it replaced."""
    F = [list(f) for f, _ in m["faces"]]; T = [list(t) for _, t in m["faces"]]; V0 = m["V"]; N = _normals(V0, F)
    chart = _charts(F, T, len(m["VT"])); sel, L, crown, axis = _region(m, F, T, chart, N, spec, side, twin); border = _border(F, T) | m.get("pin", set())
    n = len(L); inner = sorted({v for i in sel for v in F[i]} - set(L)); loc = {v: i for i, v in enumerate(L + inner)}
    # 1. old region and new patch in the same disc
    seg = np.linalg.norm(V0[np.roll(L, -1)] - V0[L], axis=1); th = 2 * np.pi * np.r_[0, np.cumsum(seg)[:-1]] / seg.sum(); rim = np.stack([np.cos(th), np.sin(th)], 1)
    old = _harmonic(len(loc), [[loc[v] for v in F[i]] for i in sel], np.arange(n), rim)
    rings = spec.get("rings", 3)
    nv, PF, a, b = _ogrid(n, rings, spec.get("core", .5), spec.get("split", False)); dense = 2 if spec.get("split") else 1
    # turn the core so that its long side follows the fibres
    c0 = V0[L].mean(0); side_ = np.cross(N[crown], axis); far = int(np.argmax((V0[L] - c0) @ axis - .4 * np.abs((V0[L] - V0[crown]) @ side_))); shift = (far - (a + b // 2) // dense) % n
    ring = L[shift:] + L[:shift]; new = _harmonic(nv, PF, np.arange(n), np.roll(rim, -shift, 0))
    # 2. lift the patch onto the old surface
    tri = _tris([F[i] for i in sel]); q = np.array([[loc[v] for v in t] for t in tri]); Z = lambda x: np.c_[x, np.zeros(len(x))]
    k, bc = _closest(Z(new[n:]), *(Z(old[q[:, j]]) for j in range(3))); P = _phong(V0[tri[k]], N[tri[k]], bc)
    base = len(V0); ids = np.array(ring + list(range(base, base + nv - n))); V = np.vstack([V0, P])
    keep = [i for i in range(len(F)) if i not in sel]; G = [F[i] for i in keep] + [[int(ids[v]) for v in f] for f in PF]
    # 3. relax the patch and a halo around it along the original surface, on this UV island only
    free = set(ids.tolist()); isl = chart[next(iter(sel))]; band = {v for i in keep if chart[i] == isl for v in F[i]}
    for _ in range(halo):
        free |= {v for f in G if free & set(f) for v in f if v in band}
    free = np.array(sorted(free - border)); nb = {v: set() for v in free}
    for f in G:
        for x, y in zip(f, f[1:] + f[:1]):
            if x in nb: nb[x].add(y)
            if y in nb: nb[y].add(x)
    reach = V[free]; lo, hi = reach.min(0) - .4, reach.max(0) + .4
    src = [i for i in range(len(F)) if chart[i] == isl and (V0[F[i]] > lo).all() and (V0[F[i]] < hi).all()]
    tri = _tris([F[i] for i in src]); tt = _tris([T[i] for i in src]); A, B, C = (V0[tri[:, j]] for j in range(3))
    links = [(v, np.array(sorted(nb[v]))) for v in free]
    for it in range(relax):
        X = []                                                                # long edges pull harder, which evens the cells
        for v, k in links:
            g = np.linalg.norm(V[k] - V[v], axis=1) ** 0.6 + 1e-9; X.append((V[k] * g[:, None]).sum(0) / g.sum())
        X = np.array(X); X = V[free] + .5 * (X - V[free])
        k, bc = _closest(X, A, B, C); V[free] = _phong(V0[tri[k]], N[tri[k]], bc)
    crown = {int(ids[i]): w for i, w in enumerate(np.linalg.norm(new, axis=1)) if i >= n and w < .55 and int(ids[i]) in nb}
    for _ in range(spec.get("smooth", 0)):                                    # cloth stretched over the crown has no point
        X = {v: V[list(nb[v])].mean(0) for v in crown}
        for v, x in X.items():
            V[v] += .5 * (1 - crown[v] / .55) ** .5 * (x - V[v])
    # 4. UVs and weights where the vertices came to rest
    VT = [*m["VT"]]; W = list(m["W"]) + [None] * (nv - n); uv = {v: t for f, t_ in zip(F, T) for v, t in zip(f, t_)}
    fin = {}
    for v, j, c in zip(free, k, bc):
        fin[v] = (_blend([m["W"][x] for x in tri[j]], c), sum(m["VT"][x] * y for x, y in zip(tt[j], c)))
    for v, (w, t) in fin.items():
        W[v] = w
        if v >= base or v not in uv:
            uv[v] = len(VT); VT.append(t)
        else:
            VT[uv[v]] = t
    faces = [(F[i], T[i]) for i in keep] + [([int(ids[v]) for v in f], [uv[int(ids[v])] for v in f]) for f in PF]
    # 5. soft-tissue mask from the disc: 1 at the centre, 0 with zero slope at the border loop
    r = np.linalg.norm(_harmonic(nv, PF, np.arange(n), np.stack([np.cos(2 * np.pi * np.arange(n) / n), np.sin(2 * np.pi * np.arange(n) / n)], 1)), axis=1)
    soft = {int(ids[i]): float((1 - min(r[i], 1) ** 2) ** 2) for i in range(n, nv)}
    # drop the vertices the old region leaves behind
    gone = set(inner); mp = {}; order = [v for v in range(len(V)) if v not in gone]; mp = {v: i for i, v in enumerate(order)}
    m.update(V=V[order], W=[W[v] for v in order], VT=np.array(VT), faces=[([mp[v] for v in f], t) for f, t in faces])
    if "pin" in m:
        m["pin"] = {mp[v] for v in m["pin"]}
    m["soft"] = {R: {mp[v]: w for v, w in d.items() if v in mp} for R, d in m.get("soft", {}).items()}
    if spec.get("soft", True):
        m["soft"][f"{side}_{name}"] = {mp[v]: w for v, w in soft.items()}
    m.setdefault("patches", {})[f"{side}_{name}"] = dict(border=n, rings=rings, core=[a, b], old_faces=len(sel), new_faces=len(PF))
    return np.array([V0[F[i]].mean(0) for i in sel])


def _rim(P, V, pick):
    """Height of a garment's upper (max) or lower (min) edge at every point of V, by direction around the body."""
    th = np.arctan2(P[:, 0], P[:, 2]); a = np.linspace(-np.pi, np.pi, 25)
    y = np.array([pick(P[(th >= p) & (th < q), 1]) for p, q in zip(a[:-1], a[1:])])
    return np.interp(np.arctan2(V[:, 0], V[:, 2]), (a[1:] + a[:-1]) / 2, y, period=2 * np.pi)


def waistband(P, PW, rows, V, BW):
    """The waistband moves with the skin under it: its vertices take that skin's joint weights, fading out 1 dm down."""
    under = _rim(P[rows], P[rows], np.max) - P[rows][:, 1]; body = np.array([v for v in range(len(BW)) if BW[v] and v < 13380])
    out = (P[rows] - [0, 0, .1]) * [1, 0, 1]; out /= np.maximum(np.linalg.norm(out, axis=1, keepdims=True), 1e-9)
    P[rows] += ((0.02 + 0.05 * _step(.5, .9, P[rows][:, 2]) * (1 - _step(.4, 1.1, np.abs(P[rows][:, 0])))) * (1 - _step(0.6, 1.3, under)))[:, None] * out               # and stands a little further off it
    for v, u in zip(rows, under):
        k = 1 - float(_step(0.35, 1.1, u))
        if k > 0:
            d = np.linalg.norm(V[body] - P[v], axis=1); n = body[np.argsort(d)[:4]]; w = 1 / (np.sort(d)[:4] + .02); w /= w.sum()
            PW[v] = _blend([_blend([BW[i] for i in n], w), PW[v]], (k, 1 - k))


def untuck(P, rows, shirt):
    """Trousers that a shirt hangs over: drawn in 9 mm where it covers them, so the fuller seat stays under the hem."""
    Q = P[rows]; out = (Q - [0, 0, .1]) * [1, 0, 1]; out /= np.maximum(np.linalg.norm(out, axis=1, keepdims=True), 1e-9)
    P[rows] -= (0.09 * _step(-0.25, 0.05, Q[:, 1] - _rim(shirt, Q, np.min)))[:, None] * out


def reclaim(V, trousers, top):
    """Skin that the stock clothes delete although it shows: under the waistband, the hem of a crop top and the collar."""
    y = V[:, 1]; under = _rim(trousers, V, np.max) - y; keep = under < 0.45
    c = np.array([0, 0, .1]); r = (V - c) * [1, 0, 1]; r /= np.maximum(np.linalg.norm(r, axis=1, keepdims=True), 1e-9)
    V -= ((0.10 * _step(-0.18, 0.04, under) + 0.28 * _step(0.0, 0.30, under)) * (under < 1.2) * (np.abs(V[:, 0]) < 2.4))[:, None] * r      # tucked in, so a crouch does not push it through the cloth
    if top is not None:
        hem = _rim(top, V, np.min); keep &= (y < hem + 0.7) & ((y < 3.15) | (np.abs(V[:, 0]) < 0.35)) | (y > 4.75) & (np.abs(V[:, 0]) < 0.62)
    hide = (under > 0.45) & (under < 1.6) & (V[:, 2] > .5) & (np.abs(V[:, 0]) < .8)       # a strip the stock list forgets
    return set(np.where(keep)[0].tolist()), set(np.where(hide)[0].tolist())


def _bra_edge(V, parts=False):
    """Signed distance-like field of a tank-style sports bra in A-pose dm: positive where there is fabric."""
    x, y = np.abs(V[:, 0]), V[:, 1]
    top = 4.22 + 9.0 * np.clip(x - 0.42, 0, None) ** 2                            # scooped neckline that turns up into the straps
    arm = 1.42 + 0.08 * _step(3.8, 4.8, y) + 0.4 * (1 - _step(3.55, 3.75, y))       # armhole
    f = np.stack([y - 2.62, top - y, arm - x])                                    # hem, neckline, armholes
    return f if parts else f.min(0)


def bra(V, faces, W):
    """A sports bra grown from the skin: smoothed, lifted 3 mm, its border slid onto a clean curve, with a rolled hem.
    v of the UV runs in from the hem, so the texture's trim follows every edge."""
    F = [f for f, _ in faces]; f0 = _bra_edge(V)
    F = [f for f in F if np.mean([f0[v] for v in f]) > 0]
    adj = {}
    for i, f in enumerate(F):
        for a, b in zip(f, f[1:] + f[:1]):
            adj.setdefault((min(a, b), max(a, b)), []).append(i)
    ch = _charts(F, F, len(V)); big = np.bincount(ch).argmax(); F = [f for f, k in zip(F, ch) if k == big]
    use = sorted({v for f in F for v in f}); at = {v: i for i, v in enumerate(use)}; F = [[at[v] for v in f] for f in F]; P = V[use].copy(); w = [dict(W[v]) for v in use]
    nb = [set() for _ in P]; cnt = {}
    for f in F:
        for a, b in zip(f, f[1:] + f[:1]):
            nb[a].add(b); nb[b].add(a); cnt[a, b] = 1
    rim = {a for a, b in cnt if (b, a) not in cnt} | {b for a, b in cnt if (b, a) not in cnt}; nxt = {a: b for a, b in cnt if (b, a) not in cnt}; inside = np.array([v not in rim for v in range(len(P))]); nb = [np.array(sorted(k)) for k in nb]
    tri = _tris(F); S = P.copy()
    r = np.array(sorted(rim)); pos = {v: i for i, v in enumerate(r)}; own = np.zeros(len(r), int)
    for L in _loops(F):                                                           # each opening belongs to one curve
        own[[pos[v] for v in L]] = np.abs(_bra_edge(P[L], True)).mean(1).argmin()
    field = lambda X: _bra_edge(X, True)[own, np.arange(len(r))]
    for it in range(24):                                                          # the hem slides along the skin onto its curve and evens out
        e = 1e-3; g = np.stack([(field(P[r] + e * d) - field(P[r] - e * d)) / (2 * e) for d in np.eye(3)], 1)
        P[r] -= .6 * (field(P[r]) / np.maximum((g * g).sum(1), .2))[:, None] * g
        prev = {b: a for a, b in nxt.items()}; T = np.array([(P[nxt[v]] + P[prev[v]]) / 2 if v in nxt and v in prev else P[v] for v in r]); P[r] += .3 * (T - P[r])
        Q = np.array([P[k].mean(0) for k in nb]); P[inside] += .5 * (Q - P)[inside]
        if it < 18:
            k, c = _closest(P, *(S[tri[:, j]] for j in range(3))); P = (c[..., None] * S[tri[k]]).sum(1)
    N = _normals(P, F); P = P + 0.035 * N; n = len(P)
    near = rim | {int(j) for v in rim for j in nb[v]}; hidden = {use[v] for v in range(n) if v not in near}
    loop = sorted(rim); roll = {v: n + i for i, v in enumerate(loop)}; P = np.vstack([P, P[loop] - 0.05 * N[loop]]); w += [dict(w[v]) for v in loop]
    G = F + [[b, a, roll[a], roll[b]] for a, b in cnt if (b, a) not in cnt]
    d = np.clip(_bra_edge(P) / 0.55, 0.02, 0.98); d[n:] = 0.01; ang = np.arctan2(P[:, 0], P[:, 2]) / (2 * np.pi)
    return dict(name="sportsbra01", kind="clothes", V=P, W=w, VT=np.stack([ang + .5, d], 1), faces=[(f, list(f)) for f in G], dir=ASSETS, pin=rim | set(roll.values())), hidden, V - 0.09 * _step(-0.02, 0.18, f0)[:, None] * _normals(V, [f for f, _ in faces])


ASSETS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets", "sportsbra01")


def refine(meshes, key):
    """Retopologise whatever covers each muscle: the clothes, or the skin where the top is off. In place."""
    R = REFINE.get(key)
    if not R:
        return
    names = {m["name"] for m in meshes}; bare = any(m.get("bare") for m in meshes)
    for m in meshes:
        for name, spec in R["regions"].items():
            if spec["back"]:
                on = R["garment"]                                             # trousers carry the glutes
            else:                                                             # skin, bra or shirt carries the chest
                on = "body" if bare else "sportsbra01" if "sportsbra01" in names else R["garment"]
            if m["name"] != on or spec.get("skin") and not bare:
                continue
            twin = None
            for side in "l" if spec.get("cross") else "lr":
                twin = retopo(m, name, spec, side, twin)
    if R.get("abs"):
        for m in meshes:
            if m["kind"] == "body" and bare:
                m["V"] = abdomen(m["V"], R["abs"])
            elif m["kind"] == "clothes" and m["name"] == R["garment"] and not bare:
                m["V"] = abdomen(m["V"], R["abs"] * 0.4)                      # cloth bridges the grooves
