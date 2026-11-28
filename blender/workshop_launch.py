"""Open the dance workshop: Ada and Rex in Blender, imported by x3d-blender-io, with the Dance tab ready.

    Blender --python blender/workshop_launch.py -- [--stage web/stage-4.0.x3d] [--verify OUT.json]
    Blender saved.blend --python blender/workshop_launch.py -- [--show]     (back to a saved workshop, coaching kept)

X3D_IO_SOURCE points at x3d-blender-io's source folder (the add-on that imports the HAnim stage as armatures). With
--verify (use -b) the tools are exercised on Ada and a report is written instead of leaving a window open.
"""
import json
import os
import sys
import tempfile
from pathlib import Path

import addon_utils
import bpy

# No splash: Blender shows it after the startup scripts run, and only if this preference is on.
bpy.context.preferences.view.show_splash = False

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
ARGS = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
STAGE = REPO / (ARGS[ARGS.index("--stage") + 1] if "--stage" in ARGS else "web/stage-4.0.x3d")
VERIFY = ARGS[ARGS.index("--verify") + 1] if "--verify" in ARGS else None
MUSIC = ARGS[ARGS.index("--music") + 1] if "--music" in ARGS else None       # a song (kept out of git: music/)
# Blender saved.blend --python blender/workshop_launch.py -- --show   reopens a saved (or autosaved) workshop
RESUMED = bool(bpy.data.filepath)
CHOREO = ARGS[ARGS.index("--verify-choreo") + 1] if "--verify-choreo" in ARGS else None
sys.path.insert(0, str(HERE))
import dance_workshop as dw  # noqa: E402


def load_x3d_io():
    source = Path(os.environ.get("X3D_IO_SOURCE", "")).expanduser()
    if not (source / "__init__.py").is_file():
        raise SystemExit("set X3D_IO_SOURCE to x3d-blender-io's source folder")
    shelf = Path(tempfile.mkdtemp(prefix="x3d_dance_pkg_"))
    (shelf / "x3d_blender_io").symlink_to(source, target_is_directory=True)
    sys.path.insert(0, str(shelf))
    if addon_utils.enable("x3d_blender_io", default_set=True, handle_error=None) is None:
        raise SystemExit("the X3D add-on did not enable")


def stage(fresh=True):
    if fresh:                                   # headless: a clean file; in a window, keep its screen and clear the scene
        bpy.ops.wm.read_factory_settings(use_empty=True)
    else:
        for o in list(bpy.data.objects):
            bpy.data.objects.remove(o, do_unlink=True)
    load_x3d_io()
    dw.register()
    scene = bpy.context.scene
    scene.render.fps = 30
    scene.frame_start, scene.frame_end = 1, 120
    result = bpy.ops.import_scene.x3d(filepath=str(STAGE))
    dancers = [o for o in scene.objects if o.type == "ARMATURE"]
    for ob in dancers:
        dw.tidy_skeleton(ob)                    # no claws: fingers, toes and face bones tucked away
        ob.animation_data_clear()
        for pb in ob.pose.bones:
            pb.rotation_mode = "QUATERNION"
    return scene, dancers, result


def run_op(name, ob, **kw):
    with bpy.context.temp_override(active_object=ob, object=ob, selected_objects=[ob]):
        return getattr(bpy.ops.dance, name)(**kw)


