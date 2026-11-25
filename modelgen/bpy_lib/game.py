"""The game-ready export of a finished model. Runs inside Blender only, on an opened model.blend
that is never saved again: everything here changes the scene only for the files it writes.

    <name>_game.glb        the asset: within the triangle limit, pivot at the centre of its base,
                           real-world scale (metres), parts named after the plan, motion included;
                           copies of a part share one mesh, which counts once toward the limit
    <name>_LOD1.glb, ...   lower-detail versions (half and a fifth of the triangles by default)
    <name>_collision.glb   one box the size of the model, for a simple collider
    <name>_collision_parts.glb   one box per large part (UCX_<name>_NN), when two or more are large

The other exports (GLB, FBX, OBJ, STL) stay as the agents built the model, at full detail.
"""

import os

import bmesh
import bpy
from mathutils import Vector

from . import helpers, motion, rig

KEEP_BELOW = 120  # an object with fewer triangles than this is never reduced: it has none to spare


def _triangles(obj):
    me = obj.data
    me.calc_loop_triangles()
    return len(me.loop_triangles)


def _by_mesh(objs):
    """The objects grouped by the mesh they use, in their own order: copies of a part (a scene's
    trees, a bus's wheels) share one mesh, which a game engine also loads once."""
    groups = {}
    for obj in objs:
        groups.setdefault(obj.data.name_full, []).append(obj)
    return list(groups.values())


def _total(objs):
    """The triangles of the model's meshes, a mesh shared by copies counted once."""
    return sum(_triangles(users[0]) for users in _by_mesh(objs))


def _weld(obj, distance=1e-5):
    """Join the vertices that sit on top of each other. An imported model's triangles are often all
    separate (split along texture seams), and edges can only be collapsed where triangles share
    them; the texture coordinates stay, they belong to the faces' corners."""
    bm = bmesh.new()
    bm.from_mesh(obj.data)
    bmesh.ops.remove_doubles(bm, verts=bm.verts[:], dist=distance)
    bm.to_mesh(obj.data)
    bm.free()
    obj.data.update()


def _save_keys(objs):
    """The shape keys (a character's face: blink, smile, mouth shapes) of every object that has
    them, as they are at full detail: {object: (rest positions, triangles, {key: offsets})}.
    Reducing a mesh drops its shape keys; _restore_keys puts them back from this."""
    saved = {}
    for obj in objs:
        keys = obj.data.shape_keys if obj.type == "MESH" else None
        if keys is None or len(keys.key_blocks) < 2:
            continue
        basis = [v.co.copy() for v in keys.key_blocks[0].data]
        obj.data.calc_loop_triangles()
        tris = [tuple(t.vertices) for t in obj.data.loop_triangles]
        offsets = {kb.name: [kb.data[i].co - basis[i] for i in range(len(basis))] for kb in keys.key_blocks[1:]}
        saved[obj] = (basis, tris, offsets)
    return saved


def _restore_keys(obj, saved):
    """Shape keys on a reduced object again: each vertex takes the offsets of the point of the full
    mesh nearest to it (interpolated across that triangle). Collapsing edges keeps vertices on the
    surface, so a lid's vertex still finds the lid."""
    from mathutils.bvhtree import BVHTree
    from mathutils.geometry import barycentric_transform
    if obj not in saved or obj.data.shape_keys is not None:
        return
    basis, tris, offsets = saved[obj]
    tree = BVHTree.FromPolygons(basis, tris)
    corners = []
    for v in obj.data.vertices:
        hit, _, i, _ = tree.find_nearest(v.co)
        if hit is None:
            corners.append(None)
            continue
        a, b, c = tris[i]
        # weights of the triangle's corners at the hit point (a point's position in the triangle)
        w = barycentric_transform(hit, basis[a], basis[b], basis[c], Vector((1, 0, 0)), Vector((0, 1, 0)),
                                  Vector((0, 0, 1)))
        corners.append(((a, b, c), w))
    obj.shape_key_add(name="Basis", from_mix=False)
    for name, offs in offsets.items():
        kb = obj.shape_key_add(name=name, from_mix=False)
        for v, cw in zip(kb.data, corners):
            if cw is not None:
                (a, b, c), w = cw
                v.co = v.co + offs[a] * w.x + offs[b] * w.y + offs[c] * w.z
        kb.value = 0.0


