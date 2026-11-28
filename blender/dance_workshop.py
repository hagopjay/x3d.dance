"""The dance workshop: pose Ada and Rex by hand in Blender, with tools for the two kinds of locking and for popping.

A "Dance" tab in the 3D view's sidebar, for an HAnim armature imported by x3d-blender-io (146 joints; armature space
is the X3D humanoid frame, Y up, so a move's joint rotation q applies as B^-1 q B on a bone with rest rotation B):

  Perform move   key one of dance/moves.json's moves (t in beats, ZXY degrees) at the scene's BPM, from the current frame
  Pop            a popping hit on the selected joints: hold the old pose, snap past the new one, settle (3 frames)
  Lock           a locking freeze: hold the current pose exactly for N beats, then release
  Foot lock      find where each foot is planted and pin it there with IK (no foot slide)
  Check          foot slide while planted (cm) and how far the posed joints turned, against dance/limits.json

Launch with blender/workshop_launch.py (loads the stage through x3d-blender-io and registers this module).
"""
from __future__ import annotations

import json
import math
import re
from pathlib import Path

import bpy
from bpy.props import EnumProperty, FloatProperty, IntProperty
from mathutils import Matrix, Quaternion, Vector

REPO = Path(__file__).resolve().parents[1]
MOVES = json.loads((REPO / "dance" / "moves.json").read_text(encoding="utf-8"))["moves"]
LIMITS = json.loads((REPO / "dance" / "limits.json").read_text(encoding="utf-8"))
FEET = (("l", "l_knee", "l_talocrural"), ("r", "r_knee", "r_talocrural"))
LOCK_MARGIN_M = 0.015


def euler_zxy_quat(xd, yd, zd):
    """The quaternion web/src/math.js quatFromEuler(..., 'ZXY') makes (blender/x3d_dance_blender.py has the same)."""
    x, y, z = (math.radians(v) / 2 for v in (xd, yd, zd))
    sx, sy, sz, cx, cy, cz = math.sin(x), math.sin(y), math.sin(z), math.cos(x), math.cos(y), math.cos(z)
    return Quaternion((cx * cy * cz - sx * sy * sz, sx * cy * cz - cx * sy * sz,
                       cx * sy * cz + sx * cy * sz, cx * cy * sz + sx * sy * cz))


def frames_per_beat(scene):
    return scene.render.fps / scene.render.fps_base * 60.0 / max(scene.dance_bpm, 1.0)


def armature(context):
    ob = context.active_object
    if ob is not None and ob.type == "ARMATURE":
        return ob
    if ob is not None and ob.parent is not None and ob.parent.type == "ARMATURE":
        return ob.parent
    return next((o for o in context.scene.objects if o.type == "ARMATURE"), None)


def past(a, b, factor):
    """Rotation from a towards b, carried `factor` times as far (factor > 1 overshoots; slerp stops at 1)."""
    axis, angle = (a.inverted() @ b).to_axis_angle()
    return a @ Quaternion(axis, angle * factor)


def is_selected(pb):
    """Blender 5 keeps bone selection on the pose bone; 4.x on the bone."""
    return bool(getattr(pb, "select", None) if hasattr(pb, "select") else getattr(pb.bone, "select", False))


def to_bone(pb, q):
    """A rotation in armature space (the X3D humanoid frame) as the bone's local rotation."""
    B = pb.bone.matrix_local.to_quaternion()
    return B.inverted() @ q @ B


def key_rotation(pb, q, frame):
    pb.rotation_mode = "QUATERNION"
    pb.rotation_quaternion = q
    pb.keyframe_insert("rotation_quaternion", frame=frame, group=pb.name)


def rotation_at(ob, pb, frame):
    """The bone's keyed local rotation at a frame (rest if not keyed)."""
    action = ob.animation_data.action if ob.animation_data else None
    if action is None:
        return Quaternion()
    path = f'pose.bones["{pb.name}"].rotation_quaternion'
    curves = {c.array_index: c for c in _fcurves(action) if c.data_path == path}
    if len(curves) < 4:
        return pb.rotation_quaternion.copy()
    return Quaternion([curves[i].evaluate(frame) for i in range(4)]).normalized()


def _fcurves(action):
    curves = getattr(action, "fcurves", None)
    if curves is not None and len(curves):
        return list(curves)
    try:
        return [c for layer in action.layers for strip in layer.strips for bag in strip.channelbags for c in bag.fcurves]
    except Exception:
        return []


def rotation_before(ob, pb, frame):
    """The pose a joint held before a frame: the value of its last key earlier than the frame, or rest if it has none.
    (Evaluating the curve would extrapolate a later key backwards: a joint first keyed at the hit would seem to have
    always been there.)"""
    action = ob.animation_data.action if ob.animation_data else None
    path = f'pose.bones["{pb.name}"].rotation_quaternion'
    curves = {c.array_index: c for c in (_fcurves(action) if action else []) if c.data_path == path}
    if len(curves) < 4:
        return Quaternion()
    earlier = [k.co[0] for k in curves[0].keyframe_points if k.co[0] < frame - 0.5]
    if not earlier:
        return Quaternion()
    last = max(earlier)
    return Quaternion([curves[i].evaluate(last) for i in range(4)]).normalized()


def animated_bones(ob):
    action = ob.animation_data.action if ob.animation_data else None
    names = set()
    for c in (_fcurves(action) if action else []):
        m = re.match(r'pose\.bones\["(.+)"\]\.rotation_quaternion', c.data_path)
        if m:
            names.add(m.group(1))
    return names


def chosen(ob, names_text):
    """The joints an operator works on: the ones named (scripting), else the selected ones."""
    if names_text.strip():
        return [ob.pose.bones[n.strip()] for n in names_text.split(",") if n.strip() in ob.pose.bones]
    return [pb for pb in ob.pose.bones if is_selected(pb)]


def clear_between(ob, bone_names, start, end):
    """Delete the rotation keys of these bones strictly between two frames (a hold or a hit owns that span)."""
    action = ob.animation_data.action if ob.animation_data else None
    if action is None:
        return 0
    removed = 0
    for c in _fcurves(action):
        if not any(c.data_path == f'pose.bones["{n}"].rotation_quaternion' for n in bone_names):
            continue
        inside = [i for i, k in enumerate(c.keyframe_points) if start + 0.01 < k.co[0] < end - 0.01]
        for i in reversed(inside):          # by index, last first: removing one shifts the ones after it
            c.keyframe_points.remove(c.keyframe_points[i])
            removed += 1
        c.update()
    return removed


def set_interpolation(ob, bone_names, frames, kind):
    action = ob.animation_data.action if ob.animation_data else None
    if action is None:
        return
    for c in _fcurves(action):
        if not any(c.data_path.startswith(f'pose.bones["{n}"]') for n in bone_names):
            continue
        for kp in c.keyframe_points:
            if any(abs(kp.co[0] - f) < 0.01 for f in frames):
                kp.interpolation = kind


# -- A tidy skeleton: body bones to pose, fingers, toes and face tucked away ------------------------------------------

BODY_BONES = re.compile(r"^(humanoid_root|sacroiliac|[lr]_(hip|knee|talocrural|sternoclavicular|acromioclavicular|"
                        r"shoulder|elbow|radiocarpal)|v[lct]\d+|skullbase)$")


def tidy_skeleton(ob, show_detail=False):
    """Body joints in a visible bone collection, the 80-odd short ones (fingers, toes, eyes, face) in a hidden one,
    drawn as thin sticks behind the skin: an HAnim LOA-4 skeleton drawn whole looks like claws."""
    arm = ob.data
    body = arm.collections.get("Body") or arm.collections.new("Body")
    detail = arm.collections.get("Fingers, toes, face") or arm.collections.new("Fingers, toes, face")
    for bone in arm.bones:
        target = body if BODY_BONES.match(bone.name) else detail
        target.assign(bone)
        (detail if target is body else body).unassign(bone)
    detail.is_visible = show_detail
    arm.display_type = "STICK"
    ob.show_in_front = False
    return len(body.bones), len(detail.bones)


def _show_detail(self, context):
    for ob in context.scene.objects:
        if ob.type == "ARMATURE" and ob.data.collections.get("Fingers, toes, face"):
            ob.data.collections["Fingers, toes, face"].is_visible = self.dance_show_detail


