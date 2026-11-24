"""Buildings built whole from a building sheet's layout (OBJECTS_PLAN.md, Stage 1), as
`from bpy_lib import building as b`.

modelgen\\tools\\building.py turns a cleaned building sheet into a layout: for each part (walls,
windows, doors, roof, trim, features and the landmarks) a list of simple pieces in metres. This
module turns those pieces into meshes. Every piece is a closed solid of its own and openings are
built, never cut: a wall is a grid of cells with the window holes left empty, and its reveals are the
faces round each hole. Pieces that meet are pushed into each other a little (EMBED) instead of
sharing a face, so welding the part's vertices never makes an edge with more than two faces.

The pieces ("k" is the kind; every piece has a "slot", the surface kind its material fills):

    rings   polygons of (x, y, z) stacked and skinned: a roof over any plan, a bay window's body
            (a slab's and a prism's ends may be mitred: "m0"/"m1", how far they run on per metre out)
    slab    a wall face split into cells: "f" its frame (origin, u along the wall, n outward),
            "us"/"zs" the cell edges, "cells" one string per row (bottom up) with a slot code per
            cell ("." empty, "o" an opening: its sides take the reveal slot), "din"/"dout" how far
            the slab reaches inward and outward of the frame's line
    box     "c" centre, "s" size, optional "rot" (degrees XYZ) or "m" (a 3x3 matrix, row by row)
    prism   a polygon "pts" of (u, z) in a frame "f", reaching from depth "d0" to "d1" along its n
    ring    a frame round an opening: "outer" and "inner" polygons with the same point count
    lathe   a (radius, z) profile turned round a vertical axis at "c"; "closed" for a ring section;
            optional "m" turns the whole solid (a windmill's shaft)
    stack   a roof or plinth from rectangles stacked up: "rings" of (width, depth, z), centre "c",
            turned "rot" degrees about Z; the last ring may be a line (a ridge) or a point

The mesh maths is plain Python and runs outside Blender too (the tests check every piece is a
closed solid); only part() and the slot materials need Blender.
"""

import json
import math
import os

EMBED = 0.002          # pieces that meet are pushed this far into each other
SLOT_COLOURS = {
    "wall": (0.70, 0.62, 0.55), "plinth": (0.50, 0.50, 0.50), "trim": (0.85, 0.83, 0.78),
    "reveal": (0.80, 0.78, 0.74), "frame": (0.92, 0.92, 0.90), "glass": (0.08, 0.10, 0.12),
    "glass_lit": (0.95, 0.80, 0.50), "door": (0.20, 0.32, 0.22), "roof": (0.25, 0.25, 0.28),
    "metal": (0.20, 0.20, 0.22), "timber": (0.30, 0.22, 0.16), "dome": (0.45, 0.55, 0.50),
    "sign": (0.12, 0.20, 0.30), "awning": (0.55, 0.12, 0.10), "shutter": (0.20, 0.35, 0.28),
    "spandrel": (0.20, 0.25, 0.28), "stone": (0.60, 0.58, 0.54), "deck": (0.40, 0.40, 0.40),
    "glass_lattice": (0.10, 0.09, 0.08), "glass_bars": (0.09, 0.11, 0.13),
}
SLOT_CODES = {"w": "wall", "p": "plinth", "t": "trim", "s": "stone", "g": "glass", "m": "metal",
              "r": "roof", "b": "timber", "d": "dome", "x": "spandrel", "n": "sign"}

REPORT = {"parts": {}}   # what each part's build made, for the assembly's path_report.json


# --- a mesh in plain Python ---------------------------------------------------------------

class Mesh:
    """Vertices, faces (lists of vertex indices) and each face's slot. Pieces are added one by
    one; inside a piece equal points are one vertex, between pieces they never are."""

    def __init__(self):
        self.verts, self.faces, self.slots = [], [], []
        self.pieces = 0

    def piece(self):
        return _Piece(self)

    def triangles(self):
        return sum(len(f) - 2 for f in self.faces)

    def extend(self, other):
        base = len(self.verts)
        self.verts += other.verts
        self.faces += [[i + base for i in f] for f in other.faces]
        self.slots += other.slots
        self.pieces += other.pieces