def _reduce(objs, target, keys=None):
    """Collapse edges until the model's meshes together have about `target` triangles. Small meshes
    are left alone and the rest share the cut evenly, so a button keeps its shape while a dense body
    gives up the most. A mesh shared by copies is counted once, reduced once, and stays shared.
    Shape keys saved in `keys` (_save_keys) are put back. Returns the triangle count reached."""
    keys = keys or {}
    total = _total(objs)
    if total <= target:
        return total
    groups = []
    for users in _by_mesh(objs):
        if len(users) > 1 and any(o in keys for o in users):  # shape keys are an object's own: no sharing
            for o in users[1:]:
                o.data = o.data.copy()
            groups += [[o] for o in users]
        else:
            groups.append(users)
    small = [g for g in groups if _triangles(g[0]) < KEEP_BELOW or any(o.get("mg_keep_detail") for o in g)]  # eyes, lashes: never thinned
    kept = sum(_triangles(g[0]) for g in small)
    big = [g for g in groups if g not in small]
    spare = max(1, sum(_triangles(g[0]) for g in big))
    ratio = max(0.02, min(1.0, (target - kept) / spare))
    for users in big:
        obj = users[0]
        old = obj.data
        _weld(obj)
        mod = obj.modifiers.new("mg_lod", "DECIMATE")
        mod.decimate_type = "COLLAPSE"
        mod.ratio = ratio
        mod.use_collapse_triangulate = True
        if obj.data.shape_keys is not None:  # the reduced mesh is the rest shape, keys put back below
            obj.shape_key_clear()
        helpers.apply_modifiers(obj)  # obj has a new mesh now; its copies take it too
        _restore_keys(obj, keys)
        for other in users[1:]:
            other.data = obj.data
        if len(users) > 1 and old.users == 0:
            bpy.data.meshes.remove(old)
    return _total(objs)


def _animated():
    return bool(motion.motion_objects()) or any(o.animation_data and o.animation_data.action
                                                for o in bpy.context.scene.objects)


def _centre_pivot(objs):
    """Move the model so the centre of its base is the origin. Skipped when the model moves: its
    keyframes hold positions, and it was built about its own centre line anyway."""
    lo, hi = helpers.bounds(objs)
    shift = Vector((-(lo.x + hi.x) / 2, -(lo.y + hi.y) / 2, -lo.z))
    if shift.length < 1e-6 or _animated() or rig._skeletons(objs):
        return [0.0, 0.0, 0.0]  # a character is built standing at the origin; moving its skin off its skeleton would tear it
    roots = [o for o in objs if o.parent is None or o.parent not in objs]
    for obj in roots:
        obj.matrix_world.translation = obj.matrix_world.translation + shift
    bpy.context.view_layer.update()
    return [round(v, 5) for v in shift]


def _clean_names(objs):
    """Each object and its mesh named after its part: wheel, wheel_2, wheel_3..."""
    count = {}
    for obj in sorted(objs, key=lambda o: o.name):
        part = str(obj.get(helpers.PART_KEY) or obj.name).split(".")[0]
        count[part] = count.get(part, 0) + 1
        name = part if count[part] == 1 else f"{part}_{count[part]}"
        obj.name = name
        if obj.data.users == 1:
            obj.data.name = name


def _export(path, objs):
    rig._select(objs)
    rig._export_gltf(path)
    if not os.path.isfile(path):
        raise RuntimeError(f"the exporter wrote no file for {os.path.basename(path)}")
    return path