# -- Perform move ------------------------------------------------------------------------------------------------------

def perform(ob, move, frame0, fpb, mirror=False):
    """Key a move on an armature from frame0; returns the frame after it. Joints a move names anywhere are keyed at
    every key (rest where a key does not name them), so the move starts and ends where it says."""
    pbs = ob.pose.bones
    joints = sorted({j for k in move["keys"] for j in k["pose"] if j != "root"})
    swap = (lambda n: ("r_" + n[2:]) if n.startswith("l_") else ("l_" + n[2:]) if n.startswith("r_") else n) if mirror \
        else (lambda n: n)
    root = pbs.get("humanoid_root")
    for key in move["keys"]:
        frame = frame0 + key["t"] * fpb
        for j in joints:
            name = swap(j)
            if name not in pbs:
                continue
            x, y, z = key["pose"].get(j, (0.0, 0.0, 0.0))
            if mirror:                       # mirror across the humanoid's sagittal plane (X): negate Y and Z turns
                y, z = -y, -z
            key_rotation(pbs[name], to_bone(pbs[name], euler_zxy_quat(x, y, z)), frame)
        if root is not None and "root" in key["pose"]:
            dx, dy, dz, yaw = key["pose"]["root"]
            if mirror:
                dx, yaw = -dx, -yaw
            B = root.bone.matrix_local.to_3x3()
            root.location = B.inverted() @ Vector((dx, dy, dz))
            root.keyframe_insert("location", frame=frame, group=root.name)
            key_rotation(root, to_bone(root, Quaternion((0, 1, 0), math.radians(yaw))), frame)
    return frame0 + move["beats"] * fpb


def move_items(self, context):
    return [(m["id"], f"{m['name']}  ({m['family']}, {m['beats']} beats)", m.get("note", "")) for m in MOVES]


class DANCE_OT_perform(bpy.types.Operator):
    """Key the chosen move on the active dancer from the current frame, at the scene's BPM"""
    bl_idname = "dance.perform"
    bl_label = "Perform move"
    bl_options = {"REGISTER", "UNDO"}
    mirror: bpy.props.BoolProperty(name="Mirror", default=False)

    def execute(self, context):
        ob = armature(context)
        if ob is None:
            self.report({"ERROR"}, "no HAnim armature")
            return {"CANCELLED"}
        move = next(m for m in MOVES if m["id"] == context.scene.dance_move)
        scene = context.scene
        end = perform(ob, move, scene.frame_current, frames_per_beat(scene), self.mirror)
        scene.frame_end = max(scene.frame_end, int(math.ceil(end)))
        scene.frame_set(int(round(end)))
        self.report({"INFO"}, f"{move['name']}: frames {scene.frame_current - int(move['beats'] * frames_per_beat(scene))}"
                              f" to {int(end)}")
        return {"FINISHED"}


# -- Pop (popping: a muscle hit) -------------------------------------------------------------------------------------

def pop_at(ob, f, bones, strength):
    """A popping hit at frame f on these pose bones: the old pose held until f-1, past the keyed pose on f, settled
    on f+2."""
    over = 1.0 + strength
    targets = {pb.name: rotation_at(ob, pb, f) for pb in bones}       # the keyed pose (pose, press I, then Pop)
    befores = {pb.name: rotation_before(ob, pb, f) for pb in bones}
    clear_between(ob, [pb.name for pb in bones], f - 3, f + 3)      # the hit owns these frames
    for pb in bones:
        target, before = targets[pb.name], befores[pb.name]
        key_rotation(pb, before, f - 1)                              # hold: nothing moves until the hit
        key_rotation(pb, past(before, target, over), f)              # the hit lands past the pose
        key_rotation(pb, target, f + 2)                              # and settles
    set_interpolation(ob, [pb.name for pb in bones], (f - 1,), "LINEAR")   # one-frame snap


def lock_at(ob, f, end, extra=()):
    """A locking freeze from f to end: every animated joint (and any named) held exactly. Returns the joints."""
    names = sorted(animated_bones(ob) | set(extra))
    held = {n: rotation_at(ob, ob.pose.bones[n], f) for n in names}
    clear_between(ob, names, f, end)                                # nothing moves inside the freeze
    for n in names:
        key_rotation(ob.pose.bones[n], held[n], f)
        key_rotation(ob.pose.bones[n], held[n], end)
    set_interpolation(ob, names, (f,), "CONSTANT")
    return names

class DANCE_OT_pop(bpy.types.Operator):
    """A popping hit on the selected joints at the current frame: hold the old pose one frame before, snap past the
    new pose on the frame, settle two frames later (the contract-and-release of popping)"""
    bl_idname = "dance.pop"
    bl_label = "Pop"
    bl_options = {"REGISTER", "UNDO"}
    bones: bpy.props.StringProperty(name="Joints", default="", description="comma-separated joints (else the selected)")

    def execute(self, context):
        ob = armature(context)
        scene = context.scene
        f = scene.frame_current
        picked = chosen(ob, self.bones)
        bones = picked or [pb for pb in ob.pose.bones if rotation_at(ob, pb, f).angle > 1e-4]
        pop_at(ob, f, bones, scene.dance_pop_strength)
        self.report({"INFO"}, f"pop on {len(bones)} joint(s) at frame {f}")
        return {"FINISHED"}


# -- Lock (locking: a freeze) ---------------------------------------------------------------------------------------

class DANCE_OT_lock(bpy.types.Operator):
    """A locking freeze: hold the pose at the current frame exactly for the chosen number of beats, then release"""
    bl_idname = "dance.lock"
    bl_label = "Lock (freeze)"
    bl_options = {"REGISTER", "UNDO"}
    bones: bpy.props.StringProperty(name="Joints", default="", description="comma-separated joints (else every animated one)")

    def execute(self, context):
        ob = armature(context)
        scene = context.scene
        f = scene.frame_current
        end = f + scene.dance_lock_beats * frames_per_beat(scene)
        names = lock_at(ob, f, end, [pb.name for pb in chosen(ob, self.bones)])
        self.report({"INFO"}, f"locked {len(names)} joint(s), frames {f} to {int(end)}")
        return {"FINISHED"}


# -- Foot lock (no foot slide) --------------------------------------------------------------------------------------

def foot_tracks(obs, frames):
    """Every ankle of every dancer, in one pass over the timeline: {(dancer name, ankle bone): [world position]}.

    Only bones are measured, so the skinned meshes (16,824 vertices per part) are paused meanwhile: stepping the
    timeline then costs the armatures' pose and IK, not the skins. The cursor shows the progress."""
    scene = bpy.context.scene
    paused = [m for o in scene.objects if o.type == "MESH" for m in o.modifiers
              if m.type == "ARMATURE" and m.show_viewport]
    for m in paused:
        m.show_viewport = False
    wm = bpy.context.window_manager
    wm.progress_begin(0, len(frames))
    out = {(o.name, a): [] for o in obs for _s, _k, a in FEET if a in o.pose.bones}
    try:
        for i, f in enumerate(frames):
            scene.frame_set(f)
            for (name, ankle), track in out.items():
                ob = scene.objects[name]
                track.append((ob.matrix_world @ ob.pose.bones[ankle].head).copy())
            if i % 25 == 0:
                wm.progress_update(i)
    finally:
        for m in paused:
            m.show_viewport = True
        wm.progress_end()
    return out


def foot_track(ob, foot_bone, frames, depsgraph=None):
    return foot_tracks([ob], frames)[(ob.name, foot_bone)]


def planted_spans(track, floor, height=0.035, speed=0.012, shortest=2):
    """Frames where the foot is near the floor and barely moving: (start, end) index pairs."""
    spans, start = [], None
    for i, p in enumerate(track):
        moving = i > 0 and (p.xy - track[i - 1].xy).length > speed
        down = p.z - floor < height
        if down and not moving:
            start = i if start is None else start
        elif start is not None:
            if i - start >= shortest:
                spans.append((start, i - 1))
            start = None
    if start is not None and len(track) - start >= shortest:
        spans.append((start, len(track) - 1))
    return spans


