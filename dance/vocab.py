"""The dance vocabulary: one source of truth for moves.

    python3 -m dance.vocab          writes dance/moves.json and dance/ontology.ttl

A move is a short clip in *beats*, not seconds: the dancers play it against
their own sense of the beat, so the same move lays back or pushes ahead.
Angles are degrees, Euler X Y Z about each joint's HAnim axes (figure faces
+Z, +Y up, +X is the figure's left):
  * spine/neck +X bends forward; hip −X lifts the thigh; knee +X flexes;
  * elbow −X flexes; shoulder +Z raises the LEFT arm sideways (−Z the right).
Mirroring (x → −x) keeps X rotations and negates Y and Z, and swaps l_/r_.

Laban Effort per move, each in [−1, 1]:
  weight  light(−1) … strong(+1)      time   sustained(−1) … sudden(+1)
  space   indirect(−1) … direct(+1)   flow   free(−1) … bound(+1)
"""
from __future__ import annotations

import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))
GENRES = ("hiphop", "house", "funk")
FAMILIES = ("groove", "step", "footwork", "arms", "isolation", "travel", "turn", "hit", "social")


# ------------------------------------------------------------ pose helpers --
def merge(*poses):
    out = {}
    for p in poses:
        for j, v in p.items():
            if j == "root":
                r = out.setdefault("root", [0, 0, 0, 0])
                out["root"] = [r[i] + v[i] for i in range(4)]
            else:
                o = out.get(j, [0, 0, 0])
                out[j] = [o[i] + v[i] for i in range(3)]
    return out


def mirror_pose(p):
    out = {}
    for j, v in p.items():
        if j == "root":
            out["root"] = [-v[0], v[1], v[2], -v[3]]  # dx, dy, dz, yaw
            continue
        m = "r_" + j[2:] if j.startswith("l_") else "l_" + j[2:] if j.startswith("r_") else j
        out[m] = [v[0], -v[1], -v[2]]
    return out


def plie(d):  # bend both knees by d degrees, hips and ankles compensate
    return {"l_hip": [-d * 0.55, 0, 0], "r_hip": [-d * 0.55, 0, 0], "l_knee": [d, 0, 0], "r_knee": [d, 0, 0],
            "l_talocrural": [-d * 0.45, 0, 0], "r_talocrural": [-d * 0.45, 0, 0], "vl5": [d * 0.18, 0, 0]}


def weight(side, k=1.0):  # shift weight onto one leg (hip sway)
    s = 1 if side == "l" else -1
    return {"root": [s * 0.04 * k, 0, 0, 0], "sacroiliac": [0, 0, -s * 6 * k], "vl5": [0, 0, s * 4 * k],
            f"{'r' if side == 'l' else 'l'}_knee": [12 * k, 0, 0], f"{'r' if side == 'l' else 'l'}_hip": [-5 * k, 0, 0]}


def lift(side, hip=-35, knee=50, ankle=10):
    return {f"{side}_hip": [hip, 0, 0], f"{side}_knee": [knee, 0, 0], f"{side}_talocrural": [ankle, 0, 0]}


def arms(shoulder_l=(0, 0, 8), elbow_l=(-20, 0, 0), wrist_l=(0, 0, 0), sym=True, shoulder_r=None, elbow_r=None):
    p = {"l_shoulder": list(shoulder_l), "l_elbow": list(elbow_l), "l_radiocarpal": list(wrist_l)}
    if sym:
        p.update(mirror_pose({"l_shoulder": list(shoulder_l), "l_elbow": list(elbow_l), "l_radiocarpal": list(wrist_l)}))
    else:
        p.update({"r_shoulder": list(shoulder_r), "r_elbow": list(elbow_r)})
    return p


def chest(x=0, y=0, z=0):
    return {"vt6": [x, y, z], "vl1": [x * 0.5, y * 0.5, z * 0.5]}


def head(x=0, y=0, z=0):
    return {"skullbase": [x, y, z], "vc4": [x * 0.5, y * 0.4, z * 0.4]}


def root(dx=0, dy=0, dz=0, yaw=0):
    return {"root": [dx, dy, dz, yaw]}


REST_ARMS = arms((0, 0, 10), (-25, 0, 0))


# ----------------------------------------------------------------- moves --
def M(id, name, genres, family, beats, effort, energy, keys, accents=(), sync=0.0, loop=False,
      parts=(), start="neutral", end="neutral", note="", mirror=True, check_in=False):
    return dict(id=id, name=name, genres=list(genres), family=family, beats=beats,
                effort=dict(zip(("weight", "time", "space", "flow"), effort)), energy=energy,
                keys=[{"t": t, "pose": p, **({"hit": True} if h else {})} for (t, p, *hh) in keys for h in [bool(hh and hh[0])]],
                accents=list(accents), syncopation=sync, loop=loop, bodyParts=list(parts),
                startPose=start, endPose=end, mirrorable=mirror, checkIn=check_in, note=note)


