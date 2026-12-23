"""Generate the lab's data: stage scenes (X3D 4.1 with HAnimPose, and a 4.0
fallback), per-dancer skeleton JSON for the runtime, and a copy of the move
library.   python3 tools/build_web.py [--loa 4]
"""
import argparse
import json
import math
import os
import shutil
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools"))
from hanim.humanoid import DANCERS, ROM, X, Figure, document, f, load_spec, metadata_set, mfstring, mh_skin_for, skin_for, write_humanoid  # noqa: E402

from soft import displacers as soft_tissue  # noqa: E402

PLACES = {"ada": (-0.75, 14), "rex": (0.75, -14)}  # x, yaw (deg) toward each other


def poses_xml(fig, prefix, moves, limit_moves=None):
    """HAnimPose per move: the move's first key, as independent HAnimJoint nodes."""
    out = []
    for m in moves:
        if limit_moves and m["id"] not in limit_moves:
            continue
        pose = m["keys"][0]["pose"]
        x = X(); x.depth = 4
        x.open("HAnimPose", DEF_=f"{prefix}_pose_{m['id']}", name=f"{m['id']}_start", loa=fig.loa,
               transitionDuration=0.35, description=f"{m['name']}: first key pose", cf="children")
        metadata_set(x, "x3d.dance.move", {"move": m["id"], "family": m["family"], "beats": float(m["beats"])})
        from web_euler import euler_to_rotation  # noqa
        for j, v in pose.items():
            if j == "root" or j not in fig.J:
                continue
            x.leaf("HAnimJoint", name=j, center=f(fig.J[j]["center"]), rotation=f(euler_to_rotation(*v)))
        x.close("HAnimPose")
        out.append("\n".join(x.lines))
    return out


def skeleton_json(fig, prefix):
    js = []
    for j in fig.joints:
        e = {"name": j["name"], "parent": j["parent"], "center": j["center"]}
        if j["name"] in ROM:
            lo, hi = ROM[j["name"]]
            e["llimit"] = [math.radians(v) for v in lo]
            e["ulimit"] = [math.radians(v) for v in hi]
        js.append(e)
    return {"name": prefix, "loa": fig.loa, "joints": js}


MH = {}


def mh_body(spec, key, loa):
    if key not in MH:
        centres, sk = mh_skin_for(spec, key, loa, os.path.join(ROOT, "web", "assets", "mh"))
        sk["tex_prefix"] = "assets/mh/"
        soft = soft_tissue.body(sk, centres, spec, DANCERS[key].gender)
        sk["displacers"], sk["live"] = soft_tissue.displacers(soft), soft_tissue.live(soft)
        MH[key] = (centres, sk)
    return MH[key]


def figure_for(spec, key, loa, body):
    if body == "mh":
        centres, sk = mh_body(spec, key, loa)
        return Figure(spec, DANCERS[key], loa, centres), sk
    fig = Figure(spec, DANCERS[key], loa)
    return fig, (skin_for(fig) if body == "skin" else None)