def verify(path):
    scene, dancers, result = stage()
    ada = next(o for o in dancers if o.name.startswith("Ada"))
    bpy.context.view_layer.objects.active = ada
    report = {"import": sorted(result), "dancers": [o.name for o in dancers], "bones": len(ada.pose.bones)}
    scene.dance_bpm = 101.0
    scene.frame_set(1)
    for move in ("skate", "running_man", "point"):
        scene.dance_move = move
        report.setdefault("performed", []).append([move, sorted(run_op("perform", ada))])
    scene.frame_end = scene.frame_current
    frames = list(range(scene.frame_start, scene.frame_end + 1))
    # a pose a move sets must arrive on the skeleton: the left knee bends forward in skate, by the key's angle
    scene.frame_set(1)
    report["foot_slide_before_mm"] = dw.foot_slide_mm(ada, frames)
    report["foot_lock"] = sorted(run_op("foot_lock", ada))
    report["foot_slide_after_mm"] = dw.foot_slide_mm(ada, frames)
    # pop: the joint is at the old pose one frame before the hit and past the new pose on it
    f = 70
    scene.frame_set(f)
    pb = ada.pose.bones["l_shoulder"]
    old = dw.rotation_before(ada, pb, f)
    target = dw.to_bone(pb, dw.euler_zxy_quat(0, 0, 120))
    dw.key_rotation(pb, target, f)                     # pose and key it (I), as a dancer would, then Pop
    run_op("pop", ada, bones="l_shoulder")
    hit = dw.rotation_at(ada, pb, f)
    fmt = lambda q: [round(v, 3) for v in q]
    report["pop_debug"] = {"old_f-3": fmt(old), "target": fmt(target), "key_f-1": fmt(dw.rotation_at(ada, pb, f - 1)),
                           "key_f": fmt(hit), "key_f+2": fmt(dw.rotation_at(ada, pb, f + 2))}
    report["pop"] = {"before_hit_equals_old": round(dw.rotation_at(ada, pb, f - 1).rotation_difference(old).angle, 4),
                     "hit_past_target_deg": round(math.degrees(old.rotation_difference(hit).angle)
                                                  - math.degrees(old.rotation_difference(target).angle), 2),
                     "settled_deg": round(math.degrees(dw.rotation_at(ada, pb, f + 2).rotation_difference(target).angle), 3)}
    # lock: every keyed joint is identical across the hold
    scene.frame_set(90)
    report["lock_result"] = sorted(run_op("lock", ada))
    kc = [c for c in dw._fcurves(ada.animation_data.action) if c.data_path == 'pose.bones["l_knee"].rotation_quaternion']
    report["lock_knee_keys"] = [(round(k.co[0], 2), round(k.co[1], 3), k.interpolation) for k in kc[0].keyframe_points
                                if 85 <= k.co[0] <= 130] if kc else "no curve"
    fpb = dw.frames_per_beat(scene)
    end = 90 + scene.dance_lock_beats * fpb
    drifts = sorted(((dw.rotation_at(ada, b, 90).rotation_difference(dw.rotation_at(ada, b, (90 + end) / 2)).angle, b.name)
                     for b in ada.pose.bones), reverse=True)
    drift = drifts[0][0]
    report["lock_worst"] = [(n, round(math.degrees(d), 1)) for d, n in drifts[:4]]
    report["lock"] = {"hold_frames": [90, round(end, 1)], "max_drift_deg": round(math.degrees(drift), 4)}
    report["limit_slide_mm_per_frame"] = dw.LIMITS.get("slide_mm_per_frame")
    Path(path).write_text(json.dumps(report, indent=1))
    print("[workshop] verify", json.dumps(report))


def coach_example(dancers):
    """Ada gets pointers in plain words; Rex gets a progression with two blends (legs of one move, arms of another)."""
    ada = next(o for o in dancers if o.name.startswith("Ada"))
    rex = next(o for o in dancers if o.name.startswith("Rex"))
    ada.dance_coach.pointer = "more arms, pop more, laid back, smooth"
    ada["dance_heard"] = "; ".join(dw.apply_pointers(ada.dance_coach, ada.dance_coach.pointer))
    for move, blend in (("check_in", "NONE"), ("skate", "arm_wave"), ("running_man", "NONE"), ("two_step", "point")):
        item = rex.dance_coach.progression.add()
        item.move, item.blend = move, blend
    ada.dance_coach.show_more = rex.dance_coach.show_more = True