def clap(w=1.0, y=-0.14, z=0.30, gap=0.012):
    """Hands meet in front of the chest (gap = half the distance between wrists)."""
    return {"l": [gap + 0.02, y, z], "r": [-gap - 0.02, y, z], "w": w}


def open_hands(w=1.0, y=-0.16, z=0.24, x=0.17):
    return {"l": [x, y, z], "r": [-x, y, z], "w": w}


REACH = {  # move id -> {key index: reach}
    "step_touch": {0: open_hands(0.9), 1: clap(), 2: open_hands(0.9)},
    "hand_clap_answer": {0: open_hands(0.8, z=0.22), 1: clap(y=-0.1), 2: open_hands(0.9), 3: clap(y=-0.06, z=0.32), 4: open_hands(0.8, z=0.22)},
    "cabbage_patch": {0: {"l": [0.06, -0.08, 0.30], "r": [-0.02, -0.04, 0.32], "w": 0.85}, 1: {"l": [0.1, -0.16, 0.3], "r": [0.02, -0.12, 0.33], "w": 0.85},
                      2: {"l": [0.02, -0.04, 0.32], "r": [-0.06, -0.08, 0.30], "w": 0.85}, 3: {"l": [-0.02, -0.12, 0.33], "r": [-0.1, -0.16, 0.3], "w": 0.85},
                      4: {"l": [0.06, -0.08, 0.30], "r": [-0.02, -0.04, 0.32], "w": 0.85}},
    "point": {1: {"l": [0.42, 0.42, 0.22], "w": 1.0}, 3: {"l": [-0.18, -0.38, 0.3], "w": 1.0}},
    "freeze": {1: {"r": [-0.05, -0.05, 0.36], "w": 0.9}, 2: {"r": [-0.05, -0.05, 0.36], "w": 0.9}},
}