class DANCE_OT_foot_lock(bpy.types.Operator):
    """Find where each foot is planted over the timeline and pin it there with IK: a target empty per foot keyed to
    the planted spot, the knee's IK influence keyed on while planted and off while the foot travels"""
    bl_idname = "dance.foot_lock"
    bl_label = "Foot lock"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        ob = armature(context)
        scene = context.scene
        frames = list(range(scene.frame_start, scene.frame_end + 1))
        report = []
        for _side, knee, _ankle in FEET:                     # measure the feet as danced, without an old lock
            if knee in ob.pose.bones:
                for c in [c for c in ob.pose.bones[knee].constraints if c.name == "Dance foot lock"]:
                    ob.pose.bones[knee].constraints.remove(c)
        tracks = foot_tracks([ob], frames)
        for side, knee, ankle in FEET:
            if knee not in ob.pose.bones:
                continue
            track = tracks[(ob.name, ankle)]
            # lock below the kit's planted line plus a margin: pinning a foot low moves the 20th-percentile line, so
            # the locked frames must cover every frame the witness will call planted, and the blends happen above it
            spans = planted_spans(track, planted_height(track) + LOCK_MARGIN_M, height=0.0, speed=1.0)
            name = f"{ob.name}_{side}_foot_lock"
            target = bpy.data.objects.get(name) or bpy.data.objects.new(name, None)
            if target.name not in scene.collection.objects and not target.users_collection:
                scene.collection.objects.link(target)
            target.empty_display_type, target.empty_display_size = "SPHERE", 0.05
            target.animation_data_clear()
            ik = ob.pose.bones[knee].constraints.new("IK")
            ik.name, ik.target, ik.chain_count = "Dance foot lock", target, 2
            # a schedule per frame, so neighbouring spans cannot overwrite each other's keys: full strength from the
            # frame before touchdown (still in the air, so the blend never happens on the ground) to the last planted
            # frame, half a frame either side of that; a frame claimed by two spans goes to the stronger claim
            inf, spot = [0.0] * len(frames), [None] * len(frames)
            for a, b in spans:
                for i in range(a, b + 1):
                    inf[i], spot[i] = 1.0, track[a]
            for a, b in spans:
                for i, v, at in ((a - 1, 1.0, track[a]), (a - 2, 0.5, track[a]), (b + 1, 0.5, track[a])):
                    if 0 <= i < len(frames) and v > inf[i]:
                        inf[i], spot[i] = v, at
            last = None
            for i, f in enumerate(frames):
                ik.influence = inf[i]
                ik.keyframe_insert("influence", frame=f)
                if spot[i] is not None and spot[i] is not last:
                    target.location = spot[i]
                    target.keyframe_insert("location", frame=f)
                    last = spot[i]
            for fc in _fcurves(target.animation_data.action):     # the spot jumps between spans, never drifts
                for kp in fc.keyframe_points:
                    kp.interpolation = "CONSTANT"
            for fc in _fcurves(ob.animation_data.action):
                if fc.data_path == f'pose.bones["{knee}"].constraints["Dance foot lock"].influence':
                    for kp in fc.keyframe_points:
                        kp.interpolation = "LINEAR"
            report.append(f"{side}: {len(spans)} planted span(s)")
        scene.frame_set(frames[0])
        self.report({"INFO"}, "; ".join(report) or "no feet found")
        return {"FINISHED"}


# -- Check ----------------------------------------------------------------------------------------------------------

def planted_height(track):
    """The kit's planted line (web/src/witness.js, contact.foot_slide_mm): the ankle's 20th-percentile height + 1 cm."""
    heights = sorted(p.z for p in track)
    return heights[int(0.2 * (len(heights) - 1))] + 0.01


def foot_slide_mm(ob, frames, tape=None):
    """contact.foot_slide_mm exactly as the kit's witness measures it: over the frame pairs where the ankle is below its
    planted line on both frames, the mean horizontal travel per frame, in mm (limit: dance/limits.json
    slide_mm_per_frame). Blender's Z is the kit's Y, so horizontal is Blender's XY."""
    out = {}
    tracks = ({(ob.name, a): t for a, t in tape["p"].items()} if tape is not None else foot_tracks([ob], frames))
    for side, _knee, ankle in FEET:
        if ankle not in ob.pose.bones:
            continue
        track = tracks[(ob.name, ankle)]
        line = planted_height(track)
        travel, pairs = 0.0, 0
        for i in range(1, len(track)):
            if track[i].z < line and track[i - 1].z < line:
                travel += (track[i].xy - track[i - 1].xy).length
                pairs += 1
        out[side] = round(travel / pairs * 1000, 2) if pairs else 0.0
    return out

class DANCE_OT_check(bpy.types.Operator):
    """Measure foot slide while planted and the largest joint turn on the timeline"""
    bl_idname = "dance.check"
    bl_label = "Check"

    def execute(self, context):
        ob = armature(context)
        scene = context.scene
        frames = list(range(scene.frame_start, scene.frame_end + 1))
        slide = foot_slide_mm(ob, frames)
        widest = (0.0, "", 0)
        for f in frames[::2]:
            scene.frame_set(f)
            for pb in ob.pose.bones:
                a = math.degrees(pb.rotation_quaternion.angle) if pb.rotation_mode == "QUATERNION" else 0.0
                if a > widest[0]:
                    widest = (a, pb.name, f)
        scene.frame_set(frames[0])
        limit = LIMITS.get("slide_mm_per_frame")
        worst = max(slide.values(), default=0.0)
        verdict = "" if limit is None else (f" PASS (limit {limit})" if worst <= limit else f" FAIL (limit {limit})")
        scene["dance_last_check"] = json.dumps({"foot_slide_mm_per_frame": slide, "verdict": verdict.strip(),
                                                "widest_turn": [round(widest[0], 1), widest[1], widest[2]]})
        self.report({"INFO"}, f"foot slide {slide} mm/frame{verdict}; widest turn {widest[0]:.0f} deg at {widest[1]} "
                              f"f{widest[2]}")
        return {"FINISHED"}


# -- Music and choreography -------------------------------------------------------------------------------------

ARC = (("groove",), ("groove", "step"), ("step", "footwork"), ("arms", "isolation"),
       ("footwork", "travel", "turn"), ("arms", "isolation", "hit"))
ARMS = ("l_shoulder", "l_elbow", "l_radiocarpal", "r_shoulder", "r_elbow", "r_radiocarpal")
PHRASE = 8


def load_music(scene, path):
    """Beat-track a song (blender/beats.py) and put it on the scene's sequencer from frame 1; the timeline becomes the
    song's length and plays in sync with it."""
    import sys as _sys
    _sys.path.insert(0, str(Path(__file__).resolve().parent))
    import beats
    info = beats.analyse(path)
    fps = scene.render.fps / scene.render.fps_base
    scene.dance_bpm = info["bpm"]
    scene["dance_music"] = json.dumps({k: v for k, v in info.items() if k != "beats"})
    sed = scene.sequence_editor_create()
    for s in [s for s in sed.strips if s.type == "SOUND"]:
        sed.strips.remove(s)
    sed.strips.new_sound("Music", str(path), channel=1, frame_start=1)
    scene.sync_mode = "AUDIO_SYNC"
    scene.frame_start, scene.frame_end = 1, int(info["seconds"] * fps)
    return info


def neutral_hold(ob, joints, frame):
    """Key joints a move does not use at rest at a frame, so nothing drifts in from a neighbouring move."""
    for name in joints:
        if name in ob.pose.bones:
            key_rotation(ob.pose.bones[name], Quaternion(), frame)


FAMILY_NAMES = ("groove", "step", "footwork", "arms", "isolation", "travel", "turn", "hit", "social")
LOWER = ("humanoid_root", "sacroiliac", "vl5", "l_hip", "r_hip", "l_knee", "r_knee", "l_talocrural", "r_talocrural")
SYNONYMS = {"arm": "arms", "arms": "arms", "hands": "arms", "footwork": "footwork", "feet": "footwork", "foot": "footwork",
            "kicks": "footwork", "travel": "travel", "travelling": "travel", "traveling": "travel", "skate": "travel",
            "spin": "turn", "spins": "turn", "turns": "turn", "turn": "turn", "hit": "hit", "hits": "hit",
            "freezes": "hit", "groove": "groove", "grooves": "groove", "bounce": "groove", "isolation": "isolation",
            "isolations": "isolation", "rolls": "isolation", "steps": "step", "step": "step", "social": "social",
            "check-ins": "social", "checkins": "social"}