def live_channel(folder):
    """--live FOLDER: the window runs each FOLDER/*.py dropped in (oldest first) with bpy, dw and the scene in hand,
    writes what it printed (or the error) to the same name .out, and renames the script .done. Off unless asked: it
    lets a session at the keyboard drive the workshop while you watch the panel and the dancers change."""
    import contextlib
    import io
    import traceback
    box = Path(folder).expanduser()
    box.mkdir(parents=True, exist_ok=True)

    def poll():
        for job in sorted(box.glob("*.py"), key=lambda p: p.stat().st_mtime):
            buf = io.StringIO()
            try:
                with contextlib.redirect_stdout(buf):
                    exec(compile(job.read_text(), str(job), "exec"),
                         {"bpy": bpy, "dw": dw, "scene": bpy.context.scene, "Path": Path, "json": json})
            except Exception:                                   # noqa: BLE001  (reported back, the window stays up)
                buf.write(traceback.format_exc())
            job.with_suffix(".out").write_text(buf.getvalue())
            job.rename(job.with_suffix(".done"))
            for win in bpy.context.window_manager.windows:     # show the change now
                for area in win.screen.areas:
                    area.tag_redraw()
            return 0.05
        return 0.25
    bpy.app.timers.register(poll, first_interval=2.0, persistent=True)
    print(f"[workshop] live channel: {box}", flush=True)


def open_window():
    """The import runs once the window exists: x3d-blender-io's HAnimHumanoid import switches the armature into Edit
    Mode through an operator, which needs a window context (a script run before the window has none)."""
    def ready():
        win = bpy.context.window_manager.windows[0]
        area = next(a for a in win.screen.areas if a.type == "VIEW_3D")
        region = next(r for r in area.regions if r.type == "WINDOW")
        if RESUMED:                                 # a saved workshop: its dancers, coaching and routine as they were
            load_x3d_io()
            dw.register()
            scene = bpy.context.scene
            dancers = [o for o in scene.objects if o.type == "ARMATURE"]
        else:
            with bpy.context.temp_override(window=win, area=area, region=region):
                scene, dancers, result = stage(fresh=False)
        win = bpy.context.window_manager.windows[0]
        area = next(a for a in win.screen.areas if a.type == "VIEW_3D")
        region = next(r for r in area.regions if r.type == "WINDOW")
        ada = next(o for o in dancers if o.name.startswith("Ada"))
        bpy.context.view_layer.objects.active = ada
        for o in scene.objects:
            o.select_set(o is ada)
        scene.frame_set(1)
        if RESUMED:
            pass
        elif MUSIC:                                           # the whole show: song, beat, both dancers, foot lock
            dw.load_music(scene, MUSIC)
            if "--coach-demo" in ARGS:                       # a worked example in the Coach box: change it and re-run
                coach_example(dancers)
            with bpy.context.temp_override(window=win, area=area, region=region, active_object=ada, object=ada,
                                           selected_objects=dancers):
                bpy.ops.dance.choreograph(seed=1)
        else:
            for move in ("bounce", "point", "freeze"):       # a starting routine on Ada; Rex is left for you to pose
                scene.dance_move = move
                run_op("perform", ada)
            scene.frame_end = scene.frame_current
        scene.frame_set(1)
        with bpy.context.temp_override(window=win, area=area, region=region, active_object=ada, object=ada,
                                       selected_objects=[ada]):
            bpy.ops.object.mode_set(mode="POSE")
        space = area.spaces.active
        space.show_region_ui = True
        space.shading.type = "MATERIAL"
        r3d = space.region_3d                       # both dancers, front three-quarter, at about chest height
        r3d.view_perspective = "PERSP"
        r3d.view_location = (0.0, 0.0, 0.95)
        r3d.view_distance = 4.2
        from mathutils import Euler
        r3d.view_rotation = Euler((math.radians(78), 0.0, math.radians(18))).to_quaternion()

        def dance_tab():
            try:
                next(r for r in area.regions if r.type == "UI").active_panel_category = "Dance"
            except Exception as error:
                print("[workshop] tab:", error, flush=True)
            return None
        bpy.app.timers.register(dance_tab, first_interval=0.5)   # after the sidebar has drawn once
        if (MUSIC or RESUMED) and "--show" in ARGS:                       # play it once with the music, then render the preview
            def show():
                with bpy.context.temp_override(window=win, area=area, region=region):
                    bpy.ops.screen.animation_play()
                def preview():
                    with bpy.context.temp_override(window=win, area=area, region=region):
                        bpy.ops.screen.animation_cancel(restore_frame=True)
                        result = bpy.ops.dance.preview()
                    note = os.environ.get("DANCE_STATUS")
                    if note:
                        Path(note).write_text(f"[workshop] preview {sorted(result)} {scene.get('dance_last_preview')}\n")
                    return None
                if "--preview" in ARGS:                       # the render is slow: only when asked
                    bpy.app.timers.register(preview, first_interval=(scene.frame_end - scene.frame_start) / 30 + 1.5)
                return None
            bpy.app.timers.register(show, first_interval=3.0)
        status = f"[workshop] ready: {[o.name for o in dancers]}; Ada in Pose Mode, frames 1-{scene.frame_end}"
        print(status, flush=True)
        out = os.environ.get("DANCE_STATUS")                 # optional: where a launcher can read that it is up
        if out:
            Path(out).write_text(status + "\n")
            def snap():
                with bpy.context.temp_override(window=bpy.context.window_manager.windows[0]):
                    bpy.ops.screen.screenshot(filepath=str(Path(out).with_suffix(".png")))
                return None
            bpy.app.timers.register(snap, first_interval=1.0)
        return None
    bpy.app.timers.register(ready, first_interval=1.5)
    if "--live" in ARGS:
        live_channel(ARGS[ARGS.index("--live") + 1])

