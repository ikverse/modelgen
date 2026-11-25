"""The creature path's Blender side (OBJECTS_PLAN.md, Stage 4). Runs inside Blender only.

The layout (tools/creature.py) is a bone graph with a thickness at every joint, and shapes made
round it: tubes, spheres, cones (horns, claws, teeth, spines), wing membranes, hard plates, a
plinth. Here:
- build_part makes one part's mesh: a smooth body is its tubes merged into one skin by a voxel
  remesh, smoothed and thinned to the budget (a mummy's bandages pressed in as bands); a hard or
  bone body is one piece per bone, each in its bone's vertex group; eyes, horns, teeth and wings
  carry their bones' groups from the start (a membrane blends the two fingers it hangs between);
- assemble puts the creature on the floor, makes the skeleton from the same graph, weights a smooth
  skin to it (Blender's bone heat, any vertex it misses taken from the nearest bones), makes the
  clips (Idle, Walk, Fly for wings) from the bones' roles, tests every limb bent 45 degrees and
  writes path_report.json for the path's checks; a statue gets no skeleton;
- paint gives each part its material.
"""

import json
import math
import random

import bmesh
import bpy
from mathutils import Matrix, Quaternion, Vector
from mathutils.kdtree import KDTree

from . import character_body as cb
from . import helpers as h
from . import materials as m

STATUE = ("stone", "bronze")
RIGID = ("hard", "bone", "rock")
PIECES = ("hard", "rock")      # designed pieces, one bone each (tools/creature_hard.py)
IDLE_FRAMES = 72
WALK_FRAMES = 32
FLY_FRAMES = 24


# --- shapes -------------------------------------------------------------------------------------

def _V(p):
    return Vector((float(p[0]), float(p[1]), float(p[2])))


def _frame(t, up=None):
    """Two directions across a tube at tangent t: `side` (the ellipse's r) and `other` (r * flat)."""
    t = t.normalized()
    if up is not None:
        u = _V(up)
        other = u - t * u.dot(t)
        if other.length > 1e-4:
            other.normalize()
            return t.cross(other).normalized(), other
    x = Vector((1, 0, 0))
    side = x - t * x.dot(t)
    if side.length < 0.35:
        z = Vector((0, 0, 1))
        side = z - t * z.dot(t)
    side.normalize()
    return side, t.cross(side).normalized()


def _spline(keys, n):
    """Catmull-Rom points through keys [(Vector, r, flat)], n per span: a smooth tube with no kink."""
    if len(keys) < 3 or n <= 1:
        return keys
    out = []

    def at(i):
        return keys[max(0, min(len(keys) - 1, i))]
    for i in range(len(keys) - 1):
        k0, k1, k2, k3 = at(i - 1), at(i), at(i + 1), at(i + 2)
        for j in range(n):
            s = j / n
            p = 0.5 * ((2 * k1[0]) + (k2[0] - k0[0]) * s + (2 * k0[0] - 5 * k1[0] + 4 * k2[0] - k3[0]) * s * s
                       + (3 * k1[0] - k0[0] - 3 * k2[0] + k3[0]) * s ** 3)
            out.append((p, k1[1] + (k2[1] - k1[1]) * s, k1[2] + (k2[2] - k1[2]) * s))
    out.append(keys[-1])
    return out


def tube(bm, pts, radii, flats, ring=20, round_ends=(True, True), up=None, dense=4, group=None, deform=None):
    """A closed tube through pts, an ellipse r by r*flat at each point, its ends domed (or flat)."""
    keys = [(_V(p), float(r), float(f)) for p, r, f in zip(pts, radii, flats)]
    keys = [k for i, k in enumerate(keys) if i == 0 or (k[0] - keys[i - 1][0]).length > 1e-6]
    if len(keys) < 2:
        return []
    keys = _spline(keys, dense if len(keys) >= 3 else 1)
    rows = list(keys)
    for end, (i, j) in zip(round_ends, ((0, 1), (-1, -2))):
        if not end:
            continue
        out = (keys[i][0] - keys[j][0]).normalized()
        r, f = keys[i][1], keys[i][2]
        dome = [(keys[i][0] + out * r * max(f, 1) * k, r * s, f) for k, s in ((0.45, 0.86), (0.78, 0.5), (0.95, 0.18))]
        rows = (list(reversed(dome)) + rows) if i == 0 else (rows + dome)
    rings = []
    for i, (p, r, f) in enumerate(rows):
        a = rows[max(0, i - 1)][0]
        b = rows[min(len(rows) - 1, i + 1)][0]
        side, other = _frame(b - a, up)
        ring_v = [bm.verts.new(p + side * (r * math.cos(2 * math.pi * k / ring)) + other * (r * f * math.sin(2 * math.pi * k / ring)))
                  for k in range(ring)]
        rings.append(ring_v)
    faces = []
    for a, b in zip(rings, rings[1:]):
        for k in range(ring):
            faces.append(bm.faces.new((a[k], a[(k + 1) % ring], b[(k + 1) % ring], b[k])))
    for ring_v, flip in ((rings[0], True), (rings[-1], False)):
        c = bm.verts.new(sum((v.co for v in ring_v), Vector()) / ring)
        for k in range(ring):
            tri = (c, ring_v[k], ring_v[(k + 1) % ring])
            faces.append(bm.faces.new(tri[::-1] if flip else tri))
    verts = [v for r_ in rings for v in r_]
    if group is not None and deform is not None:
        for v in set(v for f_ in faces for v in f_.verts):
            v[deform][group] = 1.0
    return faces


def loft(bm, rings, group=None, deform=None):
    """A closed surface through rings of points (a designed form: a skull, a trunk), its ends capped."""
    loops = [[bm.verts.new(_V(p)) for p in ring] for ring in rings]
    n = len(loops[0])
    for a, b in zip(loops, loops[1:]):
        for k in range(n):
            bm.faces.new((a[k], a[(k + 1) % n], b[(k + 1) % n], b[k]))
    for ring_v, flip in ((loops[0], True), (loops[-1], False)):
        c = bm.verts.new(sum((v.co for v in ring_v), Vector()) / n)
        for k in range(n):
            tri = (c, ring_v[k], ring_v[(k + 1) % n])
            bm.faces.new(tri[::-1] if flip else tri)
        if group is not None and deform is not None:
            c[deform][group] = 1.0
    if group is not None and deform is not None:
        for ring_v in loops:
            for v in ring_v:
                v[deform][group] = 1.0


def carve(obj, cuts):
    """Hollows cut out of the fused skin: eye sockets, nostrils."""
    for c in cuts:
        bm = bmesh.new()
        bmesh.ops.create_icosphere(bm, subdivisions=2, radius=c["r"], matrix=Matrix.Translation(_V(c["at"])))
        cutter = _new_obj("cutter", bm)
        mod = obj.modifiers.new("cut", "BOOLEAN")
        mod.operation, mod.object, mod.solver = "DIFFERENCE", cutter, "EXACT"
        h.apply_modifiers(obj)
        bpy.data.objects.remove(cutter, do_unlink=True)


def keep_skin(obj):
    """Only the one outer skin is kept: fusing forms leaves sealed pockets inside (between a tail's
    root and the hips) and can clip a thin tip off as a crumb; each is its own small shell."""
    bm = bmesh.new()
    bm.from_mesh(obj.data)
    bm.verts.ensure_lookup_table()
    seen, shells = set(), []
    for v in bm.verts:
        if v.index in seen:
            continue
        stack, shell = [v], []
        seen.add(v.index)
        while stack:
            x = stack.pop()
            shell.append(x)
            for e in x.link_edges:
                o = e.other_vert(x)
                if o.index not in seen:
                    seen.add(o.index)
                    stack.append(o)
        shells.append(shell)
    changed = len(shells) > 1
    if changed:
        shells.sort(key=len, reverse=True)
        bmesh.ops.delete(bm, geom=[v for sh in shells[1:] for v in sh], context="VERTS")
    # an edge three faces share, or one face alone has (a pinch left by a cut or by thinning): the faces
    # round it are taken out and the hole closed, so the skin is one closed solid
    for _ in range(3):
        bad = [e for e in bm.edges if not e.is_manifold]
        if not bad:
            break
        faces = {f_ for e in bad for v in e.verts for f_ in v.link_faces}
        bmesh.ops.delete(bm, geom=list(faces), context="FACES")
        rim = [e for e in bm.edges if e.is_boundary]
        if rim:
            bmesh.ops.holes_fill(bm, edges=rim, sides=64)
        bmesh.ops.triangulate(bm, faces=[f_ for f_ in bm.faces if len(f_.verts) > 4])
        changed = True
    if changed:
        loose = [v for v in bm.verts if not v.link_faces]
        if loose:
            bmesh.ops.delete(bm, geom=loose, context="VERTS")
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
        bm.to_mesh(obj.data)
        obj.data.update()
    bm.free()