def build_moves():
    mv = []
    # --- grooves: the base layer a dancer is always "in" -----------------------
    mv.append(M("bounce", "Down bounce", ["hiphop"], "groove", 1, (0.4, 0.2, 0.0, -0.3), 0.35,
                [(0, merge(plie(18), chest(8), head(10))), (0.5, merge(plie(4), chest(-2), head(-4))),
                 (1, merge(plie(18), chest(8), head(10)))],
                accents=[0], loop=True, parts=["legs", "torso", "head"],
                note="Weight drops into the floor on the beat; the classic hip-hop pocket."))
    mv.append(M("rock", "Funk rock", ["funk", "hiphop"], "groove", 1, (0.1, -0.2, -0.3, -0.6), 0.35,
                [(0, merge(plie(8), chest(-10), head(-8), root(dz=-0.02))), (0.5, merge(plie(14), chest(12), head(10), root(dz=0.02))),
                 (1, merge(plie(8), chest(-10), head(-8), root(dz=-0.02)))],
                accents=[0], loop=True, parts=["torso", "head", "legs"],
                note="Torso rocks back on the beat and forward on the 'and'."))
    mv.append(M("jack", "House jack", ["house"], "groove", 1, (0.3, 0.3, 0.2, -0.4), 0.5,
                [(0, merge(plie(6), chest(-6))), (0.35, merge(plie(16), chest(14), head(8))),
                 (1, merge(plie(6), chest(-6)))],
                accents=[0.35], sync=0.4, loop=True, parts=["torso", "legs"],
                note="Chest pumps in a wave through the body, slightly ahead of the upbeat."))
    mv.append(M("sway", "Two-sided sway", ["funk", "house", "hiphop"], "groove", 2, (-0.4, -0.6, -0.5, -0.7), 0.2,
                [(0, merge(weight("l"), plie(8), head(0, 0, 4))), (1, merge(weight("r"), plie(8), head(0, 0, -4))),
                 (2, merge(weight("l"), plie(8), head(0, 0, 4)))],
                accents=[0, 1], loop=True, parts=["hips", "torso"],
                note="Low-energy weight shift; what a dancer does while finding the groove."))
    # --- steps ---------------------------------------------------------------------
    mv.append(M("two_step", "Two-step", ["hiphop", "funk"], "step", 2, (0.2, 0.1, 0.2, -0.3), 0.45,
                # A foot leaves the floor only once the hips are over the other one, and the
                # hips cross only after it lands (DM16: the first version lifted the free
                # foot while the hips were still travelling toward it).
                [(0, merge(weight("l"), plie(14), root(dx=0.06))),
                 (0.25, merge(weight("l", 1.4), plie(10), root(dx=0.11), chest(0, 0, -4))),
                 (0.5, merge(weight("l", 1.4), lift("r", -20, 35), plie(6), root(dx=0.11), chest(0, 0, -4))),
                 (0.75, merge(weight("l", 1.0), plie(10), root(dx=0.08))),
                 (1, merge(weight("r"), plie(14), root(dx=-0.06))),
                 (1.25, merge(weight("r", 1.4), plie(10), root(dx=-0.11), chest(0, 0, 4))),
                 (1.5, merge(weight("r", 1.4), lift("l", -20, 35), plie(6), root(dx=-0.11), chest(0, 0, 4))),
                 (1.75, merge(weight("r", 1.0), plie(10), root(dx=-0.08))),
                 (2, merge(weight("l"), plie(14), root(dx=0.06)))],
                accents=[0, 1], loop=True, parts=["legs", "hips"],
                note="Step out, close in, other side."))
    mv.append(M("step_touch", "Step touch with claps", ["funk", "house"], "step", 2, (0.0, 0.2, 0.3, -0.2), 0.4,
                [(0, merge(weight("l"), plie(10), root(dx=0.08), arms((-25, 0, 18), (-95, 0, 0)))),
                 (1, merge(weight("r"), plie(10), root(dx=-0.08), arms((-32, -18, 6), (-105, 0, 0)), {"l_radiocarpal": [0, 0, 0]}), True),
                 (2, merge(weight("l"), plie(10), root(dx=0.08), arms((-25, 0, 18), (-95, 0, 0))))],
                accents=[1], loop=True, parts=["legs", "arms"], note="Clap lands on 2 and 4."))
    mv.append(M("kick_ball_change", "Kick ball change", ["funk", "house"], "footwork", 2, (0.3, 0.8, 0.6, 0.2), 0.65,
                # the kick needs the hips over the standing (left) foot first (DM16)
                [(0, merge(plie(10))),
                 (0.25, merge(weight("l", 1.4), plie(10), root(dx=0.11), chest(0, 0, -4))),
                 (0.5, merge(weight("l", 1.4), lift("r", -50, 10, -20), plie(6), chest(-6, 0, -4), root(dx=0.11)), True),
                 (0.75, merge(weight("r", 0.6), plie(16), root(dy=0.01))),
                 (1, merge(weight("l", 0.8), plie(14)), True),
                 (2, merge(plie(10)))],
                accents=[0.5, 0.75, 1], sync=0.9, parts=["legs", "feet"], start="neutral", end="neutral",
                note="Kick on the 'and', ball on the 'a', change on the beat: built for syncopation."))
    mv.append(M("running_man", "Running man", ["hiphop", "house"], "footwork", 2, (0.5, 0.5, 0.4, 0.1), 0.8,
                [(0, merge(lift("l", -60, 80), plie(14), arms((-20, 0, 8), (-90, 0, 0), sym=False, shoulder_r=(30, 0, -8), elbow_r=(-70, 0, 0)), root(dz=0.03))),
                 (0.5, merge(plie(20), root(dz=-0.03)), True),
                 (1, merge(lift("r", -60, 80), plie(14), arms((30, 0, 8), (-70, 0, 0), sym=False, shoulder_r=(-20, 0, -8), elbow_r=(-90, 0, 0)), root(dz=0.03))),
                 (1.5, merge(plie(20), root(dz=-0.03)), True),
                 (2, merge(lift("l", -60, 80), plie(14), arms((-20, 0, 8), (-90, 0, 0), sym=False, shoulder_r=(30, 0, -8), elbow_r=(-70, 0, 0)), root(dz=0.03)))],
                accents=[0.5, 1.5], loop=True, parts=["legs", "arms"], mirror=False))
    mv.append(M("heel_toe", "Heel-toe swivel", ["house"], "footwork", 2, (-0.2, 0.6, -0.2, -0.5), 0.6,
                [(0, merge(plie(12), {"l_hip": [0, 25, 0], "r_hip": [0, 25, 0], "root": [0.02, 0, 0, 0]})),
                 (0.5, merge(plie(16), {"l_hip": [0, -25, 0], "r_hip": [0, -25, 0], "root": [0.05, 0, 0, 0]})),
                 (1, merge(plie(12), {"l_hip": [0, 25, 0], "r_hip": [0, 25, 0], "root": [0.08, 0, 0, 0]})),
                 (1.5, merge(plie(16), {"l_hip": [0, -25, 0], "r_hip": [0, -25, 0], "root": [0.05, 0, 0, 0]})),
                 (2, merge(plie(12), {"l_hip": [0, 25, 0], "r_hip": [0, 25, 0], "root": [0.02, 0, 0, 0]}))],
                accents=[0.5, 1.5], sync=0.5, parts=["legs", "feet"], note="Toes fan in and out; the body glides."))
    mv.append(M("skate", "House skate", ["house"], "travel", 4, (-0.3, -0.2, -0.4, -0.7), 0.6,
                [(0, merge(weight("l"), plie(18), lift("r", 15, 20), root(dx=0.0), chest(10, 15))),
                 (1, merge(weight("r"), plie(18), lift("l", 15, 20), root(dx=-0.1), chest(10, -15))),
                 (2, merge(weight("l"), plie(18), lift("r", 15, 20), root(dx=0.0), chest(10, 15))),
                 (3, merge(weight("r"), plie(18), lift("l", 15, 20), root(dx=0.1), chest(10, -15))),
                 (4, merge(weight("l"), plie(18), lift("r", 15, 20), root(dx=0.0), chest(10, 15)))],
                accents=[0, 1, 2, 3], loop=True, parts=["legs", "torso"]))
    # --- arms and isolations ---------------------------------------------------
    mv.append(M("cabbage_patch", "Cabbage patch", ["hiphop", "funk"], "arms", 2, (0.1, -0.2, -0.6, -0.4), 0.5,
                [(0, merge(plie(12), arms((-70, 30, 10), (-110, 0, 0)), chest(0, 10))),
                 (0.5, merge(plie(18), arms((-60, -10, 25), (-100, 0, 0)), chest(0, 0, 6))),
                 (1, merge(plie(12), arms((-75, -30, 10), (-110, 0, 0)), chest(0, -10))),
                 (1.5, merge(plie(18), arms((-85, 10, 0), (-120, 0, 0)), chest(0, 0, -6))),
                 (2, merge(plie(12), arms((-70, 30, 10), (-110, 0, 0)), chest(0, 10)))],
                accents=[0, 1], loop=True, parts=["arms", "torso"]))
    mv.append(M("body_roll", "Body roll", ["hiphop", "funk"], "isolation", 4, (0.2, -0.8, -0.5, -0.8), 0.45,
                [(0, merge(plie(6), head(-15), chest(-10))),
                 (1, merge(plie(8), head(15), chest(-14), {"vl5": [-8, 0, 0]})),
                 (2, merge(plie(16), head(10), chest(18), {"vl5": [-14, 0, 0]})),
                 (3, merge(plie(22), head(0), chest(8), {"vl5": [18, 0, 0]})),
                 (4, merge(plie(6), head(-15), chest(-10)))],
                accents=[0], parts=["spine", "head"], note="Sustained wave from head to hips."))
    mv.append(M("shoulder_shimmy", "Shoulder shimmy", ["funk"], "isolation", 1, (-0.3, 0.9, -0.2, 0.0), 0.55,
                [(0, merge(plie(10), {"l_sternoclavicular": [0, 12, 0], "r_sternoclavicular": [0, 12, 0]}, chest(0, 6))),
                 (0.25, merge(plie(12), {"l_sternoclavicular": [0, -12, 0], "r_sternoclavicular": [0, -12, 0]}, chest(0, -6))),
                 (0.5, merge(plie(10), {"l_sternoclavicular": [0, 12, 0], "r_sternoclavicular": [0, 12, 0]}, chest(0, 6))),
                 (0.75, merge(plie(12), {"l_sternoclavicular": [0, -12, 0], "r_sternoclavicular": [0, -12, 0]}, chest(0, -6))),
                 (1, merge(plie(10), {"l_sternoclavicular": [0, 12, 0], "r_sternoclavicular": [0, 12, 0]}, chest(0, 6)))],
                accents=[0, 0.25, 0.5, 0.75], sync=0.6, loop=True, parts=["shoulders"]))
    mv.append(M("wop", "The wop", ["hiphop"], "isolation", 2, (0.4, 0.3, -0.3, -0.2), 0.6,
                [(0, merge(plie(12), chest(0, 0, 12), head(0, 0, -10), arms((-30, 0, 30), (-80, 0, 0)))),
                 (0.5, merge(plie(18), chest(0, 0, -12), head(0, 0, 10), arms((-30, 0, 10), (-80, 0, 0))), True),
                 (1, merge(plie(12), chest(0, 0, 12), head(0, 0, -10), arms((-30, 0, 30), (-80, 0, 0)))),
                 (1.5, merge(plie(18), chest(0, 0, -12), head(0, 0, 10), arms((-30, 0, 10), (-80, 0, 0))), True),
                 (2, merge(plie(12), chest(0, 0, 12), head(0, 0, -10), arms((-30, 0, 30), (-80, 0, 0))))],
                accents=[0.5, 1.5], sync=0.5, loop=True, parts=["torso", "head", "arms"]))
    mv.append(M("point", "Funk point", ["funk"], "arms", 4, (0.5, 0.7, 0.9, 0.3), 0.6,
                [(0, merge(weight("r"), plie(10), arms((-10, 0, 15), (-30, 0, 0)))),
                 (1, merge(weight("l"), plie(12), {"l_shoulder": [-20, 0, 150], "l_elbow": [-5, 0, 0], "r_shoulder": [-60, 0, 20], "r_elbow": [-100, 0, 0]}, head(-10, 20)), True),
                 (2, merge(weight("r"), plie(10), arms((-10, 0, 15), (-30, 0, 0)))),
                 (3, merge(weight("l"), plie(12), {"l_shoulder": [-40, 0, 30], "l_elbow": [-20, 0, 0], "r_shoulder": [-60, 0, 20], "r_elbow": [-100, 0, 0]}, head(10, -10)), True),
                 (4, merge(weight("r"), plie(10), arms((-10, 0, 15), (-30, 0, 0))))],
                accents=[1, 3], parts=["arms", "head"], note="Point up on 2, down-across on 4."))
    def wave(sd, abduct, bend, wrist):
        """One arm of the wave: abduction (deg), elbow bend (deg, never locked), wrist lift (+ up)."""
        g = 1 if sd == "l" else -1
        return {f"{sd}_shoulder": [0, -60 * g, abduct * g], f"{sd}_elbow": [-max(8, bend), 0, 0], f"{sd}_radiocarpal": [wrist, 0, 0]}
    mv.append(M("arm_wave", "Arm wave", ["hiphop", "house"], "arms", 4, (-0.6, -0.7, -0.6, -0.9), 0.4,
                # The elbow is a hinge (HAnim z limit ±5°): the wave's vertical ripple comes from
                # turning the upper arm in 60° so that elbow flexion drops the forearm (elbow pops
                # up), then the wrist extends to lift the hand (DM13).
                [(0, merge(plie(8), wave("l", 85, 30, 0), wave("r", 85, 30, 0))),
                 (1, merge(plie(10), wave("l", 95, 30, -30), wave("r", 70, 10, 0))),
                 (2, merge(plie(8), wave("l", 80, 8, 30), wave("r", 80, 30, 0), chest(0, 0, 5))),
                 (3, merge(plie(10), wave("l", 70, 10, 0), wave("r", 95, 30, -30), chest(0, 0, -5))),
                 (4, merge(plie(8), wave("l", 85, 30, 0), wave("r", 85, 30, 0)))],
                accents=[0], parts=["arms"], note="Popping wave, finger-tip to finger-tip."))
    # --- turns, hits, social ------------------------------------------------------
    mv.append(M("spin", "Spin", ["house", "funk", "hiphop"], "turn", 2, (-0.2, 0.4, -0.2, -0.6), 0.75,
                [(0, merge(plie(16), arms((-30, 0, 20), (-70, 0, 0)), root(yaw=0))),
                 (0.25, merge(plie(4), arms((-10, 0, 40), (-40, 0, 0)), lift("r", -15, 40), root(yaw=60))),
                 (1.25, merge(plie(4), arms((-10, 0, 40), (-40, 0, 0)), lift("r", -15, 40), root(yaw=300))),
                 (1.5, merge(plie(20), arms((-30, 0, 20), (-70, 0, 0)), root(yaw=360)), True),
                 (2, merge(plie(12), root(yaw=360)))],
                accents=[1.5], parts=["whole body"], note="Full turn, landing on the 'and' of 2."))
    mv.append(M("freeze", "Hit and freeze", ["hiphop", "funk", "house"], "hit", 2, (0.9, 1.0, 0.9, 0.9), 0.9,
                [(0, merge(plie(10))),
                 (0.1, merge(plie(28), {"l_shoulder": [-10, 0, 100], "l_elbow": [-60, 0, 0], "r_shoulder": [-80, 0, -20], "r_elbow": [-90, 0, 0]}, chest(-8, 20), head(-5, 30), weight("l")), True),
                 (1.5, merge(plie(28), {"l_shoulder": [-10, 0, 100], "l_elbow": [-60, 0, 0], "r_shoulder": [-80, 0, -20], "r_elbow": [-90, 0, 0]}, chest(-8, 20), head(-5, 30), weight("l"))),
                 (2, merge(plie(10)))],
                accents=[0.1], parts=["whole body"], note="Saved for drops and big accents."))
    mv.append(M("check_in", "Check-in", ["hiphop", "house", "funk"], "social", 2, (-0.3, -0.3, 0.8, -0.5), 0.3,
                [(0, merge(plie(10), head(0, 0, 0))),
                 (0.5, merge(plie(14), head(12, 25), chest(4, 12), root(yaw=10)), True),
                 (1, merge(plie(10), head(-6, 25), chest(2, 12), root(yaw=10))),
                 (1.5, merge(plie(14), head(12, 25), chest(4, 12), root(yaw=10)), True),
                 (2, merge(plie(10)))],
                accents=[0.5, 1.5], parts=["head", "torso"], check_in=True,
                note="Turn toward the partner and nod together; yaw is mirrored toward wherever they are."))
    mv.append(M("hand_clap_answer", "Call and answer clap", ["funk", "hiphop", "house"], "social", 2, (0.4, 0.9, 0.7, 0.2), 0.5,
                [(0, merge(plie(10), arms((-30, 0, 15), (-60, 0, 0)))),
                 (0.75, merge(plie(16), arms((-35, -22, 6), (-100, 0, 0)), head(8, 15)), True),
                 (1, merge(plie(10), arms((-30, 0, 15), (-60, 0, 0)))),
                 (1.5, merge(plie(16), arms((-35, -22, 6), (-100, 0, 0)), head(8, 15)), True),
                 (2, merge(plie(10)))],
                accents=[0.75, 1.5], sync=0.7, parts=["arms"], check_in=True,
                note="Answer the partner's phrase with syncopated claps."))
    # --- locking (funk): fast moves that stop dead and hold, then melt ------------------------------------------
    LOCKED = merge(plie(26), {"l_shoulder": [-15, 0, 60], "l_elbow": [-95, 0, 0], "l_radiocarpal": [-30, 0, 0],
                              "r_shoulder": [-15, 0, -60], "r_elbow": [-95, 0, 0], "r_radiocarpal": [-30, 0, 0]},
                   chest(10), head(-10))
    mv.append(M("lock", "The lock", ["funk"], "hit", 2, (0.9, 1.0, 0.2, 0.9), 0.8,
                [(0, merge(plie(10), arms((-20, 0, 20), (-40, 0, 0)))),
                 (0.25, LOCKED, True),
                 (1.5, LOCKED),
                 (2, merge(plie(10), arms((-20, 0, 20), (-40, 0, 0))))],
                accents=[0.25], parts=["whole body"],
                note="Snap into a crouch, elbows pulled back, and hold dead still: the freeze locking is named for."))
    def roll(k):
        """Forearms circling round each other in front of the chest; k = quarter of the circle."""
        y, z = [(20, 0), (0, 20), (-20, 0), (0, -20)][k % 4]
        return {"l_shoulder": [-40, 0, 20], "l_elbow": [-100, y, 0], "l_radiocarpal": [0, 0, z],
                "r_shoulder": [-40, 0, -20], "r_elbow": [-100, -y, 0], "r_radiocarpal": [0, 0, -z]}
    mv.append(M("wrist_roll", "Wrist roll to point", ["funk"], "arms", 2, (0.3, 0.6, 0.4, -0.2), 0.65,
                [(0, merge(plie(12), roll(0))), (0.25, merge(plie(14), roll(1))), (0.5, merge(plie(12), roll(2))),
                 (0.75, merge(plie(14), roll(3))),
                 (1, merge(weight("l"), plie(16), {"l_shoulder": [-80, 0, 20], "l_elbow": [-5, 0, 0],
                                                   "r_shoulder": [-20, 0, -30], "r_elbow": [-90, 0, 0]}, head(-5, 20)), True),
                 (1.75, merge(weight("l"), plie(16), {"l_shoulder": [-80, 0, 20], "l_elbow": [-5, 0, 0],
                                                      "r_shoulder": [-20, 0, -30], "r_elbow": [-90, 0, 0]}, head(-5, 20))),
                 (2, merge(plie(12), roll(0)))],
                accents=[1], parts=["arms", "head"], note="Roll the forearms round each other, then shoot a point and hold it."))
    mv.append(M("knee_drop_lock", "Knee drop and lock", ["funk"], "footwork", 2, (0.7, 0.8, 0.1, 0.6), 0.75,
                [(0, merge(plie(10))),
                 (0.5, merge(plie(40), lift("r", hip=-20, knee=70, ankle=10), chest(14), head(-8)), True),
                 (1, merge(plie(40), lift("r", hip=-20, knee=70, ankle=10), chest(14), head(-8))),
                 (1.5, merge(plie(18), arms((-30, 0, 40), (-70, 0, 0))), True),
                 (2, merge(plie(10)))],
                accents=[0.5, 1.5], parts=["legs", "torso"], note="Drop low on one knee, hold, spring back up into the arms."))
    # --- popping (hiphop): muscles flexed on the beat, segment by segment ------------------------------------------
    mv.append(M("arm_pop", "Arm pop (segments)", ["hiphop"], "isolation", 2, (0.8, 0.9, 0.5, 0.8), 0.6,
                [(0, merge(plie(10), arms((-10, 0, 10), (-60, 0, 0)))),
                 (0.5, merge(plie(14), {"l_shoulder": [-10, 0, 85], "l_elbow": [-90, 0, 0]}), True),
                 (1, merge(plie(10), {"l_shoulder": [-10, 0, 85], "l_elbow": [-10, 0, 0]}), True),
                 (1.5, merge(plie(14), {"l_shoulder": [-10, 0, 85], "l_elbow": [-10, 0, 0], "l_radiocarpal": [0, 0, 40]}), True),
                 (2, merge(plie(10), arms((-10, 0, 10), (-60, 0, 0))))],
                accents=[0.5, 1, 1.5], sync=0.5, parts=["arms"],
                note="Shoulder, then elbow, then wrist, one pop each on the 'and': the arm unfolds in hits."))
    mv.append(M("chest_pop", "Chest pop", ["hiphop"], "isolation", 1, (0.9, 1.0, 0.0, 0.9), 0.55,
                [(0, merge(plie(8), chest(0))), (0.1, merge(plie(12), chest(-16), head(6)), True),
                 (0.5, merge(plie(8), chest(2))), (1, merge(plie(8), chest(0)))],
                accents=[0.1], loop=True, parts=["torso"], note="The chest snaps forward on the beat and eases back."))
    mv.append(M("dime_stop", "Glide and dime stop", ["hiphop"], "isolation", 2, (0.2, 0.9, 0.6, 0.9), 0.5,
                [(0, merge(plie(10), arms((-20, 0, 10), (-80, 0, 0)), head(0, -20))),
                 (1.5, merge(plie(10), {"l_shoulder": [-80, -40, 10], "l_elbow": [-20, 0, 0],
                                        "r_shoulder": [-20, 0, -10], "r_elbow": [-80, 0, 0]}, head(0, 25)), True),
                 (1.9, merge(plie(10), {"l_shoulder": [-80, -40, 10], "l_elbow": [-20, 0, 0],
                                        "r_shoulder": [-20, 0, -10], "r_elbow": [-80, 0, 0]}, head(0, 25))),
                 (2, merge(plie(10), arms((-20, 0, 10), (-80, 0, 0)), head(0, -20)))],
                accents=[1.5], parts=["arms", "head"],
                note="A slow robot glide that stops dead on the beat (the stop is the move: lockstep on purpose)."))
    for m in mv:
        for i, r in REACH.get(m["id"], {}).items():
            m["keys"][i]["reach"] = r
    return mv