def stage(spec, moves, loa, version, body="mh"):
    x = X(); x.depth = 2
    x.leaf("WorldInfo", title="x3d.dance stage", info=mfstring(["Two HAnim 2.0 dancers driven by x3d.dance", f"X3D {version}"]))
    x.leaf("NavigationInfo", type=mfstring(["EXAMINE", "ANY"]), headlight="false")
    x.leaf("Background", skyColor="0.02 0.02 0.04 0.07 0.05 0.12", skyAngle="1.4", groundColor="0.02 0.02 0.03")
    x.leaf("Viewpoint", DEF_="View_front", description="Front", position="0 1.05 3.3", orientation="1 0 0 -0.04", centerOfRotation="0 0.95 0")
    x.leaf("Viewpoint", DEF_="View_wide", description="Wide", position="2.8 2.1 4.6", orientation="-0.37 0.92 0.12 0.62", centerOfRotation="0 0.95 0")
    x.leaf("Viewpoint", DEF_="View_low", description="Low", position="0 0.35 3.2", orientation="1 0 0 0.12", centerOfRotation="0 0.9 0")
    x.leaf("DirectionalLight", direction="-0.35 -0.75 -0.55", intensity="2.2", ambientIntensity="0.3", color="1 0.93 0.85")
    x.leaf("DirectionalLight", direction="0.5 -0.2 0.8", intensity="1.4", color="0.55 0.65 1")
    x.leaf("DirectionalLight", direction="0.2 -0.4 -1", intensity="0.7", color="1 0.85 0.95")
    x.leaf("PointLight", DEF_="BeatLight", location="0 3.2 1.5", radius="12", intensity="0", color="1 0.45 0.75")
    # dance floor
    x.open("Transform", translation="0 -0.01 0")
    x.open("Shape"); x.open("Appearance"); x.leaf("Material", DEF_="FloorMat", diffuseColor="0.09 0.08 0.11", specularColor="0.3 0.3 0.35", shininess="0.6"); x.close("Appearance")
    x.leaf("Box", size="7 0.02 5"); x.close("Shape"); x.close("Transform")
    pts, idx = [], []
    for i in range(-7, 8):
        a = len(pts); pts += [[i * 0.5, 0.001, -2.5], [i * 0.5, 0.001, 2.5]]; idx += [a, a + 1, -1]
    for k in range(-5, 6):
        a = len(pts); pts += [[-3.5, 0.001, k * 0.5], [3.5, 0.001, k * 0.5]]; idx += [a, a + 1, -1]
    x.open("Shape"); x.open("Appearance"); x.leaf("Material", DEF_="GridMat", emissiveColor="0.16 0.1 0.24"); x.close("Appearance")
    x.open("IndexedLineSet", coordIndex=" ".join(map(str, idx))); x.leaf("Coordinate", point=", ".join(f(p) for p in pts)); x.close("IndexedLineSet")
    x.close("Shape")
    for key, (px, yaw) in PLACES.items():
        d = DANCERS[key]
        fig, skin = figure_for(spec, key, loa, body)
        x.open("Transform", DEF_=f"{d.name}_place", translation=f([px, 0, 0]), rotation=f([0, 1, 0, math.radians(yaw)]))
        poses = poses_xml(fig, d.name, moves) if version == "4.1" else None
        write_humanoid(x, fig, d.name, version, poses=poses, skin=skin)
        x.close("Transform")
    return document("\n".join(x.lines), f"stage-{version}.x3d", version,
                    f"x3d.dance stage: Ada and Rex, HAnim 2.0 LOA-{loa} mannequins" + (", with HAnimPose per move" if version == "4.1" else ""))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--loa", type=int, default=4)
    ap.add_argument("--body", default="mh", choices=["mh", "skin", "mannequin"])
    a = ap.parse_args()
    spec = load_spec()
    lib = json.load(open(os.path.join(ROOT, "dance", "moves.json")))
    data = os.path.join(ROOT, "web", "data")
    os.makedirs(data, exist_ok=True)
    ap_body = a.body
    for key, d in DANCERS.items():
        fig, _ = figure_for(spec, key, a.loa, ap_body)
        json.dump(skeleton_json(fig, d.name), open(os.path.join(data, f"skeleton_{key}.json"), "w"))
    if a.body == "mh":
        json.dump({key: mh_body(spec, key, a.loa)[1]["live"] for key in DANCERS}, open(os.path.join(data, "soft.json"), "w"), indent=1)
    shutil.copy(os.path.join(ROOT, "dance", "moves.json"), os.path.join(data, "moves.json"))
    shutil.copy(os.path.join(ROOT, "dance", "ontology.ttl"), os.path.join(data, "ontology.ttl"))
    for name in ("limits.json", "rules.json", "trained.json"):   # Loom artefacts the lab reads
        src = os.path.join(ROOT, "dance", name)
        if os.path.exists(src):
            shutil.copy(src, os.path.join(data, name))
    for v in ("4.1", "4.0"):
        open(os.path.join(ROOT, "web", f"stage-{v}.x3d"), "w").write(stage(spec, lib["moves"], a.loa, v, a.body))
    open(os.path.join(ROOT, "web", "stage-4.0-mannequin.x3d"), "w").write(stage(spec, lib["moves"], a.loa, "4.0", "mannequin"))
    print(f"web/stage-4.1.x3d, web/stage-4.0.x3d ({a.body}), web/stage-4.0-mannequin.x3d, web/data/*.json written")


if __name__ == "__main__":
    main()