class _Piece:
    def __init__(self, mesh):
        self.mesh, self.keys = mesh, {}
        mesh.pieces += 1

    def v(self, p):
        key = (round(p[0], 6), round(p[1], 6), round(p[2], 6))
        i = self.keys.get(key)
        if i is None:
            i = len(self.mesh.verts)
            self.mesh.verts.append((float(p[0]), float(p[1]), float(p[2])))
            self.keys[key] = i
        return i

    def face(self, pts, slot):
        idx = []
        for p in pts:
            i = self.v(p)
            if not idx or idx[-1] != i:
                idx.append(i)
        while len(idx) > 1 and idx[0] == idx[-1]:
            idx.pop()
        if len(set(idx)) >= 3:
            self.mesh.faces.append(idx)
            self.mesh.slots.append(slot)


def _frame(f):
    """A piece's frame: origin (x, y, z), u (along the wall) and n (outward), both level."""
    o = f.get("o", (0.0, 0.0, 0.0))
    u = f.get("u", (1.0, 0.0))
    n = f.get("n", (0.0, -1.0))
    return (float(o[0]), float(o[1]), float(o[2] if len(o) > 2 else 0.0)), (float(u[0]), float(u[1])), \
        (float(n[0]), float(n[1]))


def _at(fr, u, d, z):
    o, uu, nn = fr
    return (o[0] + u * uu[0] + d * nn[0], o[1] + u * uu[1] + d * nn[1], o[2] + z)


def _matrix(it):
    if "m" in it:
        m = [float(v) for v in it["m"]]
        return (m[0:3], m[3:6], m[6:9])
    rot = it.get("rot")
    if not rot:
        return None
    if isinstance(rot, (int, float)):
        rot = (0.0, 0.0, rot)
    ax, ay, az = (math.radians(float(a)) for a in rot)
    cx, sx, cy, sy, cz, sz = math.cos(ax), math.sin(ax), math.cos(ay), math.sin(ay), math.cos(az), math.sin(az)
    # Blender's XYZ Euler: Rz @ Ry @ Rx
    return ((cz * cy, cz * sy * sx - sz * cx, cz * sy * cx + sz * sx),
            (sz * cy, sz * sy * sx + cz * cx, sz * sy * cx - cz * sx),
            (-sy, cy * sx, cy * cx))


def _turn(m, p):
    if m is None:
        return p
    return (m[0][0] * p[0] + m[0][1] * p[1] + m[0][2] * p[2],
            m[1][0] * p[0] + m[1][1] * p[1] + m[1][2] * p[2],
            m[2][0] * p[0] + m[2][1] * p[1] + m[2][2] * p[2])


# --- the pieces ---------------------------------------------------------------------------

def add_slab(mesh, it):
    """A wall face of cells. A cell is solid when its code is a slot letter; the faces are the
    solid cells' fronts and backs and a side wherever a solid cell meets an empty one."""
    fr = _frame(it["f"])
    us, zs = [float(v) for v in it["us"]], [float(v) for v in it["zs"]]
    rows = [list(r) for r in it["cells"]]
    din, dout = float(it.get("din", 0.3)), float(it.get("dout", 0.0))
    reveal = it.get("reveal", "reveal")
    nu, nz = len(us) - 1, len(zs) - 1
    if len(rows) != nz or any(len(r) != nu for r in rows):
        raise ValueError("a slab needs one row of cells per z band and one cell per u band")
    _fix_pinches(rows)
    pc = mesh.piece()

    def code(i, j):
        if 0 <= i < nu and 0 <= j < nz:
            return rows[j][i]
        return "."

    def solid(c):
        return c not in (".", "o")

    def slot_of(c):
        return SLOT_CODES.get(c, it.get("slot", "wall"))

    m0, m1 = float(it.get("m0", 0.0)), float(it.get("m1", 0.0))

    def P(i, d, j):
        """The point at u break i, depth d, z break j; the end breaks are mitred (m0, m1: how far the
        end runs on per metre outward), so a slab meets another at an angle along their bisector."""
        u = us[i]
        if i == 0:
            u -= m0 * d
        elif i == nu:
            u += m1 * d
        return _at(fr, u, d, zs[j])

    for j in range(nz):
        for i in range(nu):
            c = rows[j][i]
            if not solid(c):
                continue
            s = slot_of(c)
            pc.face([P(i, dout, j), P(i + 1, dout, j), P(i + 1, dout, j + 1), P(i, dout, j + 1)], s)
            pc.face([P(i, -din, j), P(i, -din, j + 1), P(i + 1, -din, j + 1), P(i + 1, -din, j)], it.get("back", s))
            for di, dj, edge in ((-1, 0, "l"), (1, 0, "r"), (0, -1, "b"), (0, 1, "t")):
                other = code(i + di, j + dj)
                if solid(other):
                    continue
                side = reveal if other == "o" else s
                if edge == "l":
                    q = [(i, j), (i, j + 1)]
                elif edge == "r":
                    q = [(i + 1, j + 1), (i + 1, j)]
                elif edge == "b":
                    q = [(i + 1, j), (i, j)]
                else:
                    q = [(i, j + 1), (i + 1, j + 1)]
                pc.face([P(q[0][0], dout, q[0][1]), P(q[0][0], -din, q[0][1]),
                         P(q[1][0], -din, q[1][1]), P(q[1][0], dout, q[1][1])], side)


