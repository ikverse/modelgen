"""Export a finished model with the person's options (modelgen.export_presets describes them).
Runs inside Blender only, on an opened model.blend that is never saved over: everything here
changes the scene only for the files it writes.

In order: the motion is dropped when not wanted, modifiers applied, the pivot moved, the collision
shapes measured on the parts at full detail, the parts joined when "one", the materials made
(plain colours, baked pictures, as built, or none), then each LOD is reduced in turn (game.py's
reduction) and written in every chosen format, scaled to the chosen unit with the chosen up axis.
STL and .blend are written for LOD0 only.
"""

import math
import os
from contextlib import contextmanager

import bmesh
import bpy
from mathutils import Matrix

from . import game, helpers, motion, rig

LOD_RATIOS = {0: 1.0, 1: 0.5, 2: 0.2, 3: 0.08}
UNIT_FACTOR = {"m": 1.0, "cm": 100.0, "mm": 1000.0}  # file units per metre
EXPORT_UV = "mg_export_uv"
MESH_FORMATS = ("glb", "fbx", "obj")  # the formats every LOD and the collision are written in


def export_with_options(out_dir, basename, options):
    """Write the model in the scene into out_dir as the options ask. Returns the files written."""
    os.makedirs(out_dir, exist_ok=True)
    opts = options
    objs = rig.model_objects()
    if not objs:
        raise RuntimeError("there is no model in the scene to export")
    scene = bpy.context.scene
    scene.frame_set(scene.frame_start)
    if not opts["motion"]:
        _strip_motion()
    keys = game._save_keys(objs)
    for obj in objs:
        if obj in keys and any(m.type != "ARMATURE" for m in obj.modifiers):
            obj.shape_key_clear()  # applying a modifier drops the keys anyway; they are put back after
        helpers.apply_modifiers(obj)
        game._restore_keys(obj, keys)
    _pivot(objs, opts["pivot"], opts["motion"])
    collision = _collision(objs, basename, opts["collision"])  # on the separate parts, at full detail
    if opts["parts"] == "one":
        objs = [_join(objs, basename)]
        keys = game._save_keys(objs)
    else:
        game._clean_names(objs)
    written = _materials(objs, opts["materials"], basename, opts["texture"], os.path.join(out_dir, "tex"))
    full = game._total(objs)
    for lod in opts["lods"]:
        if lod:
            game._reduce(objs, max(12, int(full * LOD_RATIOS[lod])), keys)
        stem = opts["name"].format(model=basename, lod=f"LOD{lod}")
        for fmt in opts["formats"]:
            if fmt in ("stl", "blend") and lod != 0:
                continue
            written.append(_export(fmt, os.path.join(out_dir, f"{stem}.{fmt}"), objs, opts))
    for fmt in opts["formats"]:
        if collision and fmt in MESH_FORMATS:
            written.append(_export(fmt, os.path.join(out_dir, f"{basename}_collision.{fmt}"), collision, opts,
                                   collision=True))
    return written


# --- preparing the model ---------------------------------------------------------------

def _strip_motion():
    """The model as it stands on the first frame, with no keyframes left."""
    for ob in bpy.context.scene.objects:
        ob.animation_data_clear()
        keys = ob.data.shape_keys if ob.type == "MESH" else None
        if keys is not None:
            keys.animation_data_clear()
    bpy.context.view_layer.update()


def _top_level():
    return [ob for ob in bpy.context.scene.objects if ob.parent is None]


def _pivot(objs, how, moving):
    """Move everything so the model's base centre ("base") or box centre ("centre") is the origin.
    Skipped while the model keeps its motion and has keyframes: they hold its positions."""
    if how == "origin":
        return
    lo, hi = helpers.bounds(objs)
    shift = -(lo + hi) / 2
    if how == "base":
        shift.z = -lo.z
    if shift.length < 1e-6 or (moving and game._animated()):
        return
    for ob in _top_level():
        ob.matrix_world.translation = ob.matrix_world.translation + shift
    bpy.context.view_layer.update()


def _select(objs, active=None):
    for ob in bpy.context.scene.objects:
        ob.select_set(ob in objs)
    bpy.context.view_layer.objects.active = active or objs[0]


