"""x3d.dance in Blender: X3D stays the source of truth.

  * X3D node editor: a custom node tree ("X3D Scene") where HAnim/X3D nodes are
    editor nodes and the scene graph is the links. Import an .x3d into a tree,
    edit centers/limits/metadata in the editor, export the tree back to .x3d
    (lossless: geometry under segments rides along as XML payload).
  * HAnim armature from a tree: bones named by HAnim joint names, mannequin
    parts parented to bones.
  * Performances: HAnimMotion channels (19774-2, degrees, ZXY) → Blender action.

Run headless (bpy module or `blender -b -P`):
  python3 -m blender.x3d_dance_blender roundtrip web/stage-4.1.x3d out/blender/roundtrip.x3d
  python3 -m blender.x3d_dance_blender perform out/performance.x3d out/blender/perf.blend [--render out/blender/sheet.png]
Inside Blender (Scripting tab): run this file to register the editor; then
  bpy.ops.x3d_dance.import_tree(filepath=...), bpy.ops.x3d_dance.export_tree(filepath=...)
"""
from __future__ import annotations

import math
import os
import sys
import xml.etree.ElementTree as ET

import bpy
from bpy.props import FloatVectorProperty, IntProperty, StringProperty
from bpy.types import Node, NodeSocket, NodeTree, Operator
from mathutils import Matrix, Quaternion, Vector

TREE = "X3DDanceTreeType"
HANIM = {"HAnimHumanoid", "HAnimJoint", "HAnimSegment", "HAnimSite", "HAnimMotion", "HAnimPose", "HAnimDisplacer"}
META = {"MetadataSet", "MetadataString", "MetadataFloat", "MetadataDouble", "MetadataInteger", "MetadataBoolean"}
C = Matrix.Rotation(math.radians(90), 4, "X")  # X3D (x,y,z) -> Blender (x,-z,y)
CQ = C.to_quaternion()


def x3d_to_b(v):
    return Vector((v[0], -v[2], v[1]))


# ------------------------------------------------------------ node editor --
class X3DDanceTree(NodeTree):
    """X3D scene graph as a node tree (one node per X3D node)."""
    bl_idname = TREE
    bl_label = "X3D Scene (x3d.dance)"
    bl_icon = "ARMATURE_DATA"


class X3DChildSocket(NodeSocket):
    bl_idname = "X3DChildSocket"
    bl_label = "X3D field"

    def draw(self, context, layout, node, text):
        layout.label(text=text)

    def draw_color(self, context, node):
        return (0.95, 0.55, 0.2, 1.0)


class X3DNodeBase:
    @classmethod
    def poll(cls, ntree):
        return ntree.bl_idname == TREE


def make_node_class(tag: str):
    """One editor node class per X3D node type; fields live as string props."""
    def init(self, context):
        self.inputs.new("X3DChildSocket", "parent")
        self.outputs.new("X3DChildSocket", "children")

    def draw_buttons(self, context, layout):
        layout.prop(self, "x3d_name", text="name")
        if self.x3d_tag == "HAnimJoint":
            layout.prop(self, "center")
        layout.prop(self, "x3d_def", text="DEF")

    attrs = {
        "bl_idname": f"X3DDance_{tag}", "bl_label": tag, "x3d_tag": tag,
        "__annotations__": {
            "x3d_def": StringProperty(name="DEF"),
            "x3d_name": StringProperty(name="name"),
            "x3d_cf": StringProperty(name="containerField"),
            "x3d_attrs": StringProperty(name="attributes (XML)"),   # all other fields, verbatim
            "x3d_payload": StringProperty(name="payload (XML)"),     # non-HAnim children, verbatim
            "center": FloatVectorProperty(name="center", size=3),
            "order": IntProperty(name="order"),
        },
        "init": init, "draw_buttons": draw_buttons,
    }
    return type(f"X3DDance_{tag}", (X3DNodeBase, Node), attrs)


NODE_TAGS = sorted(HANIM | {"Transform", "Group", "Scene"})
NODE_CLASSES = [make_node_class(t) for t in NODE_TAGS]


def _attrs_xml(el, skip=("DEF", "name", "containerField", "center")):
    from xml.sax.saxutils import quoteattr
    return " ".join(f"{k}={quoteattr(v)}" for k, v in el.attrib.items() if k not in skip)


