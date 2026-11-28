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
        over = 1.0 + scene.dance_pop_strength
        targets = {pb.name: rotation_at(ob, pb, f) for pb in bones}       # the keyed pose (pose, press I, then Pop)
        befores = {pb.name: rotation_before(ob, pb, f) for pb in bones}
        clear_between(ob, [pb.name for pb in bones], f - 3, f + 3)      # the hit owns these frames
        for pb in bones:
            target, before = targets[pb.name], befores[pb.name]
            key_rotation(pb, before, f - 1)                              # hold: nothing moves until the hit
            key_rotation(pb, past(before, target, over), f)              # the hit lands past the pose
            key_rotation(pb, target, f + 2)                              # and settles
        set_interpolation(ob, [pb.name for pb in bones], (f - 1,), "LINEAR")   # one-frame snap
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
        # a freeze holds the whole body: every animated joint (and any joint named or selected)
        names = sorted(animated_bones(ob) | {pb.name for pb in chosen(ob, self.bones)})
        held = {n: rotation_at(ob, ob.pose.bones[n], f) for n in names}
        clear_between(ob, names, f, end)                                # nothing moves inside the freeze
        for n in names:
            key_rotation(ob.pose.bones[n], held[n], f)
            key_rotation(ob.pose.bones[n], held[n], end)
        set_interpolation(ob, names, (f,), "CONSTANT")
        self.report({"INFO"}, f"locked {len(names)} joint(s), frames {f} to {int(end)}")
        return {"FINISHED"}


# -- Foot lock (no foot slide) --------------------------------------------------------------------------------------

def foot_track(ob, foot_bone, frames, depsgraph=None):
    scene = bpy.context.scene
    out = []
    for f in frames:
        scene.frame_set(f)
        out.append((ob.matrix_world @ ob.pose.bones[foot_bone].head).copy())
    return out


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
        for side, knee, ankle in FEET:
            if knee not in ob.pose.bones:
                continue
            for c in [c for c in ob.pose.bones[knee].constraints if c.name == "Dance foot lock"]:
                ob.pose.bones[knee].constraints.remove(c)
            track = foot_track(ob, ankle, frames)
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
            ik.influence = 0.0
            ik.keyframe_insert("influence", frame=frames[0])
            for a, b in spans:
                spot = track[a].copy()                       # where it touched down: a planted foot stays there
                # full strength from the frame before touchdown (still in the air, so the blend is never on the ground)
                # to the last planted frame; released as the foot lifts
                for i, inf in ((a - 3, 0.0), (a - 1, 1.0), (b, 1.0), (b + 2, 0.0)):
                    if 0 <= i < len(frames):
                        ik.influence = inf
                        ik.keyframe_insert("influence", frame=frames[i])
                target.location = spot
                for i in (a - 3, a - 1, b, b + 2):
                    if 0 <= i < len(frames):
                        target.keyframe_insert("location", frame=frames[i])
                set_interpolation(target, [], (), "CONSTANT")
            report.append(f"{side}: {len(spans)} planted span(s)")
        scene.frame_set(frames[0])
        self.report({"INFO"}, "; ".join(report) or "no feet found")
        return {"FINISHED"}


# -- Check ----------------------------------------------------------------------------------------------------------

def planted_height(track):
    """The kit's planted line (web/src/witness.js, contact.foot_slide_mm): the ankle's 20th-percentile height + 1 cm."""
    heights = sorted(p.z for p in track)
    return heights[int(0.2 * (len(heights) - 1))] + 0.01


def foot_slide_mm(ob, frames):
    """contact.foot_slide_mm exactly as the kit's witness measures it: over the frame pairs where the ankle is below its
    planted line on both frames, the mean horizontal travel per frame, in mm (limit: dance/limits.json
    slide_mm_per_frame). Blender's Z is the kit's Y, so horizontal is Blender's XY."""
    out = {}
    for side, _knee, ankle in FEET:
        if ankle not in ob.pose.bones:
            continue
        track = foot_track(ob, ankle, frames)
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


# -- panel -----------------------------------------------------------------------------------------------------------

class DANCE_PT_workshop(bpy.types.Panel):
    bl_label = "Dance workshop"
    bl_space_type, bl_region_type, bl_category = "VIEW_3D", "UI", "Dance"

    def draw(self, context):
        s = context.scene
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
        col.operator("dance.foot_lock", icon="CON_KINEMATIC")
        col.operator("dance.check", icon="CHECKMARK")
        last = s.get("dance_last_check")
        if last:
            col.label(text=f"last check: {last[:60]}")


CLASSES = (DANCE_OT_perform, DANCE_OT_pop, DANCE_OT_lock, DANCE_OT_foot_lock, DANCE_OT_check, DANCE_PT_workshop)


def register():
    bpy.types.Scene.dance_bpm = FloatProperty(name="BPM", default=101.0, min=40, max=200)
    bpy.types.Scene.dance_move = EnumProperty(name="Move", items=move_items)
    bpy.types.Scene.dance_pop_strength = FloatProperty(name="Pop overshoot", default=0.18, min=0.0, max=0.6)
    bpy.types.Scene.dance_lock_beats = IntProperty(name="Hold (beats)", default=2, min=1, max=8)
    for c in CLASSES:
        bpy.utils.register_class(c)


def unregister():
    for c in reversed(CLASSES):
        bpy.utils.unregister_class(c)