def _fix_pinches(rows):
    """Two solid cells that touch only at a corner would share one edge between four faces: fill
    one of the two empty cells of such a pair (never an opening when it can be helped)."""
    def solid(c):
        return c not in (".", "o")
    changed = True
    while changed:
        changed = False
        for j in range(len(rows) - 1):
            for i in range(len(rows[0]) - 1):
                a, b, c, d = rows[j][i], rows[j][i + 1], rows[j + 1][i], rows[j + 1][i + 1]
                if solid(a) and solid(d) and not solid(b) and not solid(c):
                    if b != "o":
                        rows[j][i + 1] = a
                    else:
                        rows[j + 1][i] = a
                    changed = True
                elif solid(b) and solid(c) and not solid(a) and not solid(d):
                    if a != "o":
                        rows[j][i] = b
                    else:
                        rows[j + 1][i + 1] = b
                    changed = True


def add_box(mesh, it):
    cx, cy, cz = (float(v) for v in it["c"])
    sx, sy, sz = (float(v) / 2 for v in it["s"])
    m = _matrix(it)
    corners = [(-sx, -sy, -sz), (sx, -sy, -sz), (sx, sy, -sz), (-sx, sy, -sz),
               (-sx, -sy, sz), (sx, -sy, sz), (sx, sy, sz), (-sx, sy, sz)]
    pts = []
    for p in corners:
        q = _turn(m, p)
        pts.append((cx + q[0], cy + q[1], cz + q[2]))
    pc = mesh.piece()
    slot = it.get("slot", "wall")
    for f in ((0, 3, 2, 1), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)):
        pc.face([pts[i] for i in f], slot)


def _clean_polygon(pts):
    out = []
    for p in pts:
        p = (float(p[0]), float(p[1]))
        if not out or abs(out[-1][0] - p[0]) > 1e-7 or abs(out[-1][1] - p[1]) > 1e-7:
            out.append(p)
    if len(out) > 1 and abs(out[0][0] - out[-1][0]) < 1e-7 and abs(out[0][1] - out[-1][1]) < 1e-7:
        out.pop()
    return out


def add_prism(mesh, it):
    fr = _frame(it["f"])
    pts = _clean_polygon(it["pts"])
    if len(pts) < 3:
        return
    d0, d1 = float(it["d0"]), float(it["d1"])
    m0, m1 = float(it.get("m0", 0.0)), float(it.get("m1", 0.0))   # mitred ends: run on m per metre of u
    slot = it.get("slot", "wall")
    side = it.get("side_slot", slot)
    pc = mesh.piece()

    def A(u, z):
        return _at(fr, u, d0 - m0 * u, z)

    def B(u, z):
        return _at(fr, u, d1 + m1 * u, z)
    pc.face([B(u, z) for u, z in pts], slot)
    pc.face([A(u, z) for u, z in reversed(pts)], it.get("back_slot", slot))
    n = len(pts)
    for k in range(n):
        (ua, za), (ub, zb) = pts[k], pts[(k + 1) % n]
        pc.face([A(ua, za), A(ub, zb), B(ub, zb), B(ua, za)], side)