# -------------------------------------------------------------- ontology --
TTL_HEAD = """@prefix dance: <https://x3d.dance/ontology#> .
@prefix hanim: <https://x3d.dance/hanim#> .
@prefix x3d:   <https://www.web3d.org/specifications/X3dOntology4.0#> .
@prefix owl:   <http://www.w3.org/2002/07/owl#> .
@prefix rdfs:  <http://www.w3.org/2000/01/rdf-schema#> .
@prefix xsd:   <http://www.w3.org/2001/XMLSchema#> .

<https://x3d.dance/ontology> a owl:Ontology ;
  rdfs:label "x3d.dance movement ontology" ;
  rdfs:comment "Moves, Laban Effort qualities and HAnim joints. Builds on El Raheb & Ioannidis' Labanotation-based Dance Ontology (2011); links each move to the X3D HAnimMotion that performs it." .

dance:Move a owl:Class .
dance:MoveFamily a owl:Class .
dance:Genre a owl:Class .
dance:EffortFactor a owl:Class ; rdfs:comment "Laban Effort: Weight, Time, Space, Flow" .
dance:BodyPart a owl:Class .
dance:Dancer a owl:Class .
dance:Genome a owl:Class ; rdfs:comment "Evolved style parameters and move-transition weights of one dancer" .
dance:Rating a owl:Class ; rdfs:comment "A human-in-the-loop judgement of one phrase" .
dance:Phrase a owl:Class ; rdfs:comment "An 8-count (or other) span of a performance" .
hanim:Joint a owl:Class ; rdfs:seeAlso x3d:HAnimJoint .

dance:family a owl:ObjectProperty ; rdfs:domain dance:Move ; rdfs:range dance:MoveFamily .
dance:genre a owl:ObjectProperty ; rdfs:domain dance:Move ; rdfs:range dance:Genre .
dance:drives a owl:ObjectProperty ; rdfs:domain dance:Move ; rdfs:range hanim:Joint .
dance:canFollow a owl:ObjectProperty ; rdfs:domain dance:Move ; rdfs:range dance:Move .
dance:mirrorOf a owl:ObjectProperty, owl:SymmetricProperty .
dance:performedAs a owl:ObjectProperty ; rdfs:range x3d:HAnimMotion .
dance:beats a owl:DatatypeProperty ; rdfs:range xsd:decimal .
dance:energy a owl:DatatypeProperty ; rdfs:range xsd:decimal .
dance:syncopation a owl:DatatypeProperty ; rdfs:range xsd:decimal ; rdfs:comment "0 = on the beat, 1 = lives on the off-beats" .
dance:accentAt a owl:DatatypeProperty ; rdfs:range xsd:decimal ; rdfs:comment "beat offset of an accent inside the move" .
dance:effortWeight a owl:DatatypeProperty ; rdfs:range xsd:decimal ; rdfs:comment "-1 light .. +1 strong" .
dance:effortTime a owl:DatatypeProperty ; rdfs:range xsd:decimal ; rdfs:comment "-1 sustained .. +1 sudden" .
dance:effortSpace a owl:DatatypeProperty ; rdfs:range xsd:decimal ; rdfs:comment "-1 indirect .. +1 direct" .
dance:effortFlow a owl:DatatypeProperty ; rdfs:range xsd:decimal ; rdfs:comment "-1 free .. +1 bound" .
dance:checkIn a owl:DatatypeProperty ; rdfs:range xsd:boolean ; rdfs:comment "a social move aimed at the partner" .
"""