def tree_from_x3d(path: str, name: str = None) -> NodeTree:
    """Import: X3D → node tree. HAnim + grouping nodes become editor nodes;
    everything else under them is kept verbatim as payload."""
    root = ET.parse(path).getroot()
    scene = root.find("Scene")
    nt = bpy.data.node_groups.new(name or os.path.basename(path), TREE)
    nt["x3d_head"] = ET.tostring(root.find("head"), encoding="unicode")
    nt["x3d_version"] = root.get("version", "4.0")
    counter = [0]

    def add(el, parent_node, depth):
        tag = el.tag if el.tag in NODE_TAGS else None
        if tag is None:
            return False
        n = nt.nodes.new(f"X3DDance_{tag}")
        n.x3d_def = el.get("DEF") or ""
        n.x3d_name = el.get("name") or el.get("USE") or ""
        n.x3d_cf = el.get("containerField") or ""
        n.x3d_attrs = _attrs_xml(el, skip=("DEF", "name", "containerField", "center", "USE")) + (f' USE="{el.get("USE")}"' if el.get("USE") else "")
        if el.get("center"):
            n.center = [float(v) for v in el.get("center").split()]
        n.order = counter[0]; counter[0] += 1
        n.location = (depth * 260, -counter[0] * 30)
        n.label = f"{tag} {n.x3d_name}".strip()
        if parent_node is not None:
            nt.links.new(parent_node.outputs["children"], n.inputs["parent"])
        payload = []
        for c in el:
            if not add(c, n, depth + 1):
                payload.append(ET.tostring(c, encoding="unicode"))
        n.x3d_payload = "".join(payload)
        return True

    top = nt.nodes.new("X3DDance_Scene"); top.order = -1; top.label = "Scene"
    payload = []
    for c in scene:
        if not add(c, top, 1):
            payload.append(ET.tostring(c, encoding="unicode"))
    top.x3d_payload = "".join(payload)
    return nt


def x3d_from_tree(nt: NodeTree) -> str:
    """Export: node tree → X3D text (children in their original order)."""
    kids = {}
    for l in nt.links:
        kids.setdefault(l.from_node.name, []).append(l.to_node)
    top = next(n for n in nt.nodes if n.x3d_tag == "Scene")

    def emit(n, ind):
        a = [f'DEF="{n.x3d_def}"'] if n.x3d_def else []
        if n.x3d_name and "USE=" not in n.x3d_attrs:
            from xml.sax.saxutils import quoteattr
            a.append(f"name={quoteattr(n.x3d_name)}")
        if n.x3d_cf:
            a.append(f'containerField="{n.x3d_cf}"')
        if n.x3d_tag == "HAnimJoint" and "USE=" not in n.x3d_attrs:
            a.append('center="%s"' % " ".join(f"{v:.4f}".rstrip("0").rstrip(".") or "0" for v in n.center))
        if n.x3d_attrs:
            a.append(n.x3d_attrs)
        ch = sorted(kids.get(n.name, []), key=lambda m: m.order)
        inner = n.x3d_payload + "".join(emit(c, ind + 1) for c in ch)
        open_ = f"<{n.x3d_tag} {' '.join(a)}".rstrip()
        return f"{open_}>{inner}</{n.x3d_tag}>" if inner else f"{open_}/>"

    ch = sorted(kids.get(top.name, []), key=lambda m: m.order)
    body = top.x3d_payload + "".join(emit(c, 2) for c in ch)
    v = nt.get("x3d_version", "4.0")
    return (f"<?xml version='1.0' encoding='UTF-8'?>\n<X3D profile='Immersive' version='{v}' "
            f"xmlns:xsd='http://www.w3.org/2001/XMLSchema-instance' "
            f"xsd:noNamespaceSchemaLocation='https://www.web3d.org/specifications/x3d-{v}.xsd'>\n"
            f"{nt['x3d_head']}\n<Scene>{body}</Scene>\n</X3D>\n")


