"""Animals from the free rigged and animated packs (assets_cc0/animals). Runs inside Blender only.

`build_animal` is the job step: it imports one pack animal (a GLB with its skeleton and clips),
keeps only the skinned meshes and the skeleton, turns it to face -Y (ModelGen's front), scales it
to the animal's real size, stands it on the floor in its idle pose, recolours its coat when asked,
and names its clips plainly ("Walk", "Gallop"). The skeleton is tagged like a character's
(character_body.RIG_KEY) and every clip is kept with it, so the clip strips, the exports and the
game files treat it as they treat a character. `scan` reads a pack file for the catalogue.
"""

import math

import bpy
from mathutils import Vector

from . import character_body as cb
from . import helpers as h

EYE_WORDS = ("eye", "pupil", "iris")
SHADE_WORDS = ("main_dark", "main_light", "main")   # the Ultimate pack's coat and its two shades
IDLE_NAMES = ("Idle", "Swim", "Idle_2")


def _linear(color):
    return tuple(c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in tuple(color)[:3])


def _import(path):
    """Import the pack file; returns (armature, skinned meshes). Everything else the importer made
    (its root empty, the bones' end markers, the bone-shape sphere) is removed."""
    before, had = set(bpy.data.objects), set(bpy.data.actions)
    bpy.ops.import_scene.gltf(filepath=str(path))
    new = [o for o in bpy.data.objects if o not in before]
    for act in [a for a in bpy.data.actions if a in had]:  # clips of anything brought in before
        bpy.data.actions.remove(act)
    arm = next((o for o in new if o.type == "ARMATURE"), None)
    if arm is None:
        raise RuntimeError(f"{path} holds no skeleton")
    meshes = [o for o in new if o.type == "MESH" and len(o.data.polygons)
              and any(m.type == "ARMATURE" and m.object == arm for m in o.modifiers)]
    if not meshes:
        raise RuntimeError(f"{path} holds no mesh skinned to its skeleton")
    world = arm.matrix_world.copy()
    arm.parent = None
    arm.matrix_world = world
    for o in new:
        if o is not arm and o not in meshes:
            bpy.data.objects.remove(o, do_unlink=True)
    for o in meshes:
        if o.parent is not arm:
            w = o.matrix_world.copy()
            o.parent = arm
            o.matrix_world = w
    for coll in list(bpy.data.collections):
        if coll.name.startswith("glTF_not_exported") and not coll.objects:
            bpy.data.collections.remove(coll)
    return arm, meshes


CLIP_WORDS = ("Idle", "Walk", "Run", "Jump", "Attack", "Death", "Swim", "Gallop", "Eating")


def clean_clip_name(name):
    """ "AnimalArmature|Gallop_Jump" -> "Gallop_Jump"; "Armature|Swim.001" -> "Swim"; the dinosaur
    pack's "Armature|TRex_Walk" -> "Walk"."""
    name = str(name).split("|")[-1]
    if "." in name and name.rsplit(".", 1)[-1].isdigit():
        name = name.rsplit(".", 1)[0]
    head, _, rest = name.partition("_")
    if rest and head not in CLIP_WORDS and rest.split("_")[0] in CLIP_WORDS:
        name = rest
    return name


def _clips(arm):
    """Every clip of the skeleton once, under its plain name, kept with the file; the importer's
    copies (the Ultimate pack stores each clip twice) are removed. Returns the actions by name."""
    keep = {}
    for act in sorted(bpy.data.actions, key=lambda a: ("|" not in a.name, a.name)):
        name = clean_clip_name(act.name)
        if name in keep:
            continue
        keep[name] = act
    for act in list(bpy.data.actions):
        if act not in keep.values():
            bpy.data.actions.remove(act)
    for name, act in keep.items():
        act.name = name
        act.use_fake_user = True
    if arm.animation_data is None:
        arm.animation_data_create()
    for track in list(arm.animation_data.nla_tracks):
        arm.animation_data.nla_tracks.remove(track)
    return keep


def _set_clip(arm, act):
    arm.animation_data.action = act
    slots = getattr(act, "slots", None)
    if slots and hasattr(arm.animation_data, "action_slot") and len(slots):
        arm.animation_data.action_slot = slots[0]
    a, b = (int(v) for v in act.frame_range)
    bpy.context.scene.frame_start, bpy.context.scene.frame_end = a, max(b, a + 1)
    bpy.context.scene.frame_set(a)


def _box(meshes):
    """The posed (deformed) box of the meshes at the current frame: (lo, hi)."""
    bpy.context.view_layer.update()
    dg = bpy.context.evaluated_depsgraph_get()
    lo = Vector((math.inf,) * 3)
    hi = Vector((-math.inf,) * 3)
    for o in meshes:
        ev = o.evaluated_get(dg)
        me = ev.to_mesh()
        mw = ev.matrix_world
        for v in me.vertices:
            p = mw @ v.co
            lo = Vector(map(min, lo, p))
            hi = Vector(map(max, hi, p))
        ev.to_mesh_clear()
    return lo, hi


def _facing(arm, meshes):
    """The direction (in the ground plane) from the middle of the body to the head, or None."""
    head = next((b for b in arm.data.bones if b.name.lower().startswith("head")), None)
    if head is None:
        return None
    lo, hi = _box(meshes)
    d = arm.matrix_world @ head.head_local - (lo + hi) / 2
    d.z = 0
    return d.normalized() if d.length > 1e-6 else None