def add_ring(mesh, it):
    fr = _frame(it["f"])
    outer, inner = [tuple(p) for p in it["outer"]], [tuple(p) for p in it["inner"]]
    if len(outer) != len(inner) or len(outer) < 3:
        raise ValueError("a ring needs an outer and an inner outline with the same point count")
    d0, d1 = float(it["d0"]), float(it["d1"])
    slot = it.get("slot", "frame")
    pc = mesh.piece()
    n = len(outer)
    for k in range(n):
        a, b = k, (k + 1) % n
        pc.face([_at(fr, outer[a][0], d1, outer[a][1]), _at(fr, outer[b][0], d1, outer[b][1]),
                 _at(fr, inner[b][0], d1, inner[b][1]), _at(fr, inner[a][0], d1, inner[a][1])], slot)
        pc.face([_at(fr, outer[b][0], d0, outer[b][1]), _at(fr, outer[a][0], d0, outer[a][1]),
                 _at(fr, inner[a][0], d0, inner[a][1]), _at(fr, inner[b][0], d0, inner[b][1])], slot)
        pc.face([_at(fr, outer[a][0], d0, outer[a][1]), _at(fr, outer[b][0], d0, outer[b][1]),
                 _at(fr, outer[b][0], d1, outer[b][1]), _at(fr, outer[a][0], d1, outer[a][1])], slot)
        pc.face([_at(fr, inner[b][0], d0, inner[b][1]), _at(fr, inner[a][0], d0, inner[a][1]),
                 _at(fr, inner[a][0], d1, inner[a][1]), _at(fr, inner[b][0], d1, inner[b][1])],
                it.get("inner_slot", slot))


def add_lathe(mesh, it):
    """A profile of (radius, z) turned round Z at c. Open profiles are closed onto the axis."""
    cx, cy = float(it["c"][0]), float(it["c"][1])
    z0 = float(it.get("z0", 0.0))
    seg = max(3, int(it.get("seg", 16)))
    start = math.radians(float(it.get("start", 0.0)))
    m = _matrix(it)
    prof = [(max(0.0, float(r)), float(z)) for r, z in it["prof"]]
    closed = bool(it.get("closed"))
    if not closed:
        if prof[0][0] > 1e-7:
            prof.insert(0, (0.0, prof[0][1]))
        if prof[-1][0] > 1e-7:
            prof.append((0.0, prof[-1][1]))
    slot = it.get("slot", "wall")
    slots = it.get("slots")  # one per profile segment, when the segments differ
    pc = mesh.piece()

    def point(r, z, k):
        a = start + 2 * math.pi * k / seg
        p = _turn(m, (r * math.cos(a), r * math.sin(a), z))
        return (cx + p[0], cy + p[1], z0 + p[2])

    n = len(prof)
    links = n if closed else n - 1
    for s in range(links):
        (ra, za), (rb, zb) = prof[s], prof[(s + 1) % n]
        sl = slots[s] if slots and s < len(slots) else slot
        for k in range(seg):
            pc.face([point(ra, za, k), point(rb, zb, k), point(rb, zb, k + 1), point(ra, za, k + 1)], sl)


def add_stack(mesh, it):
    """Rectangles (width, depth, z) stacked bottom up and skinned; the bottom ring is capped flat,
    the top one too unless it is a line or a point."""
    cx, cy = float(it["c"][0]), float(it["c"][1])
    turn = math.radians(float(it.get("rot", 0.0)))
    c, s = math.cos(turn), math.sin(turn)
    slot = it.get("slot", "roof")
    rings = []
    for w, d, z in it["rings"]:
        hw, hd = max(0.0, float(w)) / 2, max(0.0, float(d)) / 2
        ring = []
        for px, py in ((-hw, -hd), (hw, -hd), (hw, hd), (-hw, hd)):
            ring.append((cx + px * c - py * s, cy + px * s + py * c, float(z)))
        rings.append(ring)
    slots = it.get("slots")
    pc = mesh.piece()
    pc.face(list(reversed(rings[0])), it.get("bottom_slot", slot))
    for k in range(len(rings) - 1):
        a, b = rings[k], rings[k + 1]
        sl = slots[k] if slots and k < len(slots) else slot
        for q in range(4):
            pc.face([a[q], a[(q + 1) % 4], b[(q + 1) % 4], b[q]], sl)
    pc.face(rings[-1], it.get("top_slot", slot))