def _join(objs, name):
    """All parts as one mesh object, named after the model."""
    if len(objs) > 1:
        for ob in objs:
            if ob.data.users > 1:  # a copy of a part: joining needs its own mesh
                ob.data = ob.data.copy()
        _select(objs)
        bpy.ops.object.join()
        obj = bpy.context.view_layer.objects.active
    else:
        obj = objs[0]
    obj.name = name
    obj.data.name = name
    return obj


# --- collision -------------------------------------------------------------------------

def _parts(objs):
    by_part = {}
    for ob in objs:
        by_part.setdefault(str(ob.get(helpers.PART_KEY) or ob.name).split(".")[0], []).append(ob)
    return [by_part[k] for k in sorted(by_part)]


def _collision(objs, basename, how):
    """The collision objects (not yet written): one box the size of the model (game.py's), or one
    convex hull per large part named UCX_<basename>_NN (the whole model's hull when fewer than two
    parts are large). [] for none."""
    if how == "none":
        return []
    lo, hi = helpers.bounds(objs)
    if how == "box":
        return [game._collision_box(f"{basename}_collision", lo, hi)]
    longest = max(hi - lo)
    groups = []
    for part in _parts(objs):
        a, b = helpers.bounds(part)
        if max(b - a) >= game.PART_BOX_SHARE * longest:
            groups.append(part)
    if len(groups) < 2:
        groups = [objs]
    return [_hull(f"UCX_{basename}_{i:02d}", group) for i, group in enumerate(groups, 1)]


def _hull(name, objs):
    """One convex hull around the objects' vertices (world space); their box when no hull forms."""
    bm = bmesh.new()
    for ob in objs:
        mw = ob.matrix_world
        for v in ob.data.vertices:
            bm.verts.new(mw @ v.co)
    made = None
    if len(bm.verts) >= 4:
        try:
            res = bmesh.ops.convex_hull(bm, input=bm.verts[:])
            drop = {g for g in list(res["geom_interior"]) + list(res["geom_unused"]) if isinstance(g, bmesh.types.BMVert)}
            if drop:
                bmesh.ops.delete(bm, geom=list(drop), context="VERTS")
            if len(bm.faces) >= 4:
                me = bpy.data.meshes.new(name)
                bm.to_mesh(me)
                made = bpy.data.objects.new(name, me)
                bpy.context.scene.collection.objects.link(made)
        except Exception:
            made = None
    bm.free()
    if made is None:  # flat or too few points: the box instead
        lo, hi = helpers.bounds(objs)
        made = game._collision_box(name, lo, hi)
    return made


# --- materials -------------------------------------------------------------------------

def _used_materials(objs):
    out = []
    for ob in objs:
        for slot in ob.material_slots:
            if slot.material is not None and slot.material not in out:
                out.append(slot.material)
    return out


def _materials(objs, how, basename, size, tex_dir):
    """Make the materials the options ask for. Returns the picture files written (baked only)."""
    if how == "procedural":
        return []
    if how == "none":
        for ob in objs:
            ob.data.materials.clear()
        return []
    if how == "plain":
        for mat in _used_materials(objs):
            _plain(mat)
        return []
    return _bake(objs, basename, size, tex_dir)


def _colour_of(mat):
    """A material's base colour as one RGBA value."""
    colour = mat.get("mg_base_color")
    bsdf = rig._principled(mat)
    if colour is None and bsdf is not None:
        sock = bsdf.inputs["Base Color"]
        colour = rig._guess_colour(sock) if sock.links else tuple(sock.default_value)
    if colour is None:
        colour = tuple(mat.diffuse_color)
    c = list(colour)[:3]
    return (float(c[0]), float(c[1]), float(c[2]), 1.0)


def _fresh_tree(mat):
    """The material's nodes emptied but for an output and a Principled BSDF: (tree, bsdf)."""
    try:
        mat.use_nodes = True
    except (AttributeError, TypeError):
        pass  # a Blender where every material has nodes
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    return nt, bsdf


def _plain(mat):
    """The material's base colour only."""
    colour = _colour_of(mat)
    _, bsdf = _fresh_tree(mat)
    bsdf.inputs["Base Color"].default_value = colour
    mat.diffuse_color = colour


def _feed_base(mat, nt, extra):
    bsdf = rig._principled(mat)
    if bsdf is None:
        return tuple(mat.diffuse_color)
    sock = bsdf.inputs["Base Color"]
    return sock.links[0].from_socket if sock.links else tuple(sock.default_value)