def _turn_to_front(arm, meshes):
    """Turn the animal about Z so its head points to -Y (the front camera's side)."""
    d = _facing(arm, meshes)
    if d is None:
        return 0.0
    angle = math.atan2(d.x, -d.y)   # 0 when d is -Y
    if abs(angle) < math.radians(1):
        return 0.0
    arm.rotation_mode = "XYZ"
    arm.rotation_euler.z -= angle
    bpy.context.view_layer.update()
    return math.degrees(angle)


def _material_areas(meshes):
    areas = {}
    for o in meshes:
        for p in o.data.polygons:
            if p.material_index < len(o.material_slots):
                mat = o.material_slots[p.material_index].material
                if mat is not None:
                    areas[mat] = areas.get(mat, 0.0) + p.area
    return areas


def _bsdf(mat):
    if mat is None or not mat.use_nodes:
        return None
    return next((n for n in mat.node_tree.nodes if n.type == "BSDF_PRINCIPLED"), None)


def _lum(rgb):
    return 0.2126 * rgb[0] + 0.7152 * rgb[1] + 0.0722 * rgb[2]


def recolour(meshes, color):
    """Turn the coat to a picker (sRGB) colour: the material covering most of the body (not the
    eyes), and in the Ultimate pack its light and dark shades too, each kept as much lighter or
    darker as it was. Returns the names of the materials changed."""
    areas = {m: a for m, a in _material_areas(meshes).items()
             if not any(w in m.name.lower() for w in EYE_WORDS) and _bsdf(m) is not None}
    if not areas:
        return []
    main = max(areas, key=areas.get)
    group = [m for m in areas if m.name.lower() in SHADE_WORDS] if main.name.lower() in SHADE_WORDS else [main]
    base = tuple(_bsdf(main).inputs["Base Color"].default_value)[:3]
    target = _linear(color)
    changed = []
    for mat in group:
        sock = _bsdf(mat).inputs["Base Color"]
        if sock.is_linked:
            continue
        own = tuple(sock.default_value)[:3]
        k = (_lum(own) / _lum(base)) if _lum(base) > 1e-4 else 1.0
        sock.default_value = (*(min(1.0, c * k) for c in target), sock.default_value[3])
        changed.append(mat.name)
    return changed


def _weights(meshes, arm):
    """Vertices that follow no bone of the skeleton, per mesh, and the most bones on one vertex."""
    names = {b.name for b in arm.data.bones}
    loose, most = {}, 0
    for o in meshes:
        groups = {g.index: g.name for g in o.vertex_groups if g.name in names}
        n = 0
        for v in o.data.vertices:
            ws = [g for g in v.groups if g.group in groups and g.weight > 1e-4]
            most = max(most, len(ws))
            if not ws:
                n += 1
        loose[o.name] = n
    return loose, most


def _triangles(meshes):
    total = 0
    for o in meshes:
        o.data.calc_loop_triangles()
        total += len(o.data.loop_triangles)
    return total


def prepare(path, name, height=None, length=None, tint=None):
    """The pack animal in the scene, ready to export. height or length: its real size in metres
    (standing in its idle pose; length nose to tail). Returns what was made."""
    arm, meshes = _import(path)
    acts = _clips(arm)
    idle = next((acts[n] for n in IDLE_NAMES if n in acts), None) or next(iter(acts.values()), None)
    turned = _turn_to_front(arm, meshes)
    if idle is not None:
        _set_clip(arm, idle)
    lo, hi = _box(meshes)
    size = hi - lo
    scale = 1.0
    if height:
        scale = float(height) / max(size.z, 1e-6)
    elif length:
        scale = float(length) / max(size.y, size.x, 1e-6)
    arm.scale = arm.scale * scale
    bpy.context.view_layer.update()
    lo, hi = _box(meshes)
    centre = (lo + hi) / 2
    arm.location -= Vector((centre.x, centre.y, lo.z))
    bpy.context.view_layer.update()
    lo, hi = _box(meshes)
    arm.name = cb.RIG_NAME
    arm[cb.RIG_KEY] = 1
    arm.data.display_type = "STICK"
    arm.show_in_front = False
    for o in meshes:
        o[h.PART_KEY] = "body" if len(meshes) == 1 else o.name.lower()
        o[h.NO_BEVEL_KEY] = 1
        o["mg_animal"] = name
    if len(meshes) == 1:
        meshes[0].name = name.lower().replace(" ", "_")
    tinted = recolour(meshes, tint) if tint else []
    loose, most = _weights(meshes, arm)
    clips = [{"name": n, "frames": [int(v) for v in a.frame_range]} for n, a in sorted(acts.items())]
    return {"animal": name, "width": round(hi.x - lo.x, 4), "length": round(hi.y - lo.y, 4),
            "height": round(hi.z - lo.z, 4), "ground": round(lo.z, 5), "triangles": _triangles(meshes),
            "bones": len(arm.data.bones), "clips": clips, "first_clip": idle.name if idle else None,
            "unweighted": loose, "max_influences": most, "skinned": True, "turned_deg": round(turned, 1),
            "scale": round(scale, 5), "recoloured": tinted}


def build_animal(step):
    """The job step: {"file", "name", "height" or "length", "tint"}. Returns what was made."""
    return prepare(step["file"], step.get("name") or "animal", step.get("height"), step.get("length"),
                   step.get("tint"))


def scan(path):
    """What a pack file holds, for the catalogue: its clips, bones, triangles, materials and its
    own proportions (width, length, height in its idle pose, as a share of its height)."""
    h.reset_scene()
    made = prepare(path, "scan")
    out = {k: made[k] for k in ("triangles", "bones")}
    out["clips"] = [c["name"] for c in made["clips"]]
    out["proportions"] = {k: round(made[k] / max(made["height"], 1e-6), 3) for k in ("width", "length", "height")}
    return out