def add_rings(mesh, it):
    """Polygons (each a list of (x, y, z), all with the same count) stacked and skinned, the bottom
    capped, the top too unless it has shrunk to a line or a point (a ridge). Points may repeat
    within a ring, so a hip roof's corners can all run to the ends of its ridge."""
    rings = [[tuple(float(v) for v in p) for p in ring] for ring in it["rings"]]
    n = len(rings[0])
    if any(len(r) != n for r in rings) or n < 3:
        raise ValueError("every ring needs the same number of points, three or more")
    slot = it.get("slot", "roof")
    slots = it.get("slots")
    pc = mesh.piece()
    pc.face(list(reversed(rings[0])), it.get("bottom_slot", slot))
    for k in range(len(rings) - 1):
        a, b = rings[k], rings[k + 1]
        sl = slots[k] if slots and k < len(slots) else slot
        for q in range(n):
            pc.face([a[q], a[(q + 1) % n], b[(q + 1) % n], b[q]], sl)
    pc.face(rings[-1], it.get("top_slot", slot))


ADDERS = {"slab": add_slab, "box": add_box, "prism": add_prism, "ring": add_ring, "lathe": add_lathe,
          "stack": add_stack, "rings": add_rings}


def geometry(items):
    """The mesh of a part's pieces (plain Python)."""
    mesh = Mesh()
    for it in items:
        ADDERS[it["k"]](mesh, it)
    return mesh


def open_edges(mesh, weld=1e-6):
    """Edges that do not have exactly two faces once equal points are welded, as Blender's
    merge-by-distance and ModelGen's watertight gate see them. Returns how many."""
    q = 1.0 / max(weld, 1e-9)
    key = [(round(x * q), round(y * q), round(z * q)) for x, y, z in mesh.verts]
    counts = {}
    for f in mesh.faces:
        ids = [key[i] for i in f]
        ids = [k for i, k in enumerate(ids) if k != ids[i - 1]]
        for a, b in zip(ids, ids[1:] + ids[:1]):
            e = (a, b) if a < b else (b, a)
            counts[e] = counts.get(e, 0) + 1
    return sum(1 for n in counts.values() if n != 2)


def bounds(mesh):
    if not mesh.verts:
        return None
    xs, ys, zs = zip(*mesh.verts)
    return (min(xs), min(ys), min(zs)), (max(xs), max(ys), max(zs))


# --- Blender ------------------------------------------------------------------------------

def _slot(name):
    """The placeholder material of a slot, tagged so materials.assign_slot can fill it."""
    import bpy
    key = f"slot_{name}"
    mat = bpy.data.materials.get(key)
    if mat is None:
        mat = bpy.data.materials.new(key)
        mat.use_nodes = True
        colour = SLOT_COLOURS.get(name, (0.6, 0.6, 0.6))
        bsdf = next(n for n in mat.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
        bsdf.inputs["Base Color"].default_value = (*colour, 1.0)
        mat.diffuse_color = (*colour, 1.0)
        mat["mg_slot"] = name
    return mat


def to_object(mesh, name):
    """A Blender object of the mesh, one material slot per surface kind, never bevelled."""
    import bmesh
    import bpy
    from . import helpers as h
    names = sorted(set(mesh.slots))
    index = {n: i for i, n in enumerate(names)}
    bm = bmesh.new()
    verts = [bm.verts.new(p) for p in mesh.verts]
    for f, s in zip(mesh.faces, mesh.slots):
        try:
            face = bm.faces.new([verts[i] for i in f])
        except ValueError:  # the same face twice in one piece cannot happen; skip it rather than fail
            continue
        face.material_index = index[s]
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    for n in names:
        me.materials.append(_slot(n))
    obj = bpy.data.objects.new(name, me)
    bpy.context.scene.collection.objects.link(obj)
    obj[h.NO_BEVEL_KEY] = 1
    return obj


def part(name, items):
    """Build one part of the building in Blender from its pieces, and note what it made."""
    mesh = geometry(items)
    REPORT["parts"][name] = {"pieces": mesh.pieces, "triangles": mesh.triangles(), "open_edges": open_edges(mesh)}
    return to_object(mesh, name)


def write_report(folder, facts):
    """path_report.json beside the assembly: what the layout built (facts) and what each part's
    build made in Blender."""
    out = dict(facts)
    out["built"] = REPORT["parts"]
    with open(os.path.join(folder, "path_report.json"), "w", encoding="utf-8") as f:
        json.dump(out, f, indent=1)