def lit(v):
    return f'"{v}"^^xsd:decimal' if isinstance(v, (int, float)) and not isinstance(v, bool) else (
        f'"{str(v).lower()}"^^xsd:boolean' if isinstance(v, bool) else '"' + str(v).replace('"', "'") + '"')


def ontology(moves):
    out = [TTL_HEAD]
    for f in FAMILIES:
        out.append(f"dance:{f} a dance:MoveFamily .")
    for g in GENRES:
        out.append(f"dance:{g} a dance:Genre .")
    for m in moves:
        joints = sorted({j for k in m["keys"] for j in k["pose"] if j != "root"})
        e = m["effort"]
        lines = [f"dance:{m['id']} a dance:Move", f"rdfs:label {lit(m['name'])}", f"dance:family dance:{m['family']}"]
        lines += [f"dance:genre dance:{g}" for g in m["genres"]]
        lines += [f"dance:beats {lit(m['beats'])}", f"dance:energy {lit(m['energy'])}", f"dance:syncopation {lit(m['syncopation'])}",
                  f"dance:effortWeight {lit(e['weight'])}", f"dance:effortTime {lit(e['time'])}",
                  f"dance:effortSpace {lit(e['space'])}", f"dance:effortFlow {lit(e['flow'])}",
                  f"dance:checkIn {lit(m['checkIn'])}"]
        lines += [f"dance:accentAt {lit(a)}" for a in m["accents"]]
        lines += [f"dance:drives hanim:{j}" for j in joints]
        lines.append(f"dance:performedAs <motions.x3d#Motion_{m['id']}>")
        if m["note"]:
            lines.append(f"rdfs:comment {lit(m['note'])}")
        out.append(" ;\n  ".join(lines) + " .")
    joints = sorted({j for m in moves for k in m["keys"] for j in k["pose"] if j != "root"})
    for j in joints:
        out.append(f"hanim:{j} a hanim:Joint ; rdfs:label \"{j}\" .")
    return "\n\n".join(out) + "\n"


def main():
    moves = build_moves()
    ids = [m["id"] for m in moves]
    assert len(ids) == len(set(ids))
    for m in moves:
        ts = [k["t"] for k in m["keys"]]
        assert ts == sorted(ts) and ts[0] == 0 and ts[-1] == m["beats"], m["id"]
    lib = {"version": "0.1", "units": {"angles": "degrees, Euler about HAnim joint axes; X3D order ZXY",
                                       "time": "beats", "root": "[dx, dy, dz metres, yaw degrees]"},
           "genres": list(GENRES), "families": list(FAMILIES), "moves": moves}
    json.dump(lib, open(os.path.join(HERE, "moves.json"), "w"), indent=1)
    open(os.path.join(HERE, "ontology.ttl"), "w").write(ontology(moves))
    print(f"{len(moves)} moves -> dance/moves.json, dance/ontology.ttl")


if __name__ == "__main__":
    main()