# --------------------------------------------------------------- armature --
def armature_from_tree(nt: NodeTree, humanoid_prefix: str) -> bpy.types.Object:
    joints = [n for n in nt.nodes if n.x3d_tag == "HAnimJoint" and n.x3d_def.startswith(humanoid_prefix + "_") and "USE=" not in n.x3d_attrs]
    parent = {}
    for l in nt.links:
        if l.to_node.x3d_tag == "HAnimJoint" and l.from_node.x3d_tag == "HAnimJoint":
            parent[l.to_node.x3d_name] = l.from_node.x3d_name
    centers = {n.x3d_name: Vector(n.center) for n in joints}
    kids = {}
    for c, p in parent.items():
        kids.setdefault(p, []).append(c)
    arm = bpy.data.armatures.new(f"{humanoid_prefix}_HAnim")
    ob = bpy.data.objects.new(f"{humanoid_prefix}", arm)
    bpy.context.scene.collection.objects.link(ob)
    bpy.context.view_layer.objects.active = ob
    bpy.ops.object.mode_set(mode="EDIT")
    eb = {}
    for n in sorted(joints, key=lambda n: n.order):
        name = n.x3d_name
        b = arm.edit_bones.new(name)
        head = x3d_to_b(centers[name])
        ks = kids.get(name, [])
        if ks:
            tail = sum((x3d_to_b(centers[k]) for k in ks), Vector()) / len(ks)
        else:
            tail = head + Vector((0, 0, 0.03))
        if (tail - head).length < 0.01:
            tail = head + Vector((0, 0, 0.03))
        b.head, b.tail = head, tail
        eb[name] = b
    for c, p in parent.items():
        if c in eb and p in eb:
            eb[c].parent = eb[p]
    bpy.ops.object.mode_set(mode="OBJECT")
    ob["hanim_prefix"] = humanoid_prefix
    return ob


def mannequin(ob):
    """Capsule per bone with the X3D mannequin's body-part radii, parented to the bone."""
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    from hanim.humanoid import load_spec, radius_for
    seg_of = {s["joint"]: s["name"] for s in load_spec()["segments"]}
    mat = bpy.data.materials.new(f"{ob.name}_mat")
    mat.use_nodes = True
    col = (0.85, 0.32, 0.4, 1) if ob.name.startswith("Ada") else (0.12, 0.52, 0.6, 1)
    mat.node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value = col
    mat.diffuse_color = col
    for b in ob.data.bones:
        seg = seg_of.get(b.name, "")
        r = radius_for(seg)
        L = b.length
        if seg == "skull":
            bpy.ops.mesh.primitive_uv_sphere_add(radius=0.1, segments=16, ring_count=10)
            part = bpy.context.active_object
            part.scale = (0.9, 1.0, 1.15)
            off = Matrix.Translation((0, 0.11, 0.01))
        elif L < 0.012 or r < 0.007:
            continue
        else:
            bpy.ops.mesh.primitive_cylinder_add(vertices=12, radius=r, depth=L)
            part = bpy.context.active_object
            part.data.transform(Matrix.Translation((0, 0, L / 2)))
            part.data.transform(Matrix.Rotation(math.radians(-90), 4, "X"))  # +Z -> +Y (bone axis)
            if seg in ("pelvis", "sacrum") or (seg[:1] in "lt" and seg[1:].isdigit()):
                part.scale = (1.35, 1.0, 0.85)
            off = Matrix()
        part.data.materials.append(mat)
        part.name = f"{ob.name}_{b.name}_part"
        part.parent = ob; part.parent_type = "BONE"; part.parent_bone = b.name
        part.matrix_parent_inverse = Matrix.Translation((0, -L, 0)) @ off  # bone-parent origin is the tail