def apply_pointers(coach, text):
    """Plain-words coaching: 'more arms, less travel, pop more, laid back, smooth'. Returns what was understood."""
    said = []
    for raw in re.split(r"[,.;\n]+| and ", text.lower()):
        words = raw.split()
        if not words:
            continue
        phrase = " ".join(words)
        up = any(w in ("more", "lots", "extra", "bigger", "up", "higher") for w in words)
        down = any(w in ("less", "fewer", "no", "lower", "down", "calmer") for w in words)
        family = next((SYNONYMS[w] for w in words if w in SYNONYMS), None)
        if family and (up or down):
            name = f"w_{family}"
            setattr(coach, name, max(0.0, min(3.0, getattr(coach, name) * (1.8 if up else 0.4) + (0.2 if up else 0.0))))
            said.append(f"{'more' if up else 'less'} {family} ({getattr(coach, name):.1f})")
        elif "pop" in phrase:
            coach.pops = max(0, min(6, coach.pops + (-coach.pops if "no " in f"{phrase} " else -1 if down else 1)))
            said.append(f"pops per phrase {coach.pops}")
        elif "lock" in phrase or "freeze" in phrase:
            coach.locks = max(0, min(4, coach.locks + (-1 if down else 1)))
            said.append(f"locks per phrase {coach.locks}")
        elif any(w in phrase for w in ("energy", "hype", "hard", "wild", "chill", "calm", "soft", "relax")):
            hot = up or any(w in phrase for w in ("hype", "hard", "wild"))
            coach.energy = max(0.1, min(1.0, coach.energy + (0.2 if hot else -0.2)))
            said.append(f"energy {coach.energy:.2f}")
        elif "laid back" in phrase or "behind" in phrase or "lazy" in phrase:
            coach.pocket_ms = min(80.0, coach.pocket_ms + 30.0)
            said.append(f"pocket +{coach.pocket_ms:.0f} ms (behind the beat)")
        elif "push" in phrase or "ahead" in phrase or "on top" in phrase:
            coach.pocket_ms = max(-80.0, coach.pocket_ms - 30.0)
            said.append(f"pocket {coach.pocket_ms:.0f} ms (ahead of the beat)")
        elif any(w in phrase for w in ("smooth", "flow", "blend", "melt")):
            coach.smooth = min(1.0, coach.smooth + 0.4)
            said.append(f"smooth {coach.smooth:.1f}")
        elif any(w in phrase for w in ("sharp", "crisp", "snappy")):
            coach.smooth = 0.0
            said.append("sharp transitions")
        elif any(w in phrase for w in ("follow", "mirror", "copy", "together", "unison")):
            coach.follow = min(1.0, coach.follow + 0.3)
            said.append(f"follow {coach.follow:.1f}")
        elif any(w in phrase for w in ("independent", "own thing", "solo", "freestyle")):
            coach.follow = max(0.0, coach.follow - 0.3)
            said.append(f"follow {coach.follow:.1f}")
    return said


def blended(base, top):
    """A move with the legs (and root) of `base` and the arms, spine and head of `top`, timed to `base`: the top
    move's poses are sampled at the same share of its length (joint angles interpolated)."""
    def sample(move, share):
        keys = move["keys"]
        t = share * move["beats"]
        for a, b in zip(keys, keys[1:]):
            if a["t"] <= t <= b["t"]:
                f = 0.0 if b["t"] == a["t"] else (t - a["t"]) / (b["t"] - a["t"])
                joints = set(a["pose"]) | set(b["pose"])
                return {j: [x + (y - x) * f for x, y in zip(a["pose"].get(j, [0, 0, 0, 0][:3 if j != "root" else 4]),
                                                            b["pose"].get(j, [0, 0, 0, 0][:3 if j != "root" else 4]))]
                        for j in joints}
        return dict(keys[-1]["pose"])
    keys = []
    for k in base["keys"]:
        upper = {j: v for j, v in sample(top, k["t"] / base["beats"]).items() if j not in LOWER and j != "root"}
        lower = {j: v for j, v in k["pose"].items() if j in LOWER or j == "root"}
        keys.append({"t": k["t"], "pose": {**lower, **upper}})
    return {**base, "id": f"{base['id']}+{top['id']}", "name": f"{base['name']} + {top['name']}", "keys": keys,
            "family": top["family"] if top["family"] in ("arms", "isolation", "hit") else base["family"],
            "accents": top.get("accents") or base.get("accents"), "energy": max(base["energy"], top["energy"])}