def sphere(bm, at, r, segs=16, group=None, deform=None):
    made = bmesh.ops.create_uvsphere(bm, u_segments=segs, v_segments=max(6, segs // 2), radius=r,
                                     matrix=Matrix.Translation(_V(at)))
    if group is not None and deform is not None:
        for v in made["verts"]:
            v[deform][group] = 1.0
    return made["verts"]


_ICO_MIRROR = {}


def _ico_mirror(fine):
    """Which of an icosphere's own axes it is the same across (0 or 1), found once."""
    if fine not in _ICO_MIRROR:
        tmp = bmesh.new()
        bmesh.ops.create_icosphere(tmp, subdivisions=fine, radius=1.0)
        have = {tuple(round(c, 3) for c in v.co) for v in tmp.verts}
        _ICO_MIRROR[fine] = 0 if all((-x, y, z) in have for x, y, z in have) else 1
        tmp.free()
    return _ICO_MIRROR[fine]


def rock(bm, p, group, deform):
    """A boulder: a ball cut by flat faces at random (the same every time from its seed), then set to
    its half-sizes. `sym`: alike on the left and the right; `cuts`: faces that must be there."""
    c = _V(p["pts"][0])
    axes = [_V(q) - c for q in p["pts"][1:4]]
    fine = 2 if int(p.get("fine", 2)) >= 2 else 1
    rnd = random.Random(int(p.get("seed", 1)))
    tmp = bmesh.new()
    bmesh.ops.create_icosphere(tmp, subdivisions=fine, radius=1.0)
    fixed = [(Vector(q[:3]).normalized(), float(q[3])) for q in p.get("cuts") or []]
    planes = list(fixed)
    mirror = _ico_mirror(fine)
    sym = bool(p.get("sym"))
    order = (0, 1, 2)
    if sym and mirror == 1:        # the ball mirrors across its own Y: the piece's left-to-right goes there
        order = (1, 0, 2)
        planes = [(Vector((n.y, n.x, n.z)), d) for n, d in planes]
        fixed = list(planes)
    want = (9 if fine >= 2 else 6) + len(fixed)
    for _ in range(80):
        if len(planes) >= want:
            break
        n = Vector((rnd.gauss(0, 1), rnd.gauss(0, 1), rnd.gauss(0, 1))).normalized()
        if any(n.dot(f_) > 0.7 for f_, _d in fixed):
            continue
        d = rnd.uniform(0.56, 0.86)
        planes.append((n, d))
        if sym:
            m_ = n.copy()
            m_[mirror] = -m_[mirror]
            planes.append((m_, d))
    for _ in range(2):
        for v in tmp.verts:
            for n, d in planes:
                over = v.co.dot(n) - d
                if over > 0:
                    v.co -= n * over
    made = {}
    for v in tmp.verts:
        u = (v.co[order.index(0)], v.co[order.index(1)], v.co[order.index(2)]) if order != (0, 1, 2) else tuple(v.co)
        nv = bm.verts.new(c + axes[0] * u[0] + axes[1] * u[1] + axes[2] * u[2])
        if group is not None and deform is not None:
            nv[deform][group] = 1.0
        made[v.index] = nv
    for f_ in tmp.faces:
        bm.faces.new([made[v.index] for v in f_.verts])
    tmp.free()


def membrane(bm, grid, thickness, bones, deform, groups, shift=0.0):
    """A wing's skin: the grid as one thin closed sheet, each point weighted between the bones
    it hangs from by how near it is to each."""
    rows = [[_V(q) for q in row] for row in grid]
    nr, nc = len(rows), len(rows[0])
    n_vec = Vector((0, 0, 0))
    for i in range(nr - 1):
        for j in range(nc - 1):
            n_vec += (rows[i + 1][j] - rows[i][j]).cross(rows[i][j + 1] - rows[i][j])
    n_vec = n_vec.normalized() if n_vec.length > 1e-9 else Vector((0, 0, 1))
    # panels that share an edge are set a little apart, so welding never joins three faces on an edge
    top = [[bm.verts.new(q + n_vec * (thickness / 2 + shift)) for q in row] for row in rows]
    bot = [[bm.verts.new(q - n_vec * (thickness / 2 - shift)) for q in row] for row in rows]
    for i in range(nr - 1):
        for j in range(nc - 1):
            bm.faces.new((top[i][j], top[i + 1][j], top[i + 1][j + 1], top[i][j + 1]))
            bm.faces.new((bot[i][j], bot[i][j + 1], bot[i + 1][j + 1], bot[i + 1][j]))
    edge = [top[0][j] for j in range(nc)] + [top[i][nc - 1] for i in range(1, nr)] + \
        [top[nr - 1][j] for j in range(nc - 2, -1, -1)] + [top[i][0] for i in range(nr - 2, 0, -1)]
    edge_b = [bot[0][j] for j in range(nc)] + [bot[i][nc - 1] for i in range(1, nr)] + \
        [bot[nr - 1][j] for j in range(nc - 2, -1, -1)] + [bot[i][0] for i in range(nr - 2, 0, -1)]
    for k in range(len(edge)):
        a, b = edge[k], edge[(k + 1) % len(edge)]
        c, d = edge_b[(k + 1) % len(edge)], edge_b[k]
        if a != b:
            try:
                bm.faces.new((a, d, c, b))
            except ValueError:
                pass
    segs = [(groups[n], _V(s[0]), _V(s[1])) for n, s in bones.items()]
    for layer in (top, bot):
        for row in layer:
            for v in row:
                _blend(v, segs, deform)


def _seg_dist(p, a, b):
    ab = b - a
    t = 0.0 if ab.length_squared < 1e-12 else max(0.0, min(1.0, (p - a).dot(ab) / ab.length_squared))
    return (p - (a + ab * t)).length


def _blend(v, segs, deform, k=2):
    near = sorted(((_seg_dist(v.co, a, b), gi) for gi, a, b in segs))[:k]
    ws = [1.0 / (d + 1e-4) ** 2 for d, _ in near]
    tot = sum(ws)
    for (d, gi), w in zip(near, ws):
        v[deform][gi] = w / tot


def plinth(bm, p):
    lo, hi = _V(p["lo"]), _V(p["hi"])
    made = bmesh.ops.create_cube(bm, size=1.0)
    for v in made["verts"]:
        v.co = Vector((lo.x + (v.co.x + 0.5) * (hi.x - lo.x), lo.y + (v.co.y + 0.5) * (hi.y - lo.y),
                       lo.z + (v.co.z + 0.5) * (hi.z - lo.z)))


def _area(prims):
    total = 0.0
    for p in prims:
        if p["kind"] == "tube":
            for a, b, ra, rb in zip(p["pts"], p["pts"][1:], p["r"], p["r"][1:]):
                total += math.pi * (ra + rb) * (_V(b) - _V(a)).length
        elif p["kind"] == "sphere":
            total += 4 * math.pi * p["r"] ** 2
    return total


def _new_obj(name, bm):
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    obj = bpy.data.objects.new(name, me)
    bpy.context.scene.collection.objects.link(obj)
    return obj


def _groups(obj, bones):
    for b in bones:
        if b["deform"] and b["name"] not in obj.vertex_groups:
            obj.vertex_groups.new(name=b["name"])
    return {g.name: g.index for g in obj.vertex_groups}


def _bands(obj, lay):
    """A mummy's wrappings: bands pressed into the skin round each limb and the body, slanted."""
    bones = [(b["name"], _V(b["head"]), _V(b["tail"])) for b in lay["bones"] if b["deform"]]
    width = lay["facts"]["ref"] * 0.022
    for v in obj.data.vertices:
        best, t_best, axis = 1e9, 0.0, None
        for _, a, b in bones:
            ab = b - a
            if ab.length_squared < 1e-12:
                continue
            t = max(0.0, min(1.0, (v.co - a).dot(ab) / ab.length_squared))
            d = (v.co - (a + ab * t)).length
            if d < best:
                best, t_best, axis = d, (v.co - a).dot(ab.normalized()), (a, b)
        if axis is None:
            continue
        ang = math.atan2(v.co.x, v.co.y + 1e-9)
        phase = (t_best + ang * width * 0.35) / width
        dent = 0.5 + 0.5 * math.cos(2 * math.pi * phase)
        v.co -= v.normal * (dent ** 6) * width * 0.18


def build_part(part, lay):
    """One part's mesh from its shapes (the layout given holds only this part's)."""
    prims = lay["prims"]
    ring = int(lay.get("ring", 20))
    finish = lay["finish"]
    bm = bmesh.new()
    deform = bm.verts.layers.deform.verify()
    names = [b["name"] for b in lay["bones"] if b["deform"]]
    gi = {n: i for i, n in enumerate(names)}
    segs_of = {b["name"]: (b["head"], b["tail"]) for b in lay["bones"]}
    smooth_body = part == "body" and finish not in RIGID
    panels = 0
    for p in prims:
        g = None if smooth_body else gi.get(p.get("bone"))
        k = p["kind"]
        if k == "tube":
            small = max(p["r"]) < 0.05 * lay["facts"]["ref"]
            tube(bm, p["pts"], p["r"], p["flat"], ring=p.get("ring") or (max(8, ring // 2) if small else ring),
                 round_ends=tuple(p.get("round_ends", (True, True))), up=p.get("up"),
                 dense=1 if (len(p["pts"]) > 5 or p.get("ring")) else 4, group=g, deform=deform)
        elif k == "sphere":
            sphere(bm, p["at"], p["r"], segs=p.get("ring") or (12 if p["r"] < 0.03 * lay["facts"]["ref"] else ring), group=g,
                   deform=deform)
        elif k == "loft":
            loft(bm, p["rings"], group=g, deform=deform)
        elif k == "rock":
            rock(bm, p, g, deform)
        elif k == "membrane":
            bones = {n: segs_of[n] for n in p["bones"] if n in segs_of}
            membrane(bm, p["grid"], p["thickness"], bones, deform, gi, shift=p["thickness"] * 0.3 * (panels % 3))
            panels += 1
        elif k == "plinth":
            plinth(bm, p)
    if finish in PIECES:      # every piece a closed solid of its own, its faces turned outwards
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    obj = _new_obj(part, bm)
    # name the deform layer's groups after the bones
    for n in names:
        obj.vertex_groups.new(name=n)
    if part == "plinth" or (finish in STATUE):
        for vg in list(obj.vertex_groups):
            obj.vertex_groups.remove(vg)
    if smooth_body:
        for vg in list(obj.vertex_groups):
            obj.vertex_groups.remove(vg)
        area = _area(prims)
        budget = int(lay.get("body_budget") or lay["budget"] * 0.9)
        radii = sorted(r for p in prims if p["kind"] == "tube" for r in p["r"])
        thin = radii[len(radii) // 5] if radii else 0.05
        lo, hi = h.bounds([obj])
        extent = max(hi - lo)
        rc = float(lay["facts"].get("head_radius") or 0.0)
        # fine enough for an eye socket and a nostril to survive the fusing: a twentieth of the cranium
        voxel = max(extent / 700, min(rc / 20 if rc else thin / 2.2, extent / 160))
        del area
        mod = obj.modifiers.new("remesh", "REMESH")
        mod.mode, mod.voxel_size, mod.use_smooth_shade = "VOXEL", voxel, True
        h.apply_modifiers(obj)
        sm = obj.modifiers.new("smooth", "LAPLACIANSMOOTH")
        sm.iterations, sm.lambda_factor, sm.use_volume_preserve = 8, 0.6 if finish != "plush" else 1.4, True
        h.apply_modifiers(obj)
        keep_skin(obj)
        carve(obj, [p for p in prims if p["kind"] == "cut"])
        sm = obj.modifiers.new("smooth2", "LAPLACIANSMOOTH")
        sm.iterations, sm.lambda_factor, sm.use_volume_preserve = 2, 0.4, True
        h.apply_modifiers(obj)
        keep = lay["facts"].get("head_keep")
        if keep:   # the head keeps about four times the triangles per area the body does
            c, reach = _V(keep[0]), float(keep[1])
            vg = obj.vertex_groups.new(name="thin_more")
            for v in obj.data.vertices:
                d = (v.co - c).length
                vg.add([v.index], 0.12 if d < reach else min(1.0, 0.12 + 0.88 * (d - reach) / (reach * 0.6)), "REPLACE")
        if finish == "wrapped":
            obj.data.update()
            _bands(obj, lay)
        obj.data.calc_loop_triangles()
        have = len(obj.data.loop_triangles)
        if have > budget:
            dec = obj.modifiers.new("thin", "DECIMATE")
            dec.ratio = budget / have
            if "thin_more" in obj.vertex_groups:
                dec.vertex_group, dec.vertex_group_factor = "thin_more", 3.0
            h.apply_modifiers(obj)
        if "thin_more" in obj.vertex_groups:
            obj.vertex_groups.remove(obj.vertex_groups["thin_more"])
        keep_skin(obj)
    for poly in obj.data.polygons:
        poly.use_smooth = True
    obj[h.NO_BEVEL_KEY] = 1 if part != "plinth" else 0
    if part == "plinth":
        del obj[h.NO_BEVEL_KEY]
    if part in ("eyes", "teeth"):
        obj["mg_keep_detail"] = 1
    return obj


# --- the skeleton, weights and clips -----------------------------------------------------------

def make_skeleton(bones, dz):
    arm_data = bpy.data.armatures.new(cb.RIG_NAME)
    arm = bpy.data.objects.new(cb.RIG_NAME, arm_data)
    bpy.context.scene.collection.objects.link(arm)
    bpy.context.view_layer.objects.active = arm
    for o in bpy.context.scene.objects:
        o.select_set(o is arm)
    bpy.ops.object.mode_set(mode="EDIT")
    made = {}
    for b in bones:
        eb = arm_data.edit_bones.new(b["name"])
        eb.head = _V(b["head"]) + Vector((0, 0, dz))
        eb.tail = _V(b["tail"]) + Vector((0, 0, dz))
        if (eb.tail - eb.head).length < 1e-4:
            eb.tail = eb.head + Vector((0, 0, 0.01))
        eb.roll = 0.0
        eb.use_deform = bool(b["deform"])
        if b["parent"]:
            eb.parent = made[b["parent"]]
            eb.use_connect = (eb.head - made[b["parent"]].tail).length < 1e-5
        made[b["name"]] = eb
    bpy.ops.object.mode_set(mode="OBJECT")
    arm[cb.RIG_KEY] = 1
    arm.data.display_type = "STICK"
    for pb in arm.pose.bones:
        pb.rotation_mode = "QUATERNION"
    return arm


def _fill_weights(obj, bones, dz):
    """Any vertex with no weight (bone heat can miss some) takes the two nearest bones'."""
    segs = []
    gi = {}
    for b in bones:
        if not b["deform"]:
            continue
        g = obj.vertex_groups.get(b["name"]) or obj.vertex_groups.new(name=b["name"])
        gi[b["name"]] = g
        segs.append((b["name"], _V(b["head"]) + Vector((0, 0, dz)), _V(b["tail"]) + Vector((0, 0, dz))))
    names = {g.index for g in obj.vertex_groups}
    filled = 0
    for v in obj.data.vertices:
        if any(g.group in names and g.weight > 1e-4 for g in v.groups):
            continue
        near = sorted((_seg_dist(v.co, a, b), n) for n, a, b in segs)[:2]
        ws = [1 / (d + 1e-4) ** 2 for d, _ in near]
        for (d, n), w in zip(near, ws):
            gi[n].add([v.index], w / sum(ws), "REPLACE")
        filled += 1
    return filled


def _limit(obj):
    bpy.context.view_layer.objects.active = obj
    for o in bpy.context.scene.objects:
        o.select_set(o is obj)
    try:
        bpy.ops.object.vertex_group_limit_total(group_select_mode="ALL", limit=4)
        bpy.ops.object.vertex_group_normalize_all(group_select_mode="ALL", lock_active=False)
    except RuntimeError:
        pass


def _smooth01(x):
    x = max(0.0, min(1.0, x))
    return x * x * (3 - 2 * x)


# the top of a limb starts inside the body: where the body's skin and the limb's are equally near, the
# body's wins (else a fat thigh takes the rump with it when it swings)
BIAS = {"leg_upper": 1.35, "arm_upper": 1.3, "clavicle": 1.3}
TRUNK = ("pelvis", "spine")
LOWER_LIMB = ("leg_lower", "foot", "toe", "arm_lower", "hand")


def graph_weights(obj, bones, dz):
    """A smooth skin weighted from the graph it was made round: each point belongs to the bone whose
    tube it lies on (its distance over the bone's thickness there is the smallest), and near a joint
    it is shared with the bone across the joint over a band as wide as the limb, so a knee bends
    and the skin past it follows the shin wholly."""
    deform = [b for b in bones if b["deform"] and not b["role"].startswith("wing")]
    info = {}
    for b in deform:
        a, c = _V(b["head"]) + Vector((0, 0, dz)), _V(b["tail"]) + Vector((0, 0, dz))
        kids = [x["name"] for x in deform if x["parent"] == b["name"] and (_V(x["head"]) - _V(b["tail"])).length < 1e-4]
        info[b["name"]] = (a, c, b["r0"], b["r1"], b["parent"] if any(x["name"] == b["parent"] for x in deform) else None,
                           kids[0] if len(kids) == 1 else None, BIAS.get(b["role"], 1.0))
    groups = {n: (obj.vertex_groups.get(n) or obj.vertex_groups.new(name=n)) for n in info}
    roles = {b["name"]: b["role"] for b in deform}
    unit = 0.25 * (sorted(b["r1"] for b in deform)[len(deform) // 2] or 0.01)
    # the trunk's tube is an ellipse (deeper than wide): a point on its surface is the trunk's, whatever
    # limb starts inside it
    trunk = {}
    for b in deform:
        if b["role"] in TRUNK:
            a, c = info[b["name"]][0], info[b["name"]][1]
            side, other = _frame(c - a) if (c - a).length > 1e-6 else (Vector((1, 0, 0)), Vector((0, 1, 0)))
            trunk[b["name"]] = (side, other, max(0.3, b.get("flat", 1.0)))
    for v in obj.data.vertices:
        best, bt, bn = 1e18, 0.0, None
        tb, tt, tn = 1e18, 0.0, None
        for n, (a, c, r0, r1, _, _, bias) in info.items():
            ab = c - a
            L2 = ab.length_squared
            t = 0.0 if L2 < 1e-12 else max(0.0, min(1.0, (v.co - a).dot(ab) / L2))
            r = max(1e-5, r0 + (r1 - r0) * t)
            off = v.co - (a + ab * t)
            d = off.length
            # inside a bone's tube: how deep, as a share of its thickness; outside it: how far from its
            # surface, the same measure for every bone (a toe beyond its foot bone is the foot's, not the
            # far, fat trunk's)
            score = (d / r if d <= r else 1.0 + (d - r) / unit) * bias
            if score < best:
                best, bt, bn = score, t, n
            if n in trunk and L2 > 1e-12 and 0.0 < (v.co - a).dot(ab) / L2 < 1.0:  # beside it, not past its ends
                side, other, flat = trunk[n]
                es = math.hypot(off.dot(side) / r, off.dot(other) / (r * flat))
                if es < tb:
                    tb, tt, tn = es, t, n
        # ...unless it lies on a lower leg or a foot that hangs beside the chest (an elbow at the chest's line)
        lower = bn is not None and roles.get(bn) in LOWER_LIMB and best <= 1.05
        if tn is not None and tb <= 1.12 and not lower:
            bt, bn = tt, tn
        a, c, r0, r1, parent, kid, _ = info[bn]
        L = max((c - a).length, 1e-6)
        band = min(0.45, max(0.12, 0.9 * max(r0, r1) / L))
        w = {bn: 1.0}
        if parent and bt < band:
            share = 0.5 * (1 - _smooth01(bt / band))
            w = {bn: 1 - share, parent: share}
        elif kid and bt > 1 - band:
            share = 0.5 * (1 - _smooth01((1 - bt) / band))
            w = {bn: 1 - share, kid: share}
        for n, x in w.items():
            if x > 1e-4:
                groups[n].add([v.index], x, "REPLACE")


def _soften(obj, repeat=7, keep=0.4):
    """The weights smoothed over the skin's neighbours, so no edge sits across a hard change of bone
    (where a leg leaves the body): each vertex keeps `keep` of its own weights and takes the rest
    from the vertices it shares an edge with. Done here, vertex by vertex: Blender's own operator
    needs a paint mode a background run does not have."""
    me = obj.data
    names = {g.index: g.name for g in obj.vertex_groups}
    w = [{g.group: g.weight for g in v.groups if g.weight > 1e-4} for v in me.vertices]
    near = [[] for _ in me.vertices]
    for e in me.edges:
        a, b = e.vertices
        near[a].append(b)
        near[b].append(a)
    for _ in range(repeat):
        out = []
        for i, own in enumerate(w):
            ns = near[i]
            if not ns:
                out.append(own)
                continue
            mix = {k: v * keep for k, v in own.items()}
            share = (1.0 - keep) / len(ns)
            for j in ns:
                for k, v in w[j].items():
                    mix[k] = mix.get(k, 0.0) + v * share
            out.append(mix)
        w = out
    for g in obj.vertex_groups:
        g.remove(range(len(me.vertices)))
    for i, own in enumerate(w):
        top = sorted(own.items(), key=lambda kv: -kv[1])[:4]
        tot = sum(v for _, v in top) or 1.0
        for k, v in top:
            if v / tot > 1e-3:
                obj.vertex_groups[names[k]].add([i], v / tot, "REPLACE")


def skin(arm, parts, lay, dz):
    """Every part on the skeleton: a smooth body weighted from its graph, the rest by the groups they
    carry (a membrane blended between its fingers, a plate wholly on its bone)."""
    for name, obj in parts.items():
        if name == "plinth":
            continue
        if name == "body" and lay["finish"] not in RIGID:
            graph_weights(obj, lay["bones"], dz)
            _soften(obj)
        mod = next((md for md in obj.modifiers if md.type == "ARMATURE"), None) or obj.modifiers.new("skin", "ARMATURE")
        mod.object = arm
        _fill_weights(obj, lay["bones"], dz)
        _limit(obj)
    return True


def _axis_local(pb, world_axis):
    return (pb.bone.matrix_local.to_3x3().inverted() @ _V(world_axis)).normalized()


def _rot(arm, name, axis, deg):
    pb = arm.pose.bones.get(name)
    if pb is None or abs(deg) < 1e-6:
        return
    pb.rotation_quaternion = pb.rotation_quaternion @ Quaternion(_axis_local(pb, axis), math.radians(deg))


def _reset(arm):
    for pb in arm.pose.bones:
        pb.rotation_quaternion = (1, 0, 0, 0)
        pb.location = (0, 0, 0)
        pb.scale = (1, 1, 1)


def _key(arm, frame):
    for pb in arm.pose.bones:
        pb.keyframe_insert("rotation_quaternion", frame=frame)
        pb.keyframe_insert("location", frame=frame)
        pb.keyframe_insert("scale", frame=frame)


def _clip(arm, name, frames, pose, step=2):
    act = bpy.data.actions.new(name)
    act.use_fake_user = True
    if arm.animation_data is None:
        arm.animation_data_create()
    arm.animation_data.action = act
    for f in list(range(0, frames, step)) + [frames]:
        _reset(arm)
        pose(f / frames)
        _key(arm, f)
    _reset(arm)
    return act


def _by_role(lay, *roles):
    return [b for b in lay["bones"] if b["role"] in roles]


def _phase(lay, b):
    if lay["plan"] == "quadruped":
        return {("back", "l"): 0.0, ("front", "l"): 0.25, ("back", "r"): 0.5, ("front", "r"): 0.75}.get(
            (b.get("group"), b.get("side")), 0.0)
    return 0.0 if b.get("side") == "l" else 0.5


def make_clips(arm, lay):
    plan, ref = lay["plan"], lay["facts"]["ref"]
    tails = _by_role(lay, "tail")
    spines = _by_role(lay, "spine", "pelvis")
    wings_up = _by_role(lay, "wing_upper")
    wings_fore = _by_role(lay, "wing_fore")
    tent = _by_role(lay, "tentacle")
    legs = {r: _by_role(lay, r) for r in ("leg_upper", "leg_lower", "foot", "toe", "arm_upper", "arm_lower")}
    root = arm.pose.bones.get("root")
    two_pi = 2 * math.pi
    X, Y, Z = (1, 0, 0), (0, 1, 0), (0, 0, 1)

    def idle(t):
        s = math.sin(two_pi * t)
        for b in spines[-2:]:
            _rot(arm, b["name"], X, 1.5 * s)
        _rot(arm, "neck_01", Z, 6 * s)
        _rot(arm, "head", Z, 5 * s)
        _rot(arm, "head", X, 3 * math.sin(2 * two_pi * t))
        _rot(arm, "jaw", X, 4 * s * s)
        for k, b in enumerate(tails):
            _rot(arm, b["name"], Z, 7 * s * (1 + 0.15 * k))
        for b in wings_up:
            _rot(arm, b["name"], Y, (-1 if b["side"] == "l" else 1) * 6 * s)
        for k, b in enumerate(tent):
            _rot(arm, b["name"], X, 9 * s * (1 if k % 2 else -1))
        if plan == "serpent":
            for k, b in enumerate(spines):
                _rot(arm, b["name"], Z, 3 * math.sin(two_pi * t) * math.sin(math.pi * k / max(1, len(spines))))
        if plan == "blob" and root is not None:
            root.scale = (1 + 0.03 * s, 1 - 0.04 * s, 1 + 0.03 * s)
        for b in legs["arm_upper"]:
            _rot(arm, b["name"], X, 2 * s)

    def walk(t):
        if plan == "serpent":
            n = len(spines) + len(tails)
            for k, b in enumerate(list(reversed(spines)) + tails):
                _rot(arm, b["name"], Z, 12 * math.sin(two_pi * (t - k / max(1, n) * 1.2)))
            return
        if plan == "blob":
            s = math.sin(2 * two_pi * t)
            if root is not None:
                root.scale = (1 + 0.08 * s, 1 - 0.1 * s, 1 + 0.08 * s)
            for k, b in enumerate(tent):
                _rot(arm, b["name"], X, 14 * math.sin(two_pi * (t + k / max(1, len(tent)))))
            return
        amp = 24 if plan == "biped" else 16
        for b in legs["leg_upper"]:
            ph = two_pi * (t + _phase(lay, b))
            _rot(arm, b["name"], X, -amp * math.sin(ph))
        for b in legs["leg_lower"]:
            ph = two_pi * (t + _phase(lay, b))
            _rot(arm, b["name"], X, 30 * max(0.0, math.cos(ph)))
        for b in legs["foot"] + legs["toe"]:
            ph = two_pi * (t + _phase(lay, b))
            _rot(arm, b["name"], X, 0.6 * amp * math.sin(ph) - 18 * max(0.0, math.cos(ph)) * (b["role"] == "foot"))
        for b in legs["arm_upper"]:
            ph = two_pi * (t + 0.5 + _phase(lay, b))
            _rot(arm, b["name"], X, -14 * math.sin(ph))
        for b in legs["arm_lower"]:
            _rot(arm, b["name"], X, -8)
        for k, b in enumerate(tails):
            _rot(arm, b["name"], Z, 5 * math.sin(two_pi * (t - 0.08 * k)))
        for b in spines:
            _rot(arm, b["name"], Z, 2 * math.sin(two_pi * t))
        if root is not None:
            root.location = (0, 0.012 * ref * math.cos(2 * two_pi * t), 0)

    def fly(t):
        s = math.sin(two_pi * t)
        for b in wings_up:
            _rot(arm, b["name"], Y, (-1 if b["side"] == "l" else 1) * 38 * s)
        for b in wings_fore:
            _rot(arm, b["name"], Y, (-1 if b["side"] == "l" else 1) * 14 * math.sin(two_pi * t - 0.7))
        for b in legs["leg_upper"]:
            _rot(arm, b["name"], X, 15)
        for b in legs["leg_lower"]:
            _rot(arm, b["name"], X, 18)
        for k, b in enumerate(tails):
            _rot(arm, b["name"], X, -3 * s)
        if root is not None:
            root.location = (0, 0.03 * ref * -s, 0)

    acts = [_clip(arm, "Idle", IDLE_FRAMES, idle)]
    acts.append(_clip(arm, "Walk", WALK_FRAMES, walk))
    if wings_up:
        acts.append(_clip(arm, "Fly", FLY_FRAMES, fly))
    return acts


# --- measuring for the checks ------------------------------------------------------------------

def _coords(obj):
    dg = bpy.context.evaluated_depsgraph_get()
    ev = obj.evaluated_get(dg)
    me = ev.to_mesh()
    out = [ev.matrix_world @ v.co for v in me.vertices]
    ev.to_mesh_clear()
    return out


def _stretch(obj, rest, now):
    lengths = sorted((rest[e.vertices[0]] - rest[e.vertices[1]]).length for e in obj.data.edges)
    floor = lengths[len(lengths) // 2] * 0.5 if lengths else 0.0
    worst = 1.0
    for e in obj.data.edges:
        a, b = e.vertices
        r = (rest[a] - rest[b]).length
        if r > max(floor, 1e-6):
            worst = max(worst, (now[a] - now[b]).length / r)
    return worst


def _main_bone(obj):
    names = {g.index: g.name for g in obj.vertex_groups}
    out = []
    for v in obj.data.vertices:
        best = max(v.groups, key=lambda g: g.weight, default=None)
        out.append(names.get(best.group) if best is not None else None)
    return out


def _descendants(lay, name):
    kids = {name}
    changed = True
    while changed:
        changed = False
        for b in lay["bones"]:
            if b["parent"] in kids and b["name"] not in kids:
                kids.add(b["name"])
                changed = True
    return kids


def bend_test(arm, objs, lay):
    """Each limb's middle joint (knee, elbow, a wing's forearm, a tail's middle) bent 45 degrees: the
    skin past the joint must follow it, and must not tear."""
    if arm.animation_data is not None:
        arm.animation_data.action = None
    _reset(arm)
    bpy.context.view_layer.update()
    cache = {}

    def of(name):
        if name not in cache:
            cache[name] = (_coords(objs[name]), _main_bone(objs[name]))
        return cache[name]
    out = {}
    tests = [b for b in lay["bones"] if b["role"] in ("leg_lower", "arm_lower", "wing_fore")]
    tails = _by_role(lay, "tail")
    if tails:
        tests.append(tails[len(tails) // 2])
    for b in tests:
        part = "wings" if b["role"].startswith("wing") else "body"
        if part not in objs:
            continue
        body = objs[part]
        rest, main = of(part)
        pb = arm.pose.bones[b["name"]]
        d = (_V(b["tail"]) - _V(b["head"])).normalized()
        axis = d.cross(Vector((0, 1, 0)))
        if axis.length < 0.3:
            axis = Vector((1, 0, 0))
        _reset(arm)
        _rot(arm, b["name"], axis, 45)
        bpy.context.view_layer.update()
        now = _coords(body)
        kids = _descendants(lay, b["name"])
        head = pb.head.copy()
        R = Matrix.Rotation(math.radians(45), 3, axis.normalized())
        moved, want, n = 0.0, 0.0, 0
        for i, nm in enumerate(main):
            if nm in kids:
                q = rest[i]
                exp = (R @ (q - head)) + head
                want += (exp - q).length
                moved += (now[i] - q).length
                n += 1
        st = _stretch(body, rest, now)
        if n == 0:
            out[b["name"]] = {"ok": False, "why": "no skin on it"}
            continue
        share = moved / max(want, 1e-9)
        ok = share >= 0.55 and st <= 3.0
        out[b["name"]] = {"ok": ok, "follow": round(share, 2), "stretch": round(st, 2),
                          "why": "" if ok else (f"the skin follows {share:.0%}" if share < 0.55 else f"stretches {st:.1f}x")}
    _reset(arm)
    bpy.context.view_layer.update()
    return out


def clip_stretch(arm, body, acts):
    _reset(arm)
    arm.animation_data.action = None
    bpy.context.view_layer.update()
    rest = _coords(body)
    out = {}
    for act in acts:
        arm.animation_data.action = act
        a, b = (int(v) for v in act.frame_range)
        worst = 1.0
        for f in range(a, b + 1, 4):
            bpy.context.scene.frame_set(f)
            worst = max(worst, _stretch(body, rest, _coords(body)))
        out[act.name] = round(worst, 2)
    return out


def _symmetry(objs):
    pts = [p for o in objs for p in _coords(o)]
    if not pts:
        return 0.0
    kd = KDTree(len(pts))
    for i, p in enumerate(pts):
        kd.insert(p, i)
    kd.balance()
    step = max(1, len(pts) // 700)
    ds = sorted(kd.find(Vector((-p.x, p.y, p.z)))[2] for p in pts[::step])
    return ds[int(0.95 * (len(ds) - 1))]


def _outline(objs, n=48):
    """The share of the bounding box each view's outline fills (side and front)."""
    tris = []
    for o in objs:
        me = o.data
        me.calc_loop_triangles()
        co = [o.matrix_world @ v.co for v in me.vertices]
        for t in me.loop_triangles:
            tris.append([co[i] for i in t.vertices])
    if not tris:
        return {}
    out = {}
    for view, (ia, ib) in (("side", (1, 2)), ("front", (0, 2))):
        a = [p[ia] for t in tris for p in t]
        b = [p[ib] for t in tris for p in t]
        lo_a, hi_a, lo_b, hi_b = min(a), max(a), min(b), max(b)
        wa, wb = max(hi_a - lo_a, 1e-9), max(hi_b - lo_b, 1e-9)
        cells = set()
        for t in tris:
            for u, v in ((0.33, 0.33), (1, 0), (0, 1), (0, 0), (0.5, 0.5), (0.5, 0), (0, 0.5)):
                p = t[0] + (t[1] - t[0]) * u + (t[2] - t[0]) * v if u + v <= 1 else t[0]
                cells.add((min(n - 1, int((p[ia] - lo_a) / wa * n)), min(n - 1, int((p[ib] - lo_b) / wb * n))))
        out[view] = round(len(cells) / (n * n), 3)
    return out


def _islands(obj):
    me = obj.data
    parent = list(range(len(me.vertices)))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i
    for e in me.edges:
        a, b = find(e.vertices[0]), find(e.vertices[1])
        if a != b:
            parent[a] = b
    return len({find(i) for i in range(len(me.vertices))})


def _piece_gaps(objs, lay):
    """Hard, rock or bone pieces: each bone's pieces (shells and joints alike) must reach its parent's."""
    box = {}
    for obj in objs:
        groups = {g.index: g.name for g in obj.vertex_groups}
        for v in obj.data.vertices:
            g = max(v.groups, key=lambda g: g.weight, default=None)
            if g is None:
                continue
            n = groups[g.group]
            lo, hi = box.setdefault(n, [v.co.copy(), v.co.copy()])
            for i in range(3):
                lo[i] = min(lo[i], v.co[i])
                hi[i] = max(hi[i], v.co[i])
    tol = 0.01 * lay["facts"]["ref"]
    gaps = []
    for b in lay["bones"]:
        if b["name"] not in box:
            continue
        p = b["parent"]
        while p and p not in box:
            p = next((x["parent"] for x in lay["bones"] if x["name"] == p), None)
        if not p:
            continue
        (a0, a1), (b0, b1) = box[b["name"]], box[p]
        if any(a0[i] > b1[i] + tol or b0[i] > a1[i] + tol for i in range(3)):
            gaps.append(f"{b['name']} and {p}")
    return gaps


def _key_dimension(lay, body, objs):
    plan, f = lay["plan"], lay["facts"]
    co = [body.matrix_world @ v.co for v in body.data.vertices]
    base = lay.get("plinth", 0.0)
    if plan == "biped":
        c, r = _V(f["head_centre"]), f["head_radius"]
        top = max((p.z for p in co if (p.xy - c.xy).length < r * 0.7), default=max(p.z for p in co))
        return {"what": "standing height", "built": round(top - base, 4)}
    if plan == "quadruped":
        sp = next(b for b in lay["bones"] if b["name"] == "spine_03")
        y = _V(sp["head"]).y
        span = 0.12 * lay["facts"]["ref"]
        near = [p.z for p in co if abs(p.y - y) < span and abs(p.x) < 0.35 * lay["facts"]["ref"] * 0.4]
        return {"what": "shoulder height", "built": round(max(near, default=0.0) - base, 4)}
    if plan == "serpent":
        chain = sorted((b for b in lay["bones"] if b["role"] in ("spine", "tail")),
                       key=lambda b: -_V(b["head"]).y if b["role"] == "spine" else _V(b["head"]).y)
        pts = [_V(b["head"]) for b in lay["bones"] if b["role"] in ("spine", "tail")]
        length = sum((_V(b["tail"]) - _V(b["head"])).length for b in lay["bones"] if b["role"] in ("spine", "tail"))
        head_end = _V(f["snout_tip"])
        neck = _V(next(b for b in lay["bones"] if b["name"] == "head")["head"])
        return {"what": "length nose to tail", "built": round(length + (head_end - neck).length, 4)}
    return {"what": "height", "built": round(max(p.z for p in co) - min(p.z for p in co), 4)}


def _feet_gap(body, lay):
    groups = {g.index: g.name for g in body.vertex_groups}
    feet = {b["name"] for b in lay["bones"] if b["role"] in ("toe", "foot") and
            not any(x["parent"] == b["name"] and x["role"] == "toe" for x in lay["bones"])}
    if not feet:
        return None
    low = {}
    for v in body.data.vertices:
        g = max(v.groups, key=lambda g: g.weight, default=None)
        if g is None or groups.get(g.group) not in feet:
            continue
        n = groups[g.group]
        low[n] = min(low.get(n, 1e9), (body.matrix_world @ v.co).z)
    base = lay.get("plinth", 0.0)
    return round(max((z - base for z in low.values()), default=0.0), 4) if low else None


def assemble(parts, lay, report_path):
    """The creature on the floor, its skeleton, skin weights and clips, and what the checks need."""
    objs = {n: o for n, o in parts.items() if o is not None}
    body = objs.get("body")
    meshes = [o for n, o in objs.items() if n != "plinth"]
    low = min((o.matrix_world @ v.co).z for o in meshes for v in o.data.vertices)
    base = float(lay.get("plinth", 0.0))
    dz = base - low
    for o in meshes:
        for v in o.data.vertices:
            v.co.z += dz
        o.data.update()
    report = {"ref": lay["facts"]["ref"], "warnings": []}
    statue = lay["finish"] in STATUE
    if lay["finish"] in PIECES:   # armour and rock: smooth faces, crisp bevels and cut edges
        sharp = math.radians(40 if lay["finish"] == "hard" else 28)
        for n, o in objs.items():
            if n != "plinth" and hasattr(o.data, "set_sharp_from_angle"):
                o.data.shade_smooth()
                o.data.set_sharp_from_angle(angle=math.pi if n == "eyes" else sharp)
    else:                         # living skin, horn and bone are shaded smooth all over: no crisp edges
        for o in meshes:
            if hasattr(o.data, "set_sharp_from_angle"):
                o.data.shade_smooth()
                o.data.set_sharp_from_angle(angle=math.pi)
            for p in o.data.polygons:
                p.use_smooth = True
    if not statue:
        arm = make_skeleton(lay["bones"], dz)
        heat = skin(arm, objs, lay, dz)
        if heat is False:
            report["warnings"].append("bone heat could not weight the body: it was weighted by the nearest bones")
        acts = make_clips(arm, lay)
        report["clips"] = [{"name": a.name, "frames": [int(v) for v in a.frame_range]} for a in acts]
        report["bends"] = bend_test(arm, objs, lay) if body is not None else {}
        report["stretch"] = clip_stretch(arm, body, acts) if body is not None else {}
        arm.animation_data.action = acts[0]
        bpy.context.scene.frame_start, bpy.context.scene.frame_end = 0, IDLE_FRAMES
        bpy.context.scene.frame_set(0)
        report["bones"] = len(arm.data.bones)
        dnames = {b.name for b in arm.data.bones if b.use_deform}
        loose, most = {}, 0
        for n, o in objs.items():
            if n == "plinth":
                continue
            gi = {g.index for g in o.vertex_groups if g.name in dnames}
            k = 0
            for v in o.data.vertices:
                ws = [g for g in v.groups if g.group in gi and g.weight > 1e-4]
                most = max(most, len(ws))
                k += not ws
            loose[n] = k
        report["unweighted"] = loose
        report["max_influences"] = most
    else:
        report["bones"] = 0
    bpy.context.view_layer.update()
    shown = list(objs.values())
    report["symmetry"] = round(_symmetry([o for n, o in objs.items() if n != "plinth"]), 4)
    report["outline"] = _outline([o for n, o in objs.items() if n != "plinth"])
    if body is not None:
        report["body_islands"] = _islands(body) if lay["finish"] not in RIGID else None
        if lay["finish"] in RIGID:
            report["piece_gaps"] = _piece_gaps([body] if lay["finish"] not in PIECES else
                                               [o for n, o in objs.items() if n != "plinth"], lay)
        report["key"] = _key_dimension(lay, body, shown)
        if lay["plan"] in ("biped", "quadruped") and not statue:
            report["feet_gap"] = _feet_gap(body, lay)
    tris = 0
    for o in shown:
        o.data.calc_loop_triangles()
        tris += len(o.data.loop_triangles)
    report["triangles"] = tris
    lo = [min((o.matrix_world @ v.co)[i] for o in shown for v in o.data.vertices) for i in range(3)]
    hi = [max((o.matrix_world @ v.co)[i] for o in shown for v in o.data.vertices) for i in range(3)]
    report["size"] = [round(hi[i] - lo[i], 4) for i in range(3)]
    with open(report_path, "w", encoding="utf-8") as fh:
        json.dump(report, fh, indent=1)
    return report


# --- materials ---------------------------------------------------------------------------------

def _rgb(hexa):
    return tuple(int(hexa[i:i + 2], 16) / 255 for i in (1, 3, 5))


def _edges(nt, geo, radius, soft=0.1):
    """1 along a crisp edge, 0 on the open face: where a rounded-off normal leaves the true one. (Pointiness
    cannot tell them apart on pieces this coarse: every vertex of a low ring is a corner to it.)"""
    bevel = nt.nodes.new("ShaderNodeBevel")
    bevel.samples = 6
    bevel.inputs["Radius"].default_value = radius
    d = nt.nodes.new("ShaderNodeVectorMath")
    d.operation = "DOT_PRODUCT"
    m._link(nt, bevel.outputs["Normal"], d.inputs[0])
    m._link(nt, geo.outputs["Normal"], d.inputs[1])
    return m._map_range(nt, d.outputs["Value"], 1.0, 0.0, 1.0 - soft, 0.997)


def _armour(c, name, ref, metal=(0.55, 0.55, 0.57), gloss=0.4):
    """A robot's paint: an even coat a little uneven in tone, grime gathered in the recesses and the
    panel lines, bare metal showing where the edges have worn, fine scratches in its gloss."""
    lin = m._linear(c)
    mat, nt, bsdf = m._new(name, lin, 0.0, gloss)
    k = 1.0 / max(0.2, ref)
    geo = nt.nodes.new("ShaderNodeNewGeometry")
    tone = m._noise(nt, m._coords(nt, (1.5 * k,) * 3), 1.0, 3.0)
    col = m._mix_color(nt, m._map_range(nt, tone.outputs["Fac"], 0.0, 1.0, 0.35, 0.65), m._scaled(lin, 0.88), m._scaled(lin, 1.1))
    # grime: dirt lying along the panel lines, the bevels and where one plate meets the next, found from the
    # edges (not from an occlusion node: the export cannot bake one, and the paint would go out plain)
    dirt = m._noise(nt, m._coords(nt, (6.0 * k,) * 3), 1.0, 5.0, 0.7)
    grime = m._math(nt, "MULTIPLY", _edges(nt, geo, 0.05 * ref, soft=0.3), m._map_range(nt, dirt.outputs["Fac"], 0.35, 1.0, 0.3, 0.65))
    # streaks: dirt washed down the plates in thin runs, on the faces that stand upright
    runs = m._noise(nt, m._coords(nt, (40.0 * k, 40.0 * k, 1.6 * k)), 1.0, 4.0, 0.6)
    facing = nt.nodes.new("ShaderNodeSeparateXYZ")
    m._link(nt, geo.outputs["Normal"], facing.inputs["Vector"])
    upright = m._map_range(nt, m._math(nt, "ABSOLUTE", facing.outputs["Z"], 0.0), 1.0, 0.0, 0.3, 0.7)
    patchy = m._noise(nt, m._coords(nt, (2.5 * k,) * 3), 1.0, 3.0)
    streak = m._math(nt, "MULTIPLY", m._math(nt, "MULTIPLY", m._map_range(nt, runs.outputs["Fac"], 0.0, 1.0, 0.52, 0.7), upright),
                     m._map_range(nt, patchy.outputs["Fac"], 0.0, 1.0, 0.42, 0.62))
    grime = m._math(nt, "MAXIMUM", grime, m._math(nt, "MULTIPLY", streak, 0.55))
    col = m._mix_color(nt, grime, col, m._linear((0.1, 0.085, 0.07)))
    chips = m._noise(nt, m._coords(nt, (28.0 * k,) * 3), 1.0, 5.0, 0.7)
    worn = m._math(nt, "MULTIPLY", _edges(nt, geo, 0.035 * ref, soft=0.16),
                   m._map_range(nt, chips.outputs["Fac"], 0.0, 1.0, 0.26, 0.46))
    # scuffs: bare patches away from any edge, where the paint has been knocked off
    scuff = m._noise(nt, m._coords(nt, (9.0 * k,) * 3), 1.0, 6.0, 0.75)
    worn = m._math(nt, "MAXIMUM", worn, m._math(nt, "MULTIPLY", m._map_range(nt, scuff.outputs["Fac"], 0.0, 1.0, 0.66, 0.7),
                                                 m._map_range(nt, chips.outputs["Fac"], 0.0, 1.0, 0.35, 0.5)))
    worn = m._math(nt, "MINIMUM", m._math(nt, "MULTIPLY", worn, 3.0), 1.0)
    m._link(nt, m._mix_color(nt, worn, col, m._linear(metal)), m._socket(bsdf, "base_color"))
    m._link(nt, worn, m._socket(bsdf, "metallic"))
    scratch = m._noise(nt, m._coords(nt, (60.0 * k, 60.0 * k, 4.0 * k)), 1.0, 4.0, 0.6)
    rough = m._math(nt, "ADD", m._map_range(nt, scratch.outputs["Fac"], gloss - 0.06, gloss + 0.12, 0.3, 0.7),
                    m._math(nt, "MULTIPLY", grime, 0.3))
    m._link(nt, rough, m._socket(bsdf, "roughness"))
    m._bump(nt, bsdf, m._math(nt, "ADD", m._math(nt, "MULTIPLY", chips.outputs["Fac"], 0.3), scratch.outputs["Fac"]), 0.12,
            0.002 * ref)
    return mat


def _frame_metal(c, name, ref):
    """A robot's inner frame and joints: dark machined metal, brighter where it rubs."""
    lin = m._linear(c)
    mat, nt, bsdf = m._new(name, lin, 0.9, 0.42)
    k = 1.0 / max(0.2, ref)
    geo = nt.nodes.new("ShaderNodeNewGeometry")
    turn = m._noise(nt, m._coords(nt, (8.0 * k, 8.0 * k, 90.0 * k)), 1.0, 3.0)
    rub = m._math(nt, "MULTIPLY", _edges(nt, geo, 0.012 * ref), 0.7)
    m._link(nt, m._mix_color(nt, rub, m._mix_color(nt, turn.outputs["Fac"], m._scaled(lin, 0.8), m._scaled(lin, 1.25)),
                             m._scaled(lin, 3.0)), m._socket(bsdf, "base_color"))
    m._link(nt, m._map_range(nt, turn.outputs["Fac"], 0.32, 0.55), m._socket(bsdf, "roughness"))
    m._bump(nt, bsdf, turn.outputs["Fac"], 0.2, 0.001 * ref)
    return mat


def _rock(c, name, ref):
    """A golem's stone: patches of tone, faint layers, dark cracks sunk into it, edges knocked pale,
    moss and dust on the faces that look up."""
    lin = m._linear(c)
    mat, nt, bsdf = m._new(name, lin, 0.0, 0.9)
    k = 1.0 / max(0.2, ref)
    geo = nt.nodes.new("ShaderNodeNewGeometry")
    patches = m._noise(nt, m._coords(nt, (1.3 * k,) * 3), 1.0, 5.0, 0.6)
    col = m._mix_color(nt, m._map_range(nt, patches.outputs["Fac"], 0.0, 1.0, 0.3, 0.7), m._scaled(lin, 0.7), m._scaled(lin, 1.22))
    layers = m._noise(nt, m._coords(nt, (0.6 * k, 0.6 * k, 7.0 * k)), 1.0, 3.0)
    col = m._mix_color(nt, m._map_range(nt, layers.outputs["Fac"], 0.0, 0.4, 0.45, 0.6), col, m._scaled(lin, 0.55))
    # cracks: the edges of a cell pattern pushed about by noise, so they wander
    coords = m._coords(nt, (2.4 * k,) * 3)
    wander = m._noise(nt, coords, 1.6, 3.0)
    push = nt.nodes.new("ShaderNodeVectorMath")
    push.operation = "ADD"
    m._link(nt, coords, push.inputs[0])
    m._link(nt, wander.outputs["Color"], push.inputs[1])
    cells = nt.nodes.new("ShaderNodeTexVoronoi")
    cells.feature = "DISTANCE_TO_EDGE"
    cells.inputs["Scale"].default_value = 1.0
    m._link(nt, push.outputs[0], cells.inputs["Vector"])
    crack = m._map_range(nt, cells.outputs["Distance"], 1.0, 0.0, 0.0, 0.03)                 # 1 in a crack
    fine_cells = nt.nodes.new("ShaderNodeTexVoronoi")
    fine_cells.feature = "DISTANCE_TO_EDGE"
    fine_cells.inputs["Scale"].default_value = 3.2
    m._link(nt, push.outputs[0], fine_cells.inputs["Vector"])
    hair = m._math(nt, "MULTIPLY", m._map_range(nt, fine_cells.outputs["Distance"], 1.0, 0.0, 0.0, 0.03),
                   m._map_range(nt, patches.outputs["Fac"], 0.0, 1.0, 0.5, 0.62))               # hairline cracks, in patches
    crack = m._math(nt, "MAXIMUM", crack, m._math(nt, "MULTIPLY", hair, 0.7))
    pale = m._math(nt, "MULTIPLY", _edges(nt, geo, 0.03 * ref, soft=0.2), 0.6)
    col = m._mix_color(nt, pale, col, m._scaled(lin, 1.6))
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    m._link(nt, geo.outputs["Normal"], sep.inputs["Vector"])
    up = m._map_range(nt, sep.outputs["Z"], 0.0, 1.0, 0.45, 0.85)
    growth = m._noise(nt, m._coords(nt, (2.2 * k,) * 3), 1.0, 5.0, 0.7)
    moss = m._math(nt, "MULTIPLY", up, m._map_range(nt, growth.outputs["Fac"], 0.0, 1.0, 0.46, 0.6))
    col = m._mix_color(nt, m._math(nt, "MULTIPLY", up, 0.25), col, m._scaled(lin, 1.35))        # dust
    col = m._mix_color(nt, m._math(nt, "MULTIPLY", moss, 0.85), col, m._linear((0.2, 0.27, 0.1)))
    col = m._mix_color(nt, m._math(nt, "MULTIPLY", crack, 0.9), col, m._scaled(lin, 0.1))
    m._link(nt, col, m._socket(bsdf, "base_color"))
    grain = m._noise(nt, m._coords(nt, (30.0 * k,) * 3), 1.0, 4.0, 0.65)
    height = m._math(nt, "ADD", m._math(nt, "MULTIPLY", patches.outputs["Fac"], 0.6), m._math(nt, "MULTIPLY", grain.outputs["Fac"], 0.35))
    height = m._math(nt, "SUBTRACT", m._math(nt, "ADD", height, m._math(nt, "MULTIPLY", moss, 0.25)), m._math(nt, "MULTIPLY", crack, 1.6))
    m._bump(nt, bsdf, height, 0.8, 0.02 * ref)
    return mat


def fur_material(c, name, ref, height=None):
    """A coat of fur as a skin: clumps of hair lying down the body, each clump its own shade and raised
    from the seams between them, fine strands along every clump, the back darker and the front of
    the trunk paler, a soft sheen. `height` (a standing beast's): where the pale front lies. Where
    the mesh carries the attribute mg_bare (fingers, toes) the fur gives way to dark bare skin."""
    lin = m._linear(c)
    mat, nt, bsdf = m._new(name, lin, 0.0, 0.85)
    m._set(bsdf, "sheen", 0.15)
    k = 1.0 / max(0.2, ref)
    # clumps: long cells running down the body (stretched along Z), their edges the dark partings
    wave = m._noise(nt, m._coords(nt, (5.0 * k,) * 3), 1.0, 2.0)
    base = m._coords(nt, (46.0 * k, 46.0 * k, 5.0 * k))
    push = nt.nodes.new("ShaderNodeVectorMath")
    push.operation = "ADD"
    m._link(nt, base, push.inputs[0])
    m._link(nt, wave.outputs["Color"], push.inputs[1])
    cells = nt.nodes.new("ShaderNodeTexVoronoi")
    cells.inputs["Scale"].default_value = 1.0
    m._link(nt, push.outputs[0], cells.inputs["Vector"])
    edges = nt.nodes.new("ShaderNodeTexVoronoi")
    edges.feature = "DISTANCE_TO_EDGE"
    edges.inputs["Scale"].default_value = 1.0
    m._link(nt, push.outputs[0], edges.inputs["Vector"])
    clump = m._map_range(nt, edges.outputs["Distance"], 0.0, 1.0, 0.0, 0.5)             # soft: 0 in a parting, 1 on a clump            # 0 in a parting, 1 on a clump
    strands = m._noise(nt, m._coords(nt, (620.0 * k, 620.0 * k, 12.0 * k)), 1.0, 3.0)
    height_ = m._math(nt, "ADD", m._math(nt, "MULTIPLY", clump, 0.7), m._math(nt, "MULTIPLY", strands.outputs["Fac"], 1.6))
    m._bump(nt, bsdf, height_, 0.6, 0.012 * ref)
    tone = m._mix_color(nt, cells.outputs["Color"], m._scaled(lin, 0.55), m._scaled(lin, 1.0))        # each clump its own shade
    tone = m._mix_color(nt, m._map_range(nt, strands.outputs["Fac"], 0.0, 1.0, 0.3, 0.7), m._scaled(lin, 0.45), tone)
    tone = m._mix_color(nt, clump, m._mix_color(nt, clump, m._scaled(lin, 0.62), tone), tone)   # partings only a shade darker
    geo = nt.nodes.new("ShaderNodeNewGeometry")
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    m._link(nt, geo.outputs["Normal"], sep.inputs["Vector"])
    back = m._map_range(nt, sep.outputs["Y"], 0.0, 0.55, 0.1, 0.9)                     # a standing beast's back faces +Y
    tone = m._mix_color(nt, back, tone, m._mix_color(nt, clump, m._scaled(lin, 0.2), m._scaled(lin, 0.5)))
    if height:
        pos = nt.nodes.new("ShaderNodeSeparateXYZ")
        m._link(nt, m._coords(nt), pos.inputs["Vector"])
        band = m._map_range(nt, pos.outputs["Z"], 0.0, 1.0, 0.5 * height, 0.6 * height)      # the chest, the throat, the muzzle
        front = m._math(nt, "MULTIPLY", band, m._map_range(nt, sep.outputs["Y"], 1.0, 0.0, -0.9, -0.45))
        pale = m._mix_color(nt, clump, m._scaled(lin, 0.7), (min(1.0, lin[0] * 2.2 + 0.05), min(1.0, lin[1] * 2.1 + 0.045),
                                                             min(1.0, lin[2] * 1.9 + 0.035)))
        tone = m._mix_color(nt, m._math(nt, "MULTIPLY", front, 0.5), tone, pale)
    bare = nt.nodes.new("ShaderNodeAttribute")
    bare.attribute_name = "mg_bare"
    skin = m._noise(nt, m._coords(nt, (160.0 * k,) * 3), 1.0, 3.0)
    hide = m._mix_color(nt, skin.outputs["Fac"], (0.012, 0.01, 0.009), (0.035, 0.028, 0.025))
    m._link(nt, m._mix_color(nt, bare.outputs["Fac"], tone, hide), m._socket(bsdf, "base_color"))
    m._link(nt, m._map_range(nt, bare.outputs["Fac"], 0.85, 0.5), m._socket(bsdf, "roughness"))
    return mat


def _surface(look, colour, name, ref_scale=1.0):
    fin = look["finish"]
    c = _rgb(colour)
    if fin == "stone":
        return m.stone(c, roughness=0.85, mottle=0.3, scale=3.0, name=name)
    if fin == "bronze":
        mat, nt, bsdf = m._new(name, m._linear(c), 1.0, 0.38)
        tex = m._noise(nt, m._coords(nt, (6.0, 6.0, 6.0)), 1.0, 4.0)
        patina = m._mix_color(nt, m._map_range(nt, tex.outputs["Fac"], 0.0, 0.6, 0.45, 0.7), m._linear(c),
                              m._linear((0.25, 0.45, 0.38)))
        m._link(nt, patina, m._socket(bsdf, "base_color"))
        return mat
    if fin == "hard":
        return _armour(c, name, ref_scale)
    if fin == "rock":
        return _rock(c, name, ref_scale)
    if fin == "plush":
        mat, nt, bsdf = m._new(name, m._linear(c), 0.0, 0.95)
        m._set(bsdf, "sheen", 1.0)
        tex = m._noise(nt, m._coords(nt, (400.0, 400.0, 400.0)), 1.0, 3.0)
        m._bump(nt, bsdf, tex.outputs["Fac"], 0.25, 0.0008)
        return mat
    if fin == "wrapped":
        return m.fabric(c, weave_scale=180.0, roughness=0.9, sheen=0.2, name=name)
    if fin == "bone":
        mat, nt, bsdf = m._new(name, m._linear(c), 0.0, 0.7)
        tex = m._noise(nt, m._coords(nt, (30.0, 30.0, 30.0)), 1.0, 5.0)
        m._bump(nt, bsdf, tex.outputs["Fac"], 0.25, 0.002)
        return mat
    if fin == "fur":
        return fur_material(c, name, ref_scale)
    mat, nt, bsdf = m._new(name, m._linear(c), 0.0, 0.42 if fin == "scales" else 0.62)
    lin = m._linear(c)
    if fin == "scales":
        # two sizes of scale laid over each other; each scale domed, the seams between them dark and sunk
        coords = m._coords(nt)
        big = nt.nodes.new("ShaderNodeTexVoronoi")
        big.inputs["Scale"].default_value = 60.0 / max(0.2, ref_scale)
        m._link(nt, coords, big.inputs["Vector"])
        edge = nt.nodes.new("ShaderNodeTexVoronoi")
        edge.feature = "DISTANCE_TO_EDGE"
        edge.inputs["Scale"].default_value = 60.0 / max(0.2, ref_scale)
        m._link(nt, coords, edge.inputs["Vector"])
        seam = m._map_range(nt, edge.outputs["Distance"], 0.0, 1.0, 0.0, 0.09)       # 0 in a seam, 1 on a scale
        dome = m._math(nt, "MULTIPLY", seam, m._map_range(nt, big.outputs["Distance"], 1.0, 0.55, 0.0, 0.6))
        m._bump(nt, bsdf, dome, 0.9, 0.006 * ref_scale)
        tone = m._mix_color(nt, big.outputs["Color"], m._scaled(lin, 0.8), m._scaled(lin, 1.2))   # each scale its own shade
        geo = nt.nodes.new("ShaderNodeNewGeometry")
        sep = nt.nodes.new("ShaderNodeSeparateXYZ")
        m._link(nt, geo.outputs["Normal"], sep.inputs["Vector"])
        back = m._map_range(nt, sep.outputs["Z"], 0.0, 0.45, 0.2, 0.95)                # the back a shade darker
        tone = m._mix_color(nt, back, tone, m._scaled(lin, 0.5))
        shade = m._mix_color(nt, seam, m._scaled(lin, 0.28), tone)
        m._link(nt, shade, m._socket(bsdf, "base_color"))
        m._link(nt, m._map_range(nt, seam, 0.7, 0.36), m._socket(bsdf, "roughness"))
    else:
        tex = m._noise(nt, m._coords(nt, (12.0 / max(0.2, ref_scale),) * 3), 1.0, 5.0)
        fine = m._noise(nt, m._coords(nt, (90.0 / max(0.2, ref_scale),) * 3), 1.0, 3.0)
        m._bump(nt, bsdf, m._math(nt, "ADD", tex.outputs["Fac"], m._math(nt, "MULTIPLY", fine.outputs["Fac"], 0.5)),
                0.3, 0.004 * ref_scale)
        m._link(nt, m._mix_color(nt, tex.outputs["Fac"], m._scaled(lin, 0.8), m._scaled(lin, 1.15)), m._socket(bsdf, "base_color"))
    return mat


def _eye(colour, slit=True):
    """An eye in one material: the iris in its colour, darker at its rim, a slit (or round) pupil facing
    out sideways, a wet gloss. Drawn from where each point of the ball faces."""
    lin = m._linear(_rgb(colour))
    mat, nt, bsdf = m._new("creature_eyes", lin, 0.0, 0.06)
    m._set(bsdf, "coat", 1.0)
    geo = nt.nodes.new("ShaderNodeNewGeometry")
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    m._link(nt, geo.outputs["Normal"], sep.inputs["Vector"])
    ax = m._math(nt, "ABSOLUTE", sep.outputs["X"], 0.0)                       # 1 looking straight out sideways
    y, z = sep.outputs["Y"], sep.outputs["Z"]
    wide = m._math(nt, "ABSOLUTE", y, 0.0)
    tall = m._math(nt, "ABSOLUTE", z, 0.0)
    if slit:
        inside = m._math(nt, "MULTIPLY", m._map_range(nt, wide, 1.0, 0.0, 0.07, 0.13), m._map_range(nt, tall, 1.0, 0.0, 0.5, 0.62))
    else:
        inside = m._map_range(nt, m._math(nt, "ADD", wide, tall), 1.0, 0.0, 0.3, 0.4)
    pupil = m._math(nt, "MULTIPLY", inside, m._map_range(nt, ax, 0.0, 1.0, 0.5, 0.7))
    rim = m._map_range(nt, ax, 1.0, 0.0, 0.55, 0.95)                         # darker towards the lids
    iris = m._mix_color(nt, rim, lin, m._scaled(lin, 0.35))
    m._link(nt, m._mix_color(nt, pupil, iris, (0.01, 0.01, 0.01)), m._socket(bsdf, "base_color"))
    return mat


def _belly(mat, colour, ref_scale=1.0, plates=False):
    """The underside in the belly colour, blended in by how far each point faces down (a smooth line
    along the flanks); on a scaled creature wide plates run across it, a groove between each."""
    nt = mat.node_tree
    bsdf = next(n for n in nt.nodes if n.type == "BSDF_PRINCIPLED")
    sock = m._socket(bsdf, "base_color")
    current = sock.links[0].from_socket if sock.links else tuple(sock.default_value)[:3]
    geo = nt.nodes.new("ShaderNodeNewGeometry")
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    m._link(nt, geo.outputs["Normal"], sep.inputs["Vector"])
    fac = m._map_range(nt, sep.outputs["Z"], 1.0, 0.0, -0.75, -0.3)
    lin = m._linear(_rgb(colour))
    belly = lin
    if plates:
        tc = nt.nodes.new("ShaderNodeTexCoord")
        pos = nt.nodes.new("ShaderNodeSeparateXYZ")
        m._link(nt, tc.outputs["Object"], pos.inputs["Vector"])
        wave = m._math(nt, "SINE", m._math(nt, "MULTIPLY", pos.outputs["Y"], 2 * math.pi / (0.11 * ref_scale * 4)), 0.0)
        groove = m._map_range(nt, m._math(nt, "ABSOLUTE", wave, 0.0), 0.0, 1.0, 0.0, 0.18)   # 0 in a groove
        belly = m._mix_color(nt, groove, m._scaled(lin, 0.45), lin)
    mixed = m._mix_color(nt, fac, current, belly)
    m._link(nt, mixed, sock)


def paint(parts, look):
    col = look["colours"]
    fin = look["finish"]
    ref = 1.0
    body = (parts.get("body") or [None])[0]
    if body is not None:
        lo, hi = h.bounds([body])
        ref = max(0.2, max(hi - lo) / 4)
    for name, objs in parts.items():
        for obj in objs:
            if name == "body":
                mat = _surface(look, col["main"], "creature_skin", ref)
                if col["belly"] != col["main"] and fin not in STATUE and fin not in PIECES:
                    _belly(mat, col["belly"], ref, plates=fin == "scales")
                m.assign(obj, mat)
            elif name == "eyes":
                if fin in STATUE:
                    m.assign(obj, _surface(look, col["main"], "creature_eyes", ref))
                elif look.get("glow") or fin in PIECES:
                    m.assign(obj, m.screen(_rgb(col["eyes"]), glow=4.0 if fin in PIECES else 2.0, name="creature_eyes"))
                else:
                    m.assign(obj, _eye(col["eyes"], slit=look["plan"] != "blob"))
            elif name in ("horns", "teeth"):
                c = col["accent"] if name == "horns" else "#ece4cf"
                if fin in STATUE:
                    m.assign(obj, _surface(look, col["main"], f"creature_{name}", ref))
                else:
                    mat, nt, bsdf = m._new(f"creature_{name}", m._linear(_rgb(c)), 0.0, 0.42)
                    m.assign(obj, mat)
            elif name == "mouth":
                mat, nt, bsdf = m._new("creature_mouth", m._linear((0.55, 0.16, 0.18)), 0.0, 0.3)
                m.assign(obj, mat)
            elif name == "wings":
                if fin in STATUE:
                    m.assign(obj, _surface(look, col["main"], "creature_wings", ref))
                else:
                    m.assign(obj, _surface({**look, "finish": "skin"}, col["membrane"], "creature_wings", ref))
            elif name == "plinth":
                m.assign(obj, m.stone((0.42, 0.4, 0.37), roughness=0.85, name="plinth"))
            elif name == "dark":      # a nose, lips, the inside of an ear
                mat, nt, bsdf = m._new("creature_dark", m._linear((0.03, 0.026, 0.024)), 0.0, 0.32)
                m.assign(obj, mat)
            elif name == "frame":
                m.assign(obj, _frame_metal(_rgb(col["belly"]), "creature_frame", ref))
            elif name == "accent":
                m.assign(obj, _armour(_rgb(col["accent"]), "creature_accent", ref))
            elif name == "core":
                m.assign(obj, m.screen(_rgb(col["accent"] if fin == "rock" else col["eyes"]), glow=5.0, name="creature_core"))
            else:
                m.assign(obj, _surface(look, col["main"], f"creature_{name}", ref))