def skin_shapes_from_x3d(hum, arm_ob, base_dir):
    """Multi-shape HAnim skin (body, hair, clothes… as IndexedFaceSets with UVs and
    textures, all indexing one skinCoord) -> one mesh object per shape."""
    sc = next((c for c in hum if c.get("containerField") == "skinCoord"), None)
    shapes = [c for c in hum if c.tag == "Shape" and c.get("containerField") == "skin" and c.find("IndexedFaceSet") is not None]
    if sc is None or not shapes:
        return None
    nums = lambda s: [float(v) for v in s.replace(",", " ").split()]
    P = nums(sc.get("point")); NV = len(P) // 3
    groups = {}
    for j in hum.iter("HAnimJoint"):
        if j.get("USE") or not j.get("skinCoordIndex"):
            continue
        groups[j.get("name")] = list(zip([int(i) for i in j.get("skinCoordIndex").split()], [float(w) for w in j.get("skinCoordWeight").split()]))
    obs = []
    for sh in shapes:
        ifs = sh.find("IndexedFaceSet")
        ci = [int(v) for v in ifs.get("coordIndex").split()]
        faces, f = [], []
        for v in ci:
            if v < 0:
                faces.append(f); f = []
            else:
                f.append(v)
        used = sorted({v for fc in faces for v in fc}); remap = {v: i for i, v in enumerate(used)}
        verts = [tuple(x3d_to_b(P[3 * v:3 * v + 3])) for v in used]
        me = bpy.data.meshes.new(sh.get("DEF") or "skin")
        me.from_pydata(verts, [], [[remap[v] for v in fc] for fc in faces])
        for poly in me.polygons:
            poly.use_smooth = True
        tc = ifs.find("TextureCoordinate")
        if tc is not None and ifs.get("texCoordIndex"):
            UV = nums(tc.get("point")); ti = [int(v) for v in ifs.get("texCoordIndex").split() if v != "-1"]
            uvl = me.uv_layers.new(name="UVMap")
            for k, loop in enumerate(uvl.data):
                loop.uv = (UV[2 * ti[k]], UV[2 * ti[k] + 1])
        ob = bpy.data.objects.new(me.name, me)
        bpy.context.scene.collection.objects.link(ob)
        for jn, lst in groups.items():
            sel = [(remap[i], w) for i, w in lst if i in remap]
            if sel:
                g = ob.vertex_groups.new(name=jn)
                for i, w in sel:
                    g.add([i], w, "REPLACE")
        mod = ob.modifiers.new("HAnim", "ARMATURE"); mod.object = arm_ob
        ob.parent = arm_ob
        # material: PhysicalMaterial baseColor + baseTexture; MASK alpha for hair/brows/lashes
        app = sh.find("Appearance"); pm = app.find("PhysicalMaterial") if app is not None else None
        mat = bpy.data.materials.new(me.name + "_mat"); mat.use_nodes = True
        bsdf = mat.node_tree.nodes["Principled BSDF"]
        if pm is not None:
            bc = nums(pm.get("baseColor", "1 1 1"))
            bsdf.inputs["Base Color"].default_value = (*bc, 1)
            bsdf.inputs["Roughness"].default_value = float(pm.get("roughness", "0.5"))
            it = pm.find("ImageTexture")
            if it is not None:
                url = it.get("url").strip().strip('"').split('" "')[0]
                path = os.path.join(base_dir, url)
                if os.path.exists(path):
                    tex = mat.node_tree.nodes.new("ShaderNodeTexImage"); tex.image = bpy.data.images.load(path)
                    mat.node_tree.links.new(tex.outputs["Color"], bsdf.inputs["Base Color"])
                    if app.get("alphaMode") == "MASK":
                        mat.node_tree.links.new(tex.outputs["Alpha"], bsdf.inputs["Alpha"])
                        try:
                            mat.blend_method = "CLIP"
                        except Exception:
                            pass
        me.materials.append(mat)
        obs.append(ob)
    return obs