def _feed_rough(mat, nt, extra):
    bsdf = rig._principled(mat)
    if bsdf is None:
        return (0.5, 0.5, 0.5, 1.0)
    sock = bsdf.inputs["Roughness"]
    if sock.links:
        return sock.links[0].from_socket
    v = float(sock.default_value)
    return (v, v, v, 1.0)


def _save_png(img, path):
    img.filepath_raw = path
    img.file_format = "PNG"
    img.save(filepath=path)
    img.filepath = path
    img.source = "FILE"
    return path


def _bake(objs, basename, size, tex_dir):
    """One picture set for the whole model: a fresh Smart UV layout over every part, base colour,
    roughness and normal baked with Cycles into tex\\<basename>_<channel>_<size>.png, and every part
    given one material that reads them. The model's other UV maps are removed."""
    os.makedirs(tex_dir, exist_ok=True)
    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    blank = None
    for ob in objs:
        if ob.data.users > 1:  # copies of a part share a layout: each needs its own space in the picture
            ob.data = ob.data.copy()
        if not ob.material_slots:
            blank = blank or bpy.data.materials.new(f"{basename}_blank")
            ob.data.materials.append(blank)
        for slot in ob.material_slots:
            if slot.material is None:
                blank = blank or bpy.data.materials.new(f"{basename}_blank")
                slot.material = blank
    mats = _used_materials(objs)
    for mat in mats:
        try:
            mat.use_nodes = True
        except (AttributeError, TypeError):
            pass
    for ob in objs:
        layer = ob.data.uv_layers.get(EXPORT_UV) or ob.data.uv_layers.new(name=EXPORT_UV)
        if layer is None:
            raise RuntimeError(f"part {ob.name} has too many UV maps to add the bake layout")
        ob.data.uv_layers.active = ob.data.uv_layers[EXPORT_UV]
    _select(objs)
    bpy.ops.object.mode_set(mode="EDIT")  # every selected part, edited together: one layout
    bpy.ops.mesh.select_all(action="SELECT")
    bpy.ops.uv.smart_project(angle_limit=math.radians(66), island_margin=0.003)
    bpy.ops.object.mode_set(mode="OBJECT")
    for ob in objs:
        ob.data.uv_layers.active = ob.data.uv_layers[EXPORT_UV]

    files, pictures = [], {}
    samples = scene.cycles.samples
    try:
        scene.cycles.samples = 4
        for channel, feed, data, fill in (("basecolor", _feed_base, False, (0.8, 0.8, 0.8, 1.0)),
                                          ("roughness", _feed_rough, True, (0.5, 0.5, 0.5, 1.0))):
            img = rig._new_picture(f"{basename}_{channel}_{size}", size, data, fill=fill)
            with rig._glowing(mats, feed), rig._bake_target(mats, img):
                bpy.ops.object.bake(type="EMIT", target="IMAGE_TEXTURES", margin=16)
            pictures[channel] = img
        scene.cycles.samples = 16
        img = rig._new_picture(f"{basename}_normal_{size}", size, True, fill=(0.5, 0.5, 1.0, 1.0))
        with rig._bake_target(mats, img):
            bpy.ops.object.bake(type="NORMAL", normal_space="TANGENT", target="IMAGE_TEXTURES", margin=16)
        pictures["normal"] = img
    finally:
        scene.cycles.samples = samples
    for channel, img in pictures.items():
        files.append(_save_png(img, os.path.join(tex_dir, f"{basename}_{channel}_{size}.png")))
        if channel != "basecolor":
            img.colorspace_settings.name = "Non-Color"

    mat = bpy.data.materials.new(f"{basename}_baked")
    nt, bsdf = _fresh_tree(mat)
    uv = nt.nodes.new("ShaderNodeUVMap")
    uv.uv_map = EXPORT_UV

    def tex(img):
        node = nt.nodes.new("ShaderNodeTexImage")
        node.image = img
        nt.links.new(uv.outputs["UV"], node.inputs["Vector"])
        return node

    nt.links.new(tex(pictures["basecolor"]).outputs["Color"], bsdf.inputs["Base Color"])
    sep = nt.nodes.new("ShaderNodeSeparateColor")
    nt.links.new(tex(pictures["roughness"]).outputs["Color"], sep.inputs[0])
    nt.links.new(sep.outputs[1], bsdf.inputs["Roughness"])  # green: where glTF reads roughness
    nm = nt.nodes.new("ShaderNodeNormalMap")
    nm.space = "TANGENT"
    nm.uv_map = EXPORT_UV
    nt.links.new(tex(pictures["normal"]).outputs["Color"], nm.inputs["Color"])
    nt.links.new(nm.outputs["Normal"], bsdf.inputs["Normal"])
    bsdf.inputs["Metallic"].default_value = 0.0
    for ob in objs:
        ob.data.materials.clear()
        ob.data.materials.append(mat)
        for layer in [l.name for l in ob.data.uv_layers if l.name != EXPORT_UV]:
            ob.data.uv_layers.remove(ob.data.uv_layers[layer])
        ob.data.uv_layers.active = ob.data.uv_layers[EXPORT_UV]
        ob.data.uv_layers[EXPORT_UV].active_render = True
    return files


