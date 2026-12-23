"""Ada and Rex, full-detail and textured, dancing any clip of the motion library in Blender.

    import sys; sys.path.insert(0, "x3d.dance")
    from blender import dance_moves as dm
    ada, rex = dm.dancer("Ada"), dm.dancer("Rex")
    dm.dance(ada, [(0, "running_man"), (8, "charleston_kick")], end=16, bpm=124.874, fps=30, place=(-0.8, 0), facing=10)
    dm.couple(ada, rex, "salsa", start=16, end=32, bpm=124.874, fps=30)

Beats are the song's own, so frame = first_frame + beat * 60 / bpm * fps. Poses are
keyed on every frame (linear), so motion blur sees the true path. Clips loop.
place is metres on Blender's floor (x, y); facing 0 looks toward -Y, degrees, counter-clockwise.

    python3 -m blender.dance_moves list
"""
from __future__ import annotations

import base64
import json
import math
import os
import sys
import xml.etree.ElementTree as ET

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, "web", "data")
_cache = {}


def _json(name):
    if name not in _cache:
        with open(os.path.join(DATA, name)) as f:
            _cache[name] = json.load(f)
    return _cache[name]


def clips():
    """id -> clip record, captured first."""
    return {c["id"]: c for c in _json("captured.json")["clips"] + _json("evolved.json")["clips"]}


def _open(clip_id, who):
    """(beats, poses per beat, positions[n,3], quaternions[n,23,4] as x y z w)."""
    key = (clip_id, who)
    if key not in _cache:
        table = clips()
        if clip_id not in table:
            raise KeyError(f"no such move: {clip_id}. Known: {', '.join(table)}")
        c = table[clip_id]["dancers"][who]
        p = np.frombuffer(base64.b64decode(c["p"]), "<i2").reshape(-1, 3) / 1e4
        q = np.frombuffer(base64.b64decode(c["q"]), "<i2").reshape(len(p), -1, 4) / 32767
        _cache[key] = (c["beats"], c["PB"], p, q)
    return _cache[key]


def _slerp(a, b, t):
    """Row-wise slerp of [..., 4] arrays; t broadcasts over the leading axes."""
    d = (a * b).sum(-1, keepdims=True)
    b = np.where(d < 0, -b, b); d = np.clip(np.abs(d), 0, 1)
    w = np.arccos(d); s = np.sin(w); t = np.broadcast_to(np.asarray(t, float), d.shape)
    near = s < 1e-5; s = np.where(near, 1, s)
    out = np.where(near, a + (b - a) * t, (np.sin((1 - t) * w) * a + np.sin(t * w) * b) / s)
    return out / np.linalg.norm(out, axis=-1, keepdims=True)


def _mul(a, b):
    ax, ay, az, aw = np.moveaxis(a, -1, 0); bx, by, bz, bw = np.moveaxis(b, -1, 0)
    return np.stack([aw * bx + ax * bw + ay * bz - az * by, aw * by - ax * bz + ay * bw + az * bx,
                     aw * bz + ax * by - ay * bx + az * bw, aw * bw - ax * bx - ay * by - az * bz], -1)


def sample(clip_id, who, beats, centred=True):
    """Poses of a looping clip at an array of beats: positions[n,3], quaternions[n,23,4], X3D axes."""
    length, pb, p, q = _open(clip_id, who)
    x = (np.asarray(beats, float) % length) * pb; i = np.floor(x).astype(int) % len(p); j = (i + 1) % len(p); t = (x - np.floor(x))[:, None]
    P = p[i] + (p[j] - p[i]) * t
    if centred:
        P = P - np.array([(p[:, 0].min() + p[:, 0].max()) / 2, 0, (p[:, 2].min() + p[:, 2].max()) / 2])
    return P, _slerp(q[i], q[j], t[:, None])


def sequence(who, steps, beats, blend=0.5, centred=True):
    """steps: [(beat it starts, clip id)]. Neighbouring clips cross-fade over `blend` beats, centred on the change."""
    steps = sorted(steps); beats = np.asarray(beats, float); P = Q = None
    for k, (start, cid) in enumerate(steps):
        p, q = sample(cid, who, beats - start, centred)
        if P is None:
            P, Q = p, q; continue
        u = np.clip((beats - start + blend / 2) / max(blend, 1e-6), 0, 1); u = (u * u * (3 - 2 * u))[:, None]
        P, Q = P + (p - P) * u, _slerp(Q, q, u[:, None])
    return P, Q