def skin_from_x3d(hum, arm_ob):
    """HAnim skin (skinCoord + IndexedTriangleSet + per-joint weights) -> mesh with
    vertex groups, vertex colours and an Armature modifier. None if no skin."""
    sc = next((c for c in hum if c.get("containerField") == "skinCoord"), None)
    shape = next((c for c in hum if c.tag == "Shape" and c.get("containerField") == "skin"), None)
    if sc is None or shape is None:
        return None
    nums = lambda s: [float(v) for v in s.replace(",", " ").split()]
    P = nums(sc.get("point")); V = [x3d_to_b(P[i:i + 3]) for i in range(0, len(P), 3)]
    its = shape.find("IndexedTriangleSet")
    idx = [int(v) for v in its.get("index").split()]
    F = [tuple(idx[i:i + 3]) for i in range(0, len(idx), 3)]
    me = bpy.data.meshes.new(f"{arm_ob.name}_skin")
    me.from_pydata([tuple(v) for v in V], [], F)
    me.update()
    for poly in me.polygons:
        poly.use_smooth = True
    col = its.find("Color")
    if col is not None:
        C = nums(col.get("color"))
        attr = me.color_attributes.new("outfit", "FLOAT_COLOR", "POINT")
        for i in range(len(V)):
            attr.data[i].color = (C[3 * i], C[3 * i + 1], C[3 * i + 2], 1.0)
    ob = bpy.data.objects.new(f"{arm_ob.name}_skin", me)
    bpy.context.scene.collection.objects.link(ob)
    for j in hum.iter("HAnimJoint"):
        if j.get("USE") or not j.get("skinCoordIndex"):
            continue
        g = ob.vertex_groups.new(name=j.get("name"))
        for i, w in zip(j.get("skinCoordIndex").split(), j.get("skinCoordWeight").split()):
            g.add([int(i)], float(w), "REPLACE")
    mod = ob.modifiers.new("HAnim", "ARMATURE"); mod.object = arm_ob
    ob.parent = arm_ob
    mat = bpy.data.materials.new(f"{arm_ob.name}_outfit"); mat.use_nodes = True
    nt = mat.node_tree; bsdf = nt.nodes["Principled BSDF"]
    ca = nt.nodes.new("ShaderNodeVertexColor"); ca.layer_name = "outfit"
    nt.links.new(ca.outputs["Color"], bsdf.inputs["Base Color"])
    bsdf.inputs["Roughness"].default_value = 0.55
    me.materials.append(mat)
    return ob


# ------------------------------------------------------------ performance --
def euler_zxy_quat(xd, yd, zd):
    """Same quaternion as web/src/math.js quatFromEuler(..., 'ZXY')."""
    x, y, z = (math.radians(v) / 2 for v in (xd, yd, zd))
    sx, sy, sz, cx, cy, cz = math.sin(x), math.sin(y), math.sin(z), math.cos(x), math.cos(y), math.cos(z)
    return Quaternion((cx * cy * cz - sx * sy * sz, sx * cy * cz - cx * sy * sz, cx * sy * cz + sx * cy * sz, cx * cy * sz + sx * sy * cz))


def action_from_motion(ob, motion_el, fps=None):
    joints = motion_el.get("joints").split()
    groups, cur = [], None
    for tok in motion_el.get("channels").split():
        if tok.isdigit():
            cur = []; groups.append(cur)
        else:
            cur.append(tok)
    vals = [float(v) for v in motion_el.get("values").split()]
    per = sum(len(g) for g in groups)
    nframes = len(vals) // per
    fd = float(motion_el.get("frameDuration", "0.1"))
    scene = bpy.context.scene
    scene.render.fps = round(1 / fd)
    scene.frame_start, scene.frame_end = 1, nframes
    pb = ob.pose.bones
    rest = {b.name: b.bone.matrix_local.to_quaternion() for b in pb}
    rest_m = {b.name: b.bone.matrix_local.to_3x3() for b in pb}
    for b in pb:
        b.rotation_mode = "QUATERNION"
    v = 0
    for f in range(nframes):
        for jn, g in zip(joints, groups):
            d = {}
            for ch in g:
                d[ch] = vals[v]; v += 1
            if jn not in pb:
                continue
            q = euler_zxy_quat(d.get("Xrotation", 0), d.get("Yrotation", 0), d.get("Zrotation", 0))
            qb = CQ @ q @ CQ.inverted()
            B = rest[jn]
            pb[jn].rotation_quaternion = B.inverted() @ qb @ B
            pb[jn].keyframe_insert("rotation_quaternion", frame=f + 1)
            if "Xposition" in d:
                t = x3d_to_b((d["Xposition"], d["Yposition"], d["Zposition"]))
                pb[jn].location = rest_m[jn].inverted() @ t
                pb[jn].keyframe_insert("location", frame=f + 1)
    return nframes