def choreograph(scene, lead, partner, first_beat_s, seed=1):
    """An 8-count routine for two dancers on the song's beat grid, shaped by each dancer's coach.

    Each dancer opens with their coach's progression (moves in order, a step can blend two moves), then freestyles:
    phrases follow an energy arc (ARC) and moves are drawn by the coach's family weights and energy; every fourth
    phrase opens with a check-in and the last ends on a hit. The partner mirrors the lead as often as its coach's
    'follow' says. Pops land on arm and isolation accents and locks on hits and points, up to the coach's count per
    phrase; 'pocket' shifts a dancer behind or ahead of the beat; 'smooth' lets one move melt into the next.
    Returns {dancer name: [(phrase, beat, move id)]}."""
    import random
    rng = random.Random(seed)
    fps = scene.render.fps / scene.render.fps_base
    fpb = frames_per_beat(scene)
    f0 = 1 + first_beat_s * fps
    total_beats = int((scene.frame_end - f0) / fpb)
    phrases = max(1, total_beats // PHRASE)
    by_id = {m["id"]: m for m in MOVES}
    by_family = {}
    for m in MOVES:
        by_family.setdefault(m["family"], []).append(m)
    every = sorted({j for m in MOVES for k in m["keys"] for j in k["pose"] if j != "root"})
    for ob in (lead, partner):
        ob.animation_data_clear()
        for pb in ob.pose.bones:
            pb.rotation_mode = "QUATERNION"
            pb.rotation_quaternion = Quaternion()
            pb.location = (0, 0, 0)

    def pick(coach, families, left, last, phrase, beat):
        if phrase % 4 == 0 and beat == 0:
            pool = by_family["social"]
        elif phrase == phrases - 1 and left == 2:
            pool = by_family["hit"]
        else:
            pool = [m for m in MOVES if m["family"] not in ("social", "hit") or getattr(coach, f"w_{m['family']}") > 1.2]
        pool = [m for m in pool if m["beats"] <= left] or [m for m in by_family["groove"] if m["beats"] <= left]
        weights = []
        for m in pool:
            w = getattr(coach, f"w_{m['family']}", 1.0) * math.exp(-((m["energy"] - coach.energy) / 0.3) ** 2)
            w *= 2.0 if m["family"] in families else 1.0
            w *= 0.3 if m is last else 1.0
            weights.append(max(w, 1e-4))
        return rng.choices(pool, weights)[0]

    def place(ob, coach, move, start, mirror, phrase, budget):
        shift = coach.pocket_ms / 1000.0 * fps
        start += shift
        used = {j for k in move["keys"] for j in k["pose"] if j != "root"}
        if mirror:
            used = {("r_" + j[2:]) if j.startswith("l_") else ("l_" + j[2:]) if j.startswith("r_") else j for j in used}
        rest = [j for j in every if j not in used]
        keyed = move if coach.smooth <= 0 else {**move, "keys": [k for k in move["keys"] if k["t"] > 0] or move["keys"]}
        if coach.smooth <= 0:
            neutral_hold(ob, rest, start)
        perform(ob, keyed, start + (coach.smooth * fpb * 0.5 if coach.smooth > 0 else 0), fpb,
                mirror=mirror and move.get("mirrorable", True))
        neutral_hold(ob, rest, start + move["beats"] * fpb)
        accent = start + (move.get("accents") or [move["beats"] / 2])[0] * fpb
        if move["family"] in ("arms", "isolation") and budget["pops"][phrase] < coach.pops:
            pop_at(ob, int(round(accent)), [ob.pose.bones[j] for j in ARMS if j in ob.pose.bones], scene.dance_pop_strength)
            budget["pops"][phrase] += 1
        if (move["family"] == "hit" or move["id"].startswith("point")) and budget["locks"][phrase] < coach.locks:
            lock_at(ob, int(round(accent)), start + move["beats"] * fpb)
            budget["locks"][phrase] += 1

    plans, lead_steps = {}, {}
    for ob, leading in ((lead, True), (partner, False)):
        coach = ob.dance_coach
        queue = [(item.move, item.blend) for item in coach.progression]
        budget = {"pops": [0] * phrases, "locks": [0] * phrases}
        plan, last, beat_cursor = [], None, 0
        while beat_cursor < phrases * PHRASE:
            phrase, beat = divmod(beat_cursor, PHRASE)
            left = PHRASE - beat
            mirror = False
            if queue and by_id.get(queue[0][0], {"beats": 99})["beats"] <= left:
                move_id, blend_id = queue.pop(0)
                move = by_id[move_id]
                if blend_id and blend_id != "NONE" and blend_id in by_id:
                    move = blended(move, by_id[blend_id])
            elif not leading and beat_cursor in lead_steps and rng.random() < coach.follow:
                move, mirror = lead_steps[beat_cursor], True
                if move["beats"] > left:
                    move = pick(coach, ARC[phrase % len(ARC)], left, last, phrase, beat)
            else:
                move = pick(coach, ARC[phrase % len(ARC)], left, last, phrase, beat)
            start = f0 + beat_cursor * fpb
            place(ob, coach, move, start, mirror, phrase, budget)
            if leading:
                lead_steps[beat_cursor] = move
            plan.append((phrase, beat, move["id"] + (" (mirrored)" if mirror else "")))
            last = move
            beat_cursor += move["beats"]
        plans[ob.name] = plan
        ob["dance_budget"] = json.dumps(budget)
    return plans


def insights(ob, plan, frames, tape=None, music=None):
    """What a dancer did, in a few numbers: family mix, average energy, pops, locks, foot slide."""
    by_id = {m["id"]: m for m in MOVES}
    fams, energies = {}, []
    for _p, _b, label in plan:
        ids = label.replace(" (mirrored)", "").split("+")
        move = by_id.get(ids[-1]) or by_id.get(ids[0])
        if move:
            fams[move["family"]] = fams.get(move["family"], 0) + 1
            energies.append(move["energy"])
    budget = json.loads(ob.get("dance_budget", "{}") or "{}")
    total = sum(fams.values()) or 1
    top = sorted(fams.items(), key=lambda kv: -kv[1])[:3]
    info = {"moves": len(plan), "mix": {f: round(n / total * 100) for f, n in top},
            "energy": round(sum(energies) / max(1, len(energies)), 2),
            "pops": sum(budget.get("pops", [])), "locks": sum(budget.get("locks", [])),
            "foot_slide_mm_per_frame": foot_slide_mm(ob, frames, tape)}
    if tape is not None:
        scene = bpy.context.scene
        info["witness"] = witness(tape, plan, scene.render.fps / scene.render.fps_base, music or {})
    return info


# -- the kit's witness, measured on the Blender dancers ----------------------------------------------------------------
# Same instruments and limits as web/src/witness.js (dance/limits.json); Blender is Z up where the kit is Y up.
MAJOR = ("sacroiliac", "vl5", "vt6", "skullbase", "l_shoulder", "r_shoulder", "l_elbow", "r_elbow", "l_hip", "r_hip",
         "l_knee", "r_knee")
POINTS = ("sacroiliac", "vt6", "l_radiocarpal", "r_radiocarpal", "l_talocrural", "r_talocrural")


def pct(values, p):
    s = sorted(values)
    return s[min(len(s) - 1, max(0, round(p * (len(s) - 1))))]


def local_rotation(pb):
    """The joint's rotation from rest as evaluated (keys, IK and other constraints included)."""
    if pb.parent is None:
        return (pb.bone.matrix_local.inverted() @ pb.matrix).to_quaternion()
    rest = pb.parent.bone.matrix_local.inverted() @ pb.bone.matrix_local
    return ((pb.parent.matrix @ rest).inverted() @ pb.matrix).to_quaternion()


def body_tape(obs, frames):
    """One pass over the timeline for every dancer: world positions of POINTS and local rotations of MAJOR joints.
    The skinned meshes are paused meanwhile (only bones are measured); the cursor shows progress."""
    scene = bpy.context.scene
    paused = [m for o in scene.objects if o.type == "MESH" for m in o.modifiers
              if m.type == "ARMATURE" and m.show_viewport]
    for m in paused:
        m.show_viewport = False
    wm = bpy.context.window_manager
    wm.progress_begin(0, len(frames))
    tape = {o.name: {"p": {j: [] for j in POINTS if j in o.pose.bones},
                     "q": {j: [] for j in MAJOR if j in o.pose.bones}} for o in obs}
    try:
        for i, f in enumerate(frames):
            scene.frame_set(f)
            for o in obs:
                t = tape[o.name]
                for j, track in t["p"].items():
                    track.append((o.matrix_world @ o.pose.bones[j].head).copy())
                for j, track in t["q"].items():
                    track.append(local_rotation(o.pose.bones[j]))
            if i % 25 == 0:
                wm.progress_update(i)
    finally:
        for m in paused:
            m.show_viewport = True
        wm.progress_end()
    return tape


def witness(tape, plan, fps, music):
    """The kit's checks on one dancer's tape: [(name, value, cmp, limit, status, instrument)]."""
    out = []
    P, Q = tape["p"], tape["q"]
    n = len(P["sacroiliac"])
    dt = 1.0 / fps

    def R(name, value, cmp, limit, instrument):
        ok = value >= limit if cmp == ">=" else value <= limit
        out.append((name, round(value, 4), cmp, limit, "pass" if ok else "fail", instrument))

    pz = [p.z for p in P["sacroiliac"]]
    R("groove.bounce_cm", (pct(pz, 0.95) - pct(pz, 0.05)) / 2 * 100, ">=", LIMITS["groove_bounce_cm"],
      "pelvis height p95-p5 / 2")
    knee = sum(math.degrees(Q["l_knee"][i].angle) + math.degrees(Q["r_knee"][i].angle) for i in range(n)) / (2 * n)
    R("groove.knee_deg", knee, ">=", LIMITS["groove_knee_deg"], "mean knee rotation from rest (constraints included)")
    if music.get("bpm"):
        period, first = 60.0 / music["bpm"], music.get("first_beat_s", 0.0)
        mean = sum(pz) / n
        cx = cy = e2 = 0.0
        for i, z in enumerate(pz):
            y, ph = z - mean, ((i * dt - first) / period) % 1.0
            cx += y * math.cos(2 * math.pi * ph)
            cy += y * math.sin(2 * math.pi * ph)
            e2 += y * y
        conc = math.sqrt(2) * math.hypot(cx, cy) / math.sqrt(n * e2 or 1)
        R("musicality.bounce_on_beat", conc, ">=", LIMITS["musicality_conc"],
          "beat-rate concentration of pelvis height")
        out[-1] = out[-1] + (round(((math.atan2(cy, cx) / (2 * math.pi) + 1.5) % 1) - 0.5, 3),)

    def jerk(track):
        v = [((track[i] - 3 * track[i - 1] + 3 * track[i - 2] - track[i - 3]) / dt ** 3).length for i in range(3, n)]
        return pct(v, 0.5)
    R("smoothness.wrist_jerk_median", (jerk(P["l_radiocarpal"]) + jerk(P["r_radiocarpal"])) / 2, "<=",
      LIMITS["smooth_wrist_jerk_median"], "median |3rd difference| of wrist position, m/s^3")
    speeds = {j: [math.degrees(q[i - 1].rotation_difference(q[i]).angle) / dt for i in range(1, n)] for j, q in Q.items()}
    moving = sum(1 for v in speeds.values() if math.sqrt(sum(x * x for x in v) / len(v)) > 10)
    R("involvement.joints_moving", moving / len(MAJOR), ">=", LIMITS["involvement"],
      "RMS angular speed > 10 deg/s over 12 major joints")
    stops = sum(1 for i in range(n - 1) if sum(1 for v in speeds.values() if v[i] < 5) / len(MAJOR) >= 0.7)
    R("overlap.lockstep_stops", stops / (n - 1), "<=", LIMITS["lockstep_stop_share"],
      "share of frames where >=70% of 12 major joints are still (<5 deg/s)")
    inside = 0
    for i in range(n):
        a, b = P["sacroiliac"][i], P["vt6"][i]
        ab = b - a
        for w in (P["l_radiocarpal"][i], P["r_radiocarpal"][i]):
            u = (w - a).dot(ab) / ab.length_squared
            if 0 < u < 1 and ((w - a) - u * ab).length < LIMITS["torso_radius_m"]:
                inside += 1
    R("contact.hands_in_torso", inside / (2 * n), "<=", LIMITS["hands_in_torso_share"],
      "wrist within torso radius of the pelvis-chest axis")
    seq = []
    for _p, _b, label in plan:
        if not seq or seq[-1] != label:
            seq.append(label)
    counts = {m: seq.count(m) for m in set(seq)}
    H = -sum(c / len(seq) * math.log(c / len(seq)) for c in counts.values()) / math.log(max(2, len(seq)))
    R("variety.entropy", H, ">=", LIMITS["variety_entropy"], "normalised entropy of move changes")
    return out


# -- body mechanics the kit's dancer has and keyed moves lack ----------------------------------------------------------

OVERLAP = {"vt6": 1, "skullbase": 2, "l_shoulder": 1, "r_shoulder": 1, "l_elbow": 2, "r_elbow": 2,
           "l_radiocarpal": 3, "r_radiocarpal": 3}            # frames each joint trails the body (distal looser)


def follow_through(ob):
    """Undo the robot: keys get free (unclamped) handles, so a joint passes through a key still moving instead of
    stopping on it, and the upper body trails the hips by OVERLAP frames (the kit's dancer uses springs for both)."""
    for fc in _fcurves(ob.animation_data.action if ob.animation_data else None):
        m = re.match(r'pose\.bones\["([^"]+)"\]\.rotation_quaternion', fc.data_path)
        if not m:
            continue
        lag = OVERLAP.get(m.group(1), 0)
        for kp in fc.keyframe_points:
            if kp.interpolation == "BEZIER":
                kp.handle_left_type = kp.handle_right_type = "AUTO"
            if lag:
                kp.co.x += lag
                kp.handle_left.x += lag
                kp.handle_right.x += lag
        fc.update()


def ground(obs, frames):
    """Keep a foot on the floor, as the kit's skeleton.plant does: each frame the pelvis drops (or rises) until the
    lower supporting ankle (not a kicking or lifted leg) is at its rest height, keyed on humanoid_root. Bent knees then lower the body instead of lifting the
    feet. Foot-lock IK is muted meanwhile (it runs after this); the skins are paused."""
    scene = bpy.context.scene
    iks = [c for o in obs for pb in o.pose.bones for c in pb.constraints if c.name == "Dance foot lock" and not c.mute]
    for c in iks:
        c.mute = True
    try:
        tape = body_tape(obs, frames)
    finally:
        for c in iks:
            c.mute = False
    shifts = {}
    for o in obs:
        root = o.pose.bones.get("humanoid_root")
        if root is None:
            continue
        rest = min((o.matrix_world @ o.pose.bones[a].bone.head_local).z for _s, _k, a in FEET)
        P = tape[o.name]["p"]
        to_arm = o.matrix_world.inverted().to_3x3()
        to_bone_space = root.bone.matrix_local.to_3x3().inverted()
        fc = {c.array_index: c for c in _fcurves(o.animation_data.action)
              if c.data_path == 'pose.bones["humanoid_root"].location'}
        # read every frame's keyed root first: a key inserted at f would change what the curve says at f + 1
        bases = [Vector([fc[k].evaluate(f) if k in fc else 0.0 for k in range(3)]) for f in frames]
        Q = tape[o.name]["q"]

        def support(i):
            """The ankle heights of the feet holding the body: a leg is lifted (a kick, a knee drawn up) when its hip
            or knee turns well past the other's, as the kit's dancer.js decides it."""
            deg = {j: math.degrees(Q[j][i].angle) for j in ("l_hip", "r_hip", "l_knee", "r_knee")}
            lifted = {sd: deg[f"{sd}_hip"] - deg[f"{ot}_hip"] > 10 or deg[f"{sd}_knee"] - deg[f"{ot}_knee"] > 25
                      for sd, ot in (("l", "r"), ("r", "l"))}
            feet = [P[f"{sd}_talocrural"][i].z for sd in ("l", "r") if not lifted[sd]]
            return feet or [P["l_talocrural"][i].z, P["r_talocrural"][i].z]
        drops = [rest - min(support(i)) for i in range(len(frames))]
        for f, base, dz in zip(frames, bases, drops):
            root.location = base + to_bone_space @ (to_arm @ Vector((0.0, 0.0, dz)))
            root.keyframe_insert("location", frame=f, group=root.name)
        shifts[o.name] = (round(min(drops) * 100, 1), round(max(drops) * 100, 1))
    return shifts            # cm the pelvis moved, lowest and highest


def advice(info, coach):
    """Insights in words, from the numbers insights() measured: what stood out and a pointer to try next."""
    tips = []
    limit = LIMITS.get("slide_mm_per_frame", 3)
    slide = max((info.get("foot_slide_mm_per_frame") or {}).values(), default=0.0)     # the worse foot
    if slide > limit:
        tips.append(f"feet slid {slide} mm/frame (limit {limit}): try 'less travel' or 'smooth'")
    elif slide > 0.7 * limit:
        tips.append(f"feet close to sliding ({slide} of {limit} mm/frame)")
    mix = info.get("mix", {})
    if mix:
        family, share = next(iter(mix.items()))
        if share >= 45:
            other = next((f for f in ("arms", "footwork", "turn", "isolation") if f not in mix), "arms")
            tips.append(f"{share}% {family}: try 'more {other}' for contrast")
    if info.get("pops", 0) == 0 and coach.pops > 0:
        tips.append("no pops landed: pops need arm or isolation moves, try 'more arms'")
    if info.get("energy", 0) < coach.energy - 0.15:
        tips.append(f"danced calmer ({info['energy']}) than asked ({coach.energy:.2f})")
    hints = {"groove.bounce_cm": "no bounce: try 'more groove'", "groove.knee_deg": "legs too straight: try 'more groove'",
             "musicality.bounce_on_beat": "bounce is off the beat: try less pocket or 'sharp'",
             "smoothness.wrist_jerk_median": "jerky wrists: try 'smooth' or fewer pops",
             "involvement.joints_moving": "too few joints moving: try 'more isolation'",
             "overlap.lockstep_stops": "robotic stops: try 'smooth' or fewer locks",
             "contact.hands_in_torso": "hands pass through the body: try 'less arms'",
             "variety.entropy": "repeats itself: lower a slider that is maxed out"}
    for name, value, cmp, limit, status, *_ in info.get("witness", []):
        if status == "fail":
            tips.append(f"{name} {value} (needs {cmp} {limit}): {hints.get(name, '')}")
    return tips or ["clean run: nothing to fix"]


# -- coaching: per-dancer settings (on the armature object, so each dancer keeps their own) ----------------------------

MOVE_ENUM = [(m["id"], m["name"], f"{m['family']}, {m['beats']} beats") for m in MOVES]


class DanceProgressionItem(bpy.types.PropertyGroup):
    move: EnumProperty(name="Move", items=MOVE_ENUM, description="the move this step dances (legs and timing)")
    blend: EnumProperty(name="Blend", items=[("NONE", "no blend", "the move as it is")] + MOVE_ENUM,
                        description="arms, spine and head from this move, on the first move's legs and timing")


def _coach_annotations():
    fields = {f"w_{f}": FloatProperty(name=f.title(), default=1.0, min=0.0, max=3.0,
                                      description=f"how often {f} moves are picked (1 = as usual)") for f in FAMILY_NAMES}
    fields.update(
        energy=FloatProperty(name="Energy", default=0.55, min=0.1, max=1.0, description="the move energy to aim for"),
        follow=FloatProperty(name="Follow", default=0.5, min=0.0, max=1.0,
                             description="how often the partner mirrors the lead's move"),
        pocket_ms=FloatProperty(name="Pocket (ms)", default=0.0, min=-80.0, max=80.0,
                                description="dance behind (+) or ahead of (-) the beat"),
        smooth=FloatProperty(name="Smooth", default=0.0, min=0.0, max=1.0,
                             description="0 = sharp cuts between moves, 1 = each move melts into the next"),
        pops=IntProperty(name="Pops / phrase", default=2, min=0, max=6),
        locks=IntProperty(name="Locks / phrase", default=1, min=0, max=4),
        progression=bpy.props.CollectionProperty(type=DanceProgressionItem),
        progression_index=IntProperty(),
        show_more=bpy.props.BoolProperty(name="Show sliders", default=False),
        pointer=bpy.props.StringProperty(name="Pointer", description="plain words: 'more arms, pop more, laid back'"),
    )
    return fields


DanceCoach = type("DanceCoach", (bpy.types.PropertyGroup,), {"__annotations__": _coach_annotations()})


def coached(context):
    ob = context.active_object
    return ob if ob is not None and ob.type == "ARMATURE" else None


class DANCE_OT_coach(bpy.types.Operator):
    """Give the active dancer a pointer in plain words (e.g. 'more arms, pop more, laid back, smooth')"""
    bl_idname = "dance.coach"
    bl_label = "Coach"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        ob = coached(context)
        if ob is None:
            return {"CANCELLED"}
        said = apply_pointers(ob.dance_coach, ob.dance_coach.pointer)
        if not said:
            self.report({"WARNING"}, f"{ob.name} didn't catch that: try 'more arms', 'pop more', 'smooth'")
            return {"CANCELLED"}
        ob["dance_heard"] = "; ".join(said)
        self.report({"INFO"}, f"{ob.name}: " + "; ".join(said))
        return {"FINISHED"}


class DANCE_OT_coach_reset(bpy.types.Operator):
    """Put the active dancer's coaching back to the defaults (the progression is kept)"""
    bl_idname = "dance.coach_reset"
    bl_label = "Reset coaching"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        ob = coached(context)
        if ob is None:
            return {"CANCELLED"}
        for name in [f"w_{f}" for f in FAMILY_NAMES] + ["energy", "follow", "pocket_ms", "smooth", "pops", "locks"]:
            ob.dance_coach.property_unset(name)
        ob.pop("dance_heard", None)
        return {"FINISHED"}


class DANCE_OT_prog_add(bpy.types.Operator):
    """Add the move picked above to the end of the active dancer's progression"""
    bl_idname = "dance.prog_add"
    bl_label = "Add step"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        ob = coached(context)
        if ob is None:
            return {"CANCELLED"}
        item = ob.dance_coach.progression.add()
        item.move = context.scene.dance_move
        ob.dance_coach.progression_index = len(ob.dance_coach.progression) - 1
        return {"FINISHED"}


class DANCE_OT_prog_remove(bpy.types.Operator):
    """Take the highlighted step out of the progression"""
    bl_idname = "dance.prog_remove"
    bl_label = "Remove step"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        ob = coached(context)
        coach = ob.dance_coach if ob else None
        if coach is None or not coach.progression:
            return {"CANCELLED"}
        coach.progression.remove(coach.progression_index)
        coach.progression_index = max(0, min(coach.progression_index, len(coach.progression) - 1))
        return {"FINISHED"}


class DANCE_OT_prog_move(bpy.types.Operator):
    """Move the highlighted step earlier or later"""
    bl_idname = "dance.prog_move"
    bl_label = "Move step"
    bl_options = {"REGISTER", "UNDO"}
    direction: IntProperty(default=-1)

    def execute(self, context):
        ob = coached(context)
        coach = ob.dance_coach if ob else None
        if coach is None:
            return {"CANCELLED"}
        i, j = coach.progression_index, coach.progression_index + self.direction
        if not 0 <= j < len(coach.progression):
            return {"CANCELLED"}
        coach.progression.move(i, j)
        coach.progression_index = j
        return {"FINISHED"}


class DANCE_OT_select_dancer(bpy.types.Operator):
    """Coach this dancer"""
    bl_idname = "dance.select_dancer"
    bl_label = "Select dancer"
    name: bpy.props.StringProperty()

    def execute(self, context):
        ob = context.scene.objects.get(self.name)
        if ob is None:
            return {"CANCELLED"}
        if context.mode != "OBJECT" and context.active_object is not ob:
            bpy.ops.object.mode_set(mode="OBJECT")
        for o in context.view_layer.objects:
            o.select_set(o is ob)
        context.view_layer.objects.active = ob
        return {"FINISHED"}


class DANCE_UL_progression(bpy.types.UIList):
    def draw_item(self, context, layout, data, item, icon, active_data, active_propname, index):
        row = layout.row(align=True)
        row.label(text=f"{index + 1}.")
        row.prop(item, "move", text="")
        row.prop(item, "blend", text="", icon="LINKED" if item.blend != "NONE" else "BLANK1")


class DANCE_OT_music(bpy.types.Operator):
    """Load a song: find its beat (tempo and phase) and put it on the timeline"""
    bl_idname = "dance.music"
    bl_label = "Load music"
    filepath: bpy.props.StringProperty(subtype="FILE_PATH")

    def invoke(self, context, event):
        context.window_manager.fileselect_add(self)
        return {"RUNNING_MODAL"}

    def execute(self, context):
        info = load_music(context.scene, self.filepath)
        level = "INFO" if info["confident"] else "WARNING"
        self.report({level}, f"{info['file']}: {info['bpm']} BPM, first beat {info['first_beat_s']} s, "
                             f"{'confident' if info['confident'] else 'NOT confident'} ({info['phase_confidence']})")
        return {"FINISHED"}


class DANCE_OT_choreograph(bpy.types.Operator):
    """Choreograph both dancers to the loaded song: 8-count phrases, call and answer, pops and locks on the accents,
    then foot lock"""
    bl_idname = "dance.choreograph"
    bl_label = "Choreograph both"
    bl_options = {"REGISTER", "UNDO"}
    seed: IntProperty(name="Seed", default=1)

    def execute(self, context):
        scene = context.scene
        dancers = sorted((o for o in scene.objects if o.type == "ARMATURE"), key=lambda o: o.name)
        if len(dancers) < 2:
            self.report({"ERROR"}, "needs two HAnim dancers")
            return {"CANCELLED"}
        music = json.loads(scene.get("dance_music", "{}") or "{}")
        plans = choreograph(scene, dancers[0], dancers[1], music.get("first_beat_s", 0.0), self.seed)
        frames = list(range(scene.frame_start, scene.frame_end + 1))
        for ob in dancers:
            follow_through(ob)
        scene["dance_grounded_cm"] = json.dumps(ground(dancers, frames))
        for ob in dancers:
            with context.temp_override(active_object=ob, object=ob, selected_objects=[ob]):
                bpy.ops.dance.foot_lock()
        frames = list(range(scene.frame_start, scene.frame_end + 1))
        scene["dance_plan"] = json.dumps(plans)
        report = {}
        tapes = body_tape(dancers, frames)                   # one pass measures both dancers
        for ob in dancers:
            info = insights(ob, plans[ob.name], frames, tapes[ob.name], music)
            info["advice"] = advice(info, ob.dance_coach)
            report[ob.name] = info
        scene["dance_insights"] = json.dumps(report)
        scene.frame_set(scene.frame_start)
        self.report({"INFO"}, "; ".join(f"{name}: {len(plan)} moves" for name, plan in plans.items()))
        return {"FINISHED"}


class DANCE_OT_preview(bpy.types.Operator):
    """Render the viewport over the timeline and put the song under it: an MP4 outside the repository (the song is
    never committed), in X3D_DANCE_PREVIEWS or ~/x3d-dance-previews"""
    bl_idname = "dance.preview"
    bl_label = "Render preview"

    def execute(self, context):
        import os
        import shutil
        import subprocess
        import time
        scene = context.scene
        out = Path(os.environ.get("X3D_DANCE_PREVIEWS", "~/x3d-dance-previews")).expanduser()
        stamp = time.strftime("%Y%m%d-%H%M%S")
        frames = out / f"frames-{stamp}"
        frames.mkdir(parents=True, exist_ok=True)
        scene.render.resolution_x, scene.render.resolution_y, scene.render.resolution_percentage = 1280, 720, 100
        scene.render.image_settings.file_format = "PNG"
        scene.render.filepath = str(frames / "f")
        area = next(a for a in context.window.screen.areas if a.type == "VIEW_3D")
        region = next(r for r in area.regions if r.type == "WINDOW")
        overlays = area.spaces.active.overlay.show_overlays
        area.spaces.active.overlay.show_overlays = False      # the dancers, not the editor: no bones, grid or cameras
        try:
            with context.temp_override(area=area, region=region):
                bpy.ops.render.opengl(animation=True, view_context=True)
        finally:
            area.spaces.active.overlay.show_overlays = overlays
        music = json.loads(scene.get("dance_music", "{}") or "{}")
        song = next((s.sound.filepath for s in (scene.sequence_editor.strips if scene.sequence_editor else [])
                     if s.type == "SOUND"), None)
        ffmpeg = shutil.which("ffmpeg") or "/opt/homebrew/bin/ffmpeg"
        video = out / f"dance-{stamp}.mp4"
        fps = scene.render.fps / scene.render.fps_base
        cmd = [ffmpeg, "-y", "-loglevel", "error", "-framerate", str(fps), "-start_number", str(scene.frame_start),
               "-i", str(frames / "f%04d.png")]
        if song:
            cmd += ["-i", bpy.path.abspath(song), "-shortest", "-c:a", "aac"]
        cmd += ["-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "20", str(video)]
        done = subprocess.run(cmd, capture_output=True, text=True)
        if done.returncode != 0:
            self.report({"ERROR"}, done.stderr[-300:])
            return {"CANCELLED"}
        shutil.rmtree(frames, ignore_errors=True)
        scene["dance_last_preview"] = str(video)
        self.report({"INFO"}, f"preview: {video} ({music.get('bpm', '?')} BPM)")
        return {"FINISHED"}


# -- panel -----------------------------------------------------------------------------------------------------------

class DANCE_PT_workshop(bpy.types.Panel):
    bl_label = "Dance workshop"
    bl_space_type, bl_region_type, bl_category = "VIEW_3D", "UI", "Dance"

    def draw(self, context):
        s = context.scene
        col = self.layout.column(align=True)
        col.label(text="Music")
        col.operator("dance.music", icon="SOUND")
        music = s.get("dance_music")
        if music:
            info = json.loads(music)
            col.label(text=f"{info['bpm']} BPM, beat 1 at {info['first_beat_s']} s"
                           f"{'' if info.get('confident') else ' (not confident)'}")
        col.operator("dance.choreograph", icon="OUTLINER_OB_ARMATURE")
        col.operator("dance.preview", icon="RENDER_ANIMATION")
        self.draw_coach(context)
        self.layout.separator()
        col = self.layout.column(align=True)
        col.prop(s, "dance_bpm")
        col.prop(s, "dance_move", text="")
        row = col.row(align=True)
        row.operator("dance.perform").mirror = False
        row.operator("dance.perform", text="Mirrored").mirror = True
        self.layout.separator()
        col = self.layout.column(align=True)
        col.label(text="Popping")
        col.prop(s, "dance_pop_strength")
        col.operator("dance.pop", icon="FORCE_FORCE")
        col.label(text="Locking")
        col.prop(s, "dance_lock_beats")
        col.operator("dance.lock", icon="LOCKED")
        self.layout.separator()
        col = self.layout.column(align=True)
        col.prop(s, "dance_show_detail", icon="HAND")
        col.operator("dance.foot_lock", icon="CON_KINEMATIC")
        col.operator("dance.check", icon="CHECKMARK")
        last = s.get("dance_last_check")
        if last:
            col.label(text=f"last check: {last[:60]}")

    def draw_coach(self, context):
        s = context.scene
        box = self.layout.box()
        row = box.row(align=True)
        row.label(text="Coach", icon="COMMUNITY")
        for o in sorted((o for o in s.objects if o.type == "ARMATURE"), key=lambda o: o.name):
            row.operator("dance.select_dancer", text=o.name.split("_")[0].split(".")[0],
                         depress=o is context.active_object).name = o.name
        ob = coached(context)
        if ob is None:
            box.label(text="select Ada or Rex to coach them")
            return
        coach = ob.dance_coach
        row = box.row(align=True)
        row.prop(coach, "pointer", text="", icon="OUTLINER_DATA_SPEAKER")
        row.operator("dance.coach", text="", icon="PLAY")
        heard = ob.get("dance_heard")
        if heard:
            col = box.column(align=True)
            for part in heard.split("; "):
                col.label(text=part, icon="CHECKMARK")
        box.label(text="Progression (opens the routine, in order)")
        row = box.row()
        row.template_list("DANCE_UL_progression", "", coach, "progression", coach, "progression_index", rows=3)
        side = row.column(align=True)
        side.operator("dance.prog_add", text="", icon="ADD")
        side.operator("dance.prog_remove", text="", icon="REMOVE")
        side.separator()
        side.operator("dance.prog_move", text="", icon="TRIA_UP").direction = -1
        side.operator("dance.prog_move", text="", icon="TRIA_DOWN").direction = 1
        box.label(text="add uses the Move picked below; Blend takes the arms from a second move")
        head = box.row()
        head.prop(coach, "show_more", text="Sliders", icon="TRIA_DOWN" if coach.show_more else "TRIA_RIGHT",
                  emboss=False)
        head.operator("dance.coach_reset", text="", icon="LOOP_BACK")
        if coach.show_more:
            grid = box.grid_flow(columns=2, align=True)
            for f in FAMILY_NAMES:
                grid.prop(coach, f"w_{f}", slider=True)
            col = box.column(align=True)
            for name in ("energy", "follow", "pocket_ms", "smooth", "pops", "locks"):
                col.prop(coach, name, slider=name in ("energy", "follow", "smooth"))
        report = json.loads(s.get("dance_insights", "{}") or "{}").get(ob.name)
        if report:
            col = box.column(align=True)
            col.label(text="Insights (last choreograph)", icon="INFO")
            col.label(text=f"{report['moves']} moves, energy {report['energy']}")
            col.label(text="mix " + ", ".join(f"{f} {n}%" for f, n in report["mix"].items()))
            col.label(text=f"pops {report['pops']}, locks {report['locks']}")
            col.label(text="slide " + ", ".join(f"{k} {v}" for k, v in report["foot_slide_mm_per_frame"].items())
                           + " mm/frame")
            checks = report.get("witness", [])
            if checks:
                passed = sum(1 for c in checks if c[4] == "pass")
                col.label(text=f"kit checks: {passed} of {len(checks)} pass",
                          icon="CHECKMARK" if passed == len(checks) else "ERROR")
                for name, value, cmp, limit, status, *_ in checks:
                    if status == "fail":
                        col.label(text=f"{name.split('.')[-1]} {value:g} (needs {cmp} {limit})", icon="X")
            for tip in report.get("advice", []):
                col.label(text=tip, icon="LIGHT")


CLASSES = (DanceProgressionItem, DanceCoach, DANCE_OT_coach, DANCE_OT_coach_reset, DANCE_OT_prog_add,
           DANCE_OT_prog_remove, DANCE_OT_prog_move, DANCE_OT_select_dancer, DANCE_UL_progression, DANCE_OT_music, DANCE_OT_choreograph, DANCE_OT_preview, DANCE_OT_perform, DANCE_OT_pop, DANCE_OT_lock, DANCE_OT_foot_lock, DANCE_OT_check, DANCE_PT_workshop)


def register():
    bpy.types.Scene.dance_bpm = FloatProperty(name="BPM", default=101.0, min=40, max=200)
    bpy.types.Scene.dance_move = EnumProperty(name="Move", items=move_items)
    bpy.types.Scene.dance_pop_strength = FloatProperty(name="Pop overshoot", default=0.18, min=0.0, max=0.6)
    bpy.types.Scene.dance_lock_beats = IntProperty(name="Hold (beats)", default=2, min=1, max=8)
    bpy.types.Scene.dance_show_detail = bpy.props.BoolProperty(name="Show fingers & toes", default=False,
                                                               update=_show_detail)
    for c in CLASSES:
        bpy.utils.register_class(c)
    bpy.types.Object.dance_coach = bpy.props.PointerProperty(type=DanceCoach)


def unregister():
    del bpy.types.Object.dance_coach
    for c in reversed(CLASSES):
        bpy.utils.unregister_class(c)