# ------------------------------------------------------------------ Blender --
def dancer(who, stage=os.path.join(ROOT, "web", "stage-4.0.x3d"), smooth=True, subdivide=0):
    """The MakeHuman body, hair and clothes on the 146-joint HAnim armature. Returns the armature object."""
    import bpy
    from mathutils import Quaternion
    from .x3d_dance_blender import skin_shapes_from_x3d, x3d_to_b
    hum = next(h for h in ET.parse(stage).getroot().iter("HAnimHumanoid") if h.get("DEF") == f"{who}_humanoid")
    arm = bpy.data.armatures.new(f"{who}_HAnim"); ob = bpy.data.objects.new(who, arm)
    bpy.context.scene.collection.objects.link(ob); bpy.context.view_layer.objects.active = ob
    bpy.ops.object.mode_set(mode="EDIT")

    def grow(joint, parent):
        b = arm.edit_bones.new(joint.get("name")); b.head = x3d_to_b([float(v) for v in joint.get("center").split()])
        kids = [j for j in joint if j.tag == "HAnimJoint" and not j.get("USE")]
        tail = sum((x3d_to_b([float(v) for v in k.get("center").split()]) for k in kids), b.head * 0) / len(kids) if kids else b.head
        b.tail = tail if (tail - b.head).length > 0.01 else b.head + x3d_to_b((0, 0.03, 0)); b.parent = parent
        for k in kids:
            grow(k, b)
    for j in hum:
        if j.tag == "HAnimJoint" and j.get("containerField") == "skeleton":
            grow(j, None)
    bpy.ops.object.mode_set(mode="OBJECT")
    for mesh in skin_shapes_from_x3d(hum, ob, os.path.dirname(os.path.abspath(stage))):
        if smooth and "eye" not in mesh.name:  # eases the pinch that linear skinning leaves at elbows, knees and shoulders
            m = mesh.modifiers.new("Ease joints", "CORRECTIVE_SMOOTH"); m.factor = 0.5; m.iterations = 6; m.use_pin_boundary = True
        if subdivide:
            m = mesh.modifiers.new("Subdivide", "SUBSURF"); m.levels = 0; m.render_levels = subdivide
    for b in ob.pose.bones:
        b.rotation_mode = "QUATERNION"
    c = Quaternion((math.sqrt(0.5), math.sqrt(0.5), 0, 0))
    for name, (x, y, z, w) in _json("finger_curl.json")[who].items():
        if name in ob.pose.bones:
            r = ob.pose.bones[name].bone.matrix_local.to_quaternion(); ob.pose.bones[name].rotation_quaternion = r.inverted() @ (c @ Quaternion((w, x, y, z)) @ c.inverted()) @ r
    ob["x3d_dancer"] = who
    return ob


def _key(ob, P, Q, first):
    """Write one key a frame for the 23 dancing joints, straight into the action's curves."""
    import bpy
    names = _json("captured.json")["joints"]; n = len(P); frames = np.arange(first, first + n, dtype=float)
    ob.animation_data_create(); act = bpy.data.actions.new(f"{ob.name} dance"); ob.animation_data.action = act
    c = np.array([math.sqrt(0.5), 0, 0, math.sqrt(0.5)]); conj = np.array([-1, -1, -1, 1])

    def write(path, columns):
        for i in range(columns.shape[1]):
            fc = act.fcurve_ensure_for_datablock(ob, path, index=i); fc.keyframe_points.add(n)
            fc.keyframe_points.foreach_set("co", np.stack([frames, columns[:, i]], 1).ravel()); fc.keyframe_points.foreach_set("interpolation", np.full(n, 1, dtype=np.int32)); fc.update()
    for k, name in enumerate(names):
        # the ball of the foot is one joint in the library and five on the full skeleton
        for bone in ([f"{name[0]}_metatarsophalangeal_{i}" for i in range(1, 6)] if name.endswith("_toes") else [name]):
            if bone not in ob.pose.bones:
                continue
            r = ob.pose.bones[bone].bone.matrix_local.to_quaternion(); r = np.array([r.x, r.y, r.z, r.w])
            q = _mul(_mul(r * conj, _mul(_mul(c, Q[:, k]), c * conj)), r)
            for f in range(1, n):  # stay on one side of the sphere, or linear keys would swing the long way
                if (q[f] * q[f - 1]).sum() < 0:
                    q[f] = -q[f]
            write(f'pose.bones["{bone}"].rotation_quaternion', q[:, [3, 0, 1, 2]])
    m = np.array(ob.pose.bones["humanoid_root"].bone.matrix_local.to_3x3())
    write('pose.bones["humanoid_root"].location', np.stack([P[:, 0], -P[:, 2], P[:, 1]], 1) @ m)
    return act


def _stand(ob, place, facing):
    ob.location = (place[0], place[1], 0); ob.rotation_euler = (0, 0, math.radians(facing))


def _frames(start, end, bpm, fps, first_frame):
    a = round(start * 60 / bpm * fps); b = round(end * 60 / bpm * fps)
    return first_frame + a, np.arange(a, b + 1) / fps * bpm / 60


def dance(ob, steps, end, bpm, fps, start=None, place=(0, 0), facing=0, blend=0.5, late=0.0, first_frame=1):
    """steps [(beat, clip id)...] from the first of them to beat `end`. late: beats behind the music, for ripples through a crowd."""
    start = min(s for s, _ in steps) if start is None else start
    first, beats = _frames(start, end, bpm, fps, first_frame)
    P, Q = sequence(ob["x3d_dancer"], steps, beats - late, blend); _stand(ob, place, facing)
    return _key(ob, P, Q, first)


def couple(ada, rex, clip_id, start, end, bpm, fps, place=(0, 0), facing=0, first_frame=1):
    """A captured couple. They share one floor plan, so both get the same place and facing."""
    first, beats = _frames(start, end, bpm, fps, first_frame)
    for ob in (ada, rex):
        P, Q = sample(clip_id, ob["x3d_dancer"], beats - start, centred=False); _stand(ob, place, facing); _key(ob, P, Q, first)


def table():
    """One row a clip: id, kind, beats, how far it wanders (m), name."""
    rows = []
    for cid, c in clips().items():
        p = _open(cid, "Ada")[2]; far = float(np.hypot(np.ptp(p[:, 0]), np.ptp(p[:, 2])))
        rows.append((cid, c.get("kind") or ("couple" if c["pair"] else "captured"), c["beats"], round(far, 2), c["name"]))
    return rows


if __name__ == "__main__" and sys.argv[1:2] == ["list"]:
    for row in table():
        print("{:18}{:10}{:>3} beats {:>5} m  {}".format(*row))