# ----------------------------------------------------------------- render --
def render_sheet(path, frames, size=(480, 360)):
    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    scene.cycles.samples = 16
    scene.cycles.device = "CPU"
    scene.render.resolution_x, scene.render.resolution_y = size
    cam = bpy.data.objects.new("cam", bpy.data.cameras.new("cam"))
    scene.collection.objects.link(cam)
    cam.location = (0, -3.6, 1.15); cam.rotation_euler = (math.radians(86), 0, 0)
    scene.camera = cam
    sun = bpy.data.objects.new("sun", bpy.data.lights.new("sun", "SUN"))
    sun.data.energy = 3.0; sun.rotation_euler = (math.radians(50), math.radians(10), math.radians(-30))
    scene.collection.objects.link(sun)
    world = bpy.data.worlds.new("w"); world.color = (0.05, 0.04, 0.08); scene.world = world
    outs = []
    base = os.path.splitext(path)[0]
    for f in frames:
        scene.frame_set(f)
        scene.render.filepath = f"{base}_f{f:04d}.png"
        bpy.ops.render.render(write_still=True)
        outs.append(scene.render.filepath)
    return outs


# --------------------------------------------------------------- operators --
class X3DDANCE_OT_import_tree(Operator):
    bl_idname = "x3d_dance.import_tree"; bl_label = "Import X3D as node tree"
    filepath: StringProperty(subtype="FILE_PATH")

    def execute(self, context):
        tree_from_x3d(self.filepath); return {"FINISHED"}


class X3DDANCE_OT_export_tree(Operator):
    bl_idname = "x3d_dance.export_tree"; bl_label = "Export node tree as X3D"
    filepath: StringProperty(subtype="FILE_PATH")
    tree: StringProperty()

    def execute(self, context):
        nt = bpy.data.node_groups[self.tree] if self.tree else next(g for g in bpy.data.node_groups if g.bl_idname == TREE)
        open(self.filepath, "w").write(x3d_from_tree(nt)); return {"FINISHED"}


CLASSES = [X3DDanceTree, X3DChildSocket, *NODE_CLASSES, X3DDANCE_OT_import_tree, X3DDANCE_OT_export_tree]


def register():
    for c in CLASSES:
        try:
            bpy.utils.register_class(c)
        except ValueError:
            pass


def main(argv):
    register()
    cmd = argv[0]
    if cmd == "roundtrip":
        src, dst = argv[1], argv[2]
        nt = tree_from_x3d(src)
        os.makedirs(os.path.dirname(os.path.abspath(dst)), exist_ok=True)
        open(dst, "w").write(x3d_from_tree(nt))
        counts = {}
        for n in nt.nodes:
            counts[n.x3d_tag] = counts.get(n.x3d_tag, 0) + 1
        print(f"tree '{nt.name}': {len(nt.nodes)} nodes, {len(nt.links)} links; {counts}")
        print("wrote", dst)
    elif cmd == "perform":
        src, blend = argv[1], argv[2]
        render = argv[argv.index("--render") + 1] if "--render" in argv else None
        bpy.ops.wm.read_factory_settings(use_empty=True)
        register()
        nt = tree_from_x3d(src, "performance")
        root = ET.parse(src).getroot()
        made = []
        for hum in root.iter("HAnimHumanoid"):
            prefix = hum.get("name")
            ob = armature_from_tree(nt, prefix)
            place = next((t for t in root.iter("Transform") if t.get("DEF") == f"{prefix}_place"), None)
            if place is not None and place.get("translation"):
                ob.location = x3d_to_b([float(v) for v in place.get("translation").split()])
            if skin_shapes_from_x3d(hum, ob, os.path.dirname(os.path.abspath(src))) is None and skin_from_x3d(hum, ob) is None:
                mannequin(ob)
            mo = hum.find("HAnimMotion")
            n = action_from_motion(ob, mo) if mo is not None else 0
            made.append((prefix, len(ob.data.bones), n))
        os.makedirs(os.path.dirname(os.path.abspath(blend)), exist_ok=True)
        bpy.ops.wm.save_as_mainfile(filepath=os.path.abspath(blend))
        print("armatures:", made, "->", blend)
        if render:
            fe = bpy.context.scene.frame_end
            outs = render_sheet(render, [1, max(1, fe // 3), max(1, 2 * fe // 3), fe])
            print("rendered", outs)


if __name__ == "__main__":
    main(sys.argv[1:])