# --- writing ---------------------------------------------------------------------------

@contextmanager
def _scaled(factor):
    """While inside, everything is `factor` times larger about the origin (for the formats with no
    scale option of their own)."""
    if abs(factor - 1.0) < 1e-9:
        yield
        return
    tops = _top_level()
    saved = [ob.matrix_world.copy() for ob in tops]
    grow = Matrix.Scale(factor, 4)
    try:
        for ob in tops:
            ob.matrix_world = grow @ ob.matrix_world
        bpy.context.view_layer.update()
        yield
    finally:
        for ob, mw in zip(tops, saved):
            ob.matrix_world = mw
        bpy.context.view_layer.update()


def _axes(up):
    """(forward, up) for the exporters that take axis names."""
    return ("NEGATIVE_Z", "Y") if up == "Y" else ("Y", "Z")


def _export(fmt, path, objs, opts, collision=False):
    scene = bpy.context.scene
    factor = UNIT_FACTOR[opts["unit"]]
    up = opts["up"]
    moving = bool(opts["motion"]) and not collision
    sel = list(objs) if collision else list(objs) + rig._skeletons(objs) + (motion.motion_objects() if moving else [])
    _select(sel, objs[0])
    no_materials = collision or opts["materials"] == "none"
    forward, upward = _axes(up)
    if fmt == "glb":
        if not no_materials:
            for mat in _used_materials(objs):
                rig._true_sheen(mat)  # the exporter drops the sheen strength: carry it in the colour
        with _scaled(factor):
            bpy.ops.export_scene.gltf(filepath=path, export_format="GLB", use_selection=True, export_apply=True,
                                      export_animations=moving, export_extras=True, export_yup=(up == "Y"),
                                      export_materials="NONE" if no_materials else "EXPORT",
                                      export_tangents=opts["materials"] == "baked" and not collision)
    elif fmt == "fbx":
        units = scene.unit_settings
        old = (units.system, units.scale_length)
        try:
            # FBX keeps its unit in the file: geometry `factor` times larger, the file's unit the chosen one
            units.system = "METRIC"
            units.scale_length = 1.0 / factor
            bpy.ops.export_scene.fbx(filepath=path, use_selection=True, global_scale=factor, apply_unit_scale=True,
                                     apply_scale_options="FBX_SCALE_UNITS", axis_up=up,
                                     axis_forward="-Z" if up == "Y" else "Y", bake_anim=moving,
                                     use_custom_props=True, add_leaf_bones=False, path_mode="RELATIVE")
        finally:
            units.system, units.scale_length = old
    elif fmt == "obj":
        bpy.ops.wm.obj_export(filepath=path, export_selected_objects=True, global_scale=factor,
                              forward_axis=forward, up_axis=upward, export_materials=not no_materials,
                              path_mode="RELATIVE")
    elif fmt == "stl":
        bpy.ops.wm.stl_export(filepath=path, export_selected_objects=True, global_scale=factor,
                              forward_axis=forward, up_axis=upward, apply_modifiers=True)
    elif fmt == "blend":
        # Blender is Z-up whatever the options say; the unit is kept by the scene's unit scale
        units = scene.unit_settings
        old = units.scale_length
        try:
            units.scale_length = 1.0 / factor
            with _scaled(factor):
                bpy.ops.file.pack_all()
                bpy.ops.wm.save_as_mainfile(filepath=path, copy=True)
        finally:
            units.scale_length = old
    else:
        raise ValueError(f"unknown format {fmt}")
    if not os.path.isfile(path):
        raise RuntimeError(f"the exporter wrote no file for {os.path.basename(path)}")
    return path