def _collision_box(name, lo, hi):
    size = hi - lo
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    bmesh.ops.scale(bm, vec=Vector((max(size.x, 1e-4), max(size.y, 1e-4), max(size.z, 1e-4))), verts=bm.verts[:])
    bmesh.ops.translate(bm, vec=(lo + hi) / 2, verts=bm.verts[:])
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    obj = bpy.data.objects.new(name, me)
    bpy.context.scene.collection.objects.link(obj)
    return obj


PART_BOX_SHARE = 0.1  # a part gets its own collision box when its longest side is this share of the model's


def _part_boxes(objs, basename, lo, hi):
    """One box per large part, for a collider that follows the model's shape (a house's wings, a
    truck's cab and box): [(name, low corner, high corner)], named UCX_<basename>_NN so Unreal takes
    them as convex colliders. Small parts are left out; [] when fewer than two parts are large."""
    longest = max(hi - lo)
    by_part = {}
    for obj in objs:
        by_part.setdefault(str(obj.get(helpers.PART_KEY) or obj.name).split(".")[0], []).append(obj)
    out = []
    for part in sorted(by_part):
        a, b = helpers.bounds(by_part[part])
        if max(b - a) >= PART_BOX_SHARE * longest:
            out.append((a, b))
    if len(out) < 2:
        return []
    return [(f"UCX_{basename}_{i:02d}", a, b) for i, (a, b) in enumerate(out, 1)]


def _export_boxes(boxes, path):
    for o in bpy.context.scene.objects:
        o.select_set(o in boxes)
    bpy.context.view_layer.objects.active = boxes[0]
    bpy.ops.export_scene.gltf(filepath=path, export_format="GLB", use_selection=True, export_animations=False)
    return path


def export_game(out_dir, basename="model", budget=12000, lods=(0.5, 0.2)):
    """Write the game files of the model in the scene into out_dir and return what was made:
    {"files": {...}, "triangles": {"built", "game", "LOD1", ...}, "budget", "reduced", "size",
    "pivot_shift"}. budget is the triangle limit of the asset; lods are the lower-detail versions
    as shares of the asset's triangles."""
    os.makedirs(out_dir, exist_ok=True)
    objs = rig.model_objects()
    if not objs:
        raise RuntimeError("there is no model in the scene to export")
    keys = _save_keys(objs)
    for obj in objs:
        if obj in keys and any(m.type != "ARMATURE" for m in obj.modifiers):
            obj.shape_key_clear()  # applying a modifier drops the keys anyway; they are put back after
        helpers.apply_modifiers(obj)
        _restore_keys(obj, keys)
    rig._plain_materials()
    built = _total(objs)
    shift = _centre_pivot(objs)
    _clean_names(objs)
    lo, hi = helpers.bounds(objs)
    files, triangles = {}, {"built": built}
    triangles["game"] = _reduce(objs, int(budget), keys)
    files["game"] = _export(os.path.join(out_dir, f"{basename}_game.glb"), objs)
    for i, share in enumerate(lods, 1):
        triangles[f"LOD{i}"] = _reduce(objs, max(12, int(triangles["game"] * float(share))), keys)
        files[f"LOD{i}"] = _export(os.path.join(out_dir, f"{basename}_LOD{i}.glb"), objs)
    boxes = _part_boxes(objs, basename, lo, hi)  # measured before the box below joins the scene
    box = _collision_box(f"{basename}_collision", lo, hi)
    files["collision"] = _export_boxes([box], os.path.join(out_dir, f"{basename}_collision.glb"))
    if boxes:
        files["collision_parts"] = _export_boxes(
            [_collision_box(name, a, b) for name, a, b in boxes], os.path.join(out_dir, f"{basename}_collision_parts.glb"))
    return {"files": files, "triangles": triangles, "budget": int(budget), "reduced": triangles["game"] < built,
            "size": [round(v, 4) for v in (hi - lo)], "pivot_shift": shift}