import math  # noqa: E402  (verify uses it)

def verify_choreo(path):
    """The whole pipeline headless: song -> beat -> both dancers choreographed -> foot lock -> the kit's checks.
    Twice on the same seed: as they come, then coached (Ada gets pointers, Rex a progression with a blend), so the
    difference between the two runs is the coaching."""
    scene, dancers, result = stage()
    info = dw.load_music(scene, MUSIC)
    scene.dance_pop_strength = 0.18
    ada = next(o for o in dancers if o.name.startswith("Ada"))
    rex = next(o for o in dancers if o.name.startswith("Rex"))
    frames = list(range(scene.frame_start, scene.frame_end + 1))

    def run():
        with bpy.context.temp_override(active_object=dancers[0], object=dancers[0], selected_objects=dancers):
            res = bpy.ops.dance.choreograph(seed=1)
        return sorted(res), json.loads(scene["dance_plan"]), json.loads(scene["dance_insights"])

    report = {"music": {k: v for k, v in info.items() if k != "beats"}, "limit": dw.LIMITS.get("slide_mm_per_frame")}
    res, plans, ins = run()
    report["baseline"] = {"choreograph": res, "insights": ins}
    ada.dance_coach.pointer = "more arms, pop more, laid back, smooth"
    with bpy.context.temp_override(active_object=ada, object=ada, selected_objects=[ada]):
        report["ada_heard"] = [sorted(bpy.ops.dance.coach()), ada.get("dance_heard")]
    for move, blend in (("check_in", "NONE"), ("skate", "arm_wave"), ("running_man", "NONE"), ("two_step", "point")):
        item = rex.dance_coach.progression.add()
        item.move, item.blend = move, blend
    res, plans, ins = run()
    report["coached"] = {"choreograph": res, "insights": ins,
                         "rex_opening": plans[rex.name][:5], "ada_head": plans[ada.name][:8]}
    # the progression is what Rex opens with, in order, blends named
    want = ["check_in", "skate+arm_wave", "running_man", "two_step+point"]
    report["rex_progression_followed"] = [p[2] for p in plans[rex.name][:4]] == want
    report["foot_slide_ok"] = all(max(v["foot_slide_mm_per_frame"].values()) <= report["limit"]
                                  for run_ in ("baseline", "coached") for v in report[run_]["insights"].values())
    Path(path).write_text(json.dumps(report, indent=1))
    print("[workshop] choreo", json.dumps(report))


if CHOREO:
    verify_choreo(CHOREO)
elif VERIFY:
    verify(VERIFY)
else:
    open_window()
