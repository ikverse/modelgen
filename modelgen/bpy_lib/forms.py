"""Shape helpers the sheet paths share (OBJECTS_PLAN.md, Stage 0), used as `from bpy_lib import forms`.

Each one builds a form that cannot tear or leave holes, from plain numbers, without booleans:

    forms.loft_stations(stations)   a body through cross-sections that all have the same point count
                                    (a tank's hull, a boiler front, a boat, a seat)
    forms.lathe(profile)            a turned solid from a (radius, z) profile, closed on its axis
                                    (a dome, a spire, a column, a lighthouse)
    forms.tube(points, radius)      a round tube along a line, with mitred joints that keep the
                                    tube's thickness at every bend (a bicycle frame, a railing)
    forms.tile_grid(...)            a wall face split into piers, bays and floors: where each window
                                    or door tile sits, for a facade built tile by tile
    forms.drop_onto(objs, ground)   each object lowered or raised so it stands on the ground under it
    forms.copies(obj, placements)   copies that share one mesh (a wood of trees, a row of lamps)

The point maths (sections, rings, tiles) is plain Python and works outside Blender too; only the
functions that make objects need Blender.
"""

import math

# --- plain maths (no Blender) ---------------------------------------------------------------


def _sub(a, b):
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def _add(a, b):
    return (a[0] + b[0], a[1] + b[1], a[2] + b[2])


def _mul(a, s):
    return (a[0] * s, a[1] * s, a[2] * s)


def _dot(a, b):
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _cross(a, b):
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def _norm(a):
    length = math.sqrt(_dot(a, a))
    return _mul(a, 1.0 / length) if length > 1e-12 else (0.0, 0.0, 0.0)


def superellipse_ring(width, height, exponent=2.5, count=24, lift=0.0):
    """(u, v) points round a superellipse width x height, centred on (0, lift), counter-clockwise from
    the right. exponent 2 is an ellipse; higher is boxier (4 reads as a rounded box)."""
    count = max(4, int(count))
    n = max(0.5, float(exponent))
    out = []
    for i in range(count):
        t = 2 * math.pi * i / count
        c, s = math.cos(t), math.sin(t)
        out.append((width / 2 * math.copysign(abs(c) ** (2 / n), c),
                    lift + height / 2 * math.copysign(abs(s) ** (2 / n), s)))
    return out


def station_sections(stations, count=24, axis="y"):
    """The loft sections for stations along an axis: each station {"at", "width", "height",
    "exponent" (2.5), "lift" (0: the section's centre height)}, at least two, in order. Every
    section has `count` points, so the skin between them cannot tear."""
    if len(stations) < 2:
        raise ValueError("a loft needs at least two stations")
    sections = []
    for st in stations:
        ring = superellipse_ring(max(1e-4, float(st["width"])), max(1e-4, float(st["height"])),
                                 st.get("exponent", 2.5), count, float(st.get("lift", 0.0)))
        at = float(st["at"])
        if axis == "y":
            sections.append([(u, at, v) for u, v in ring])
        elif axis == "x":
            sections.append([(at, -u, v) for u, v in ring])
        elif axis == "z":
            sections.append([(u, v, at) for u, v in ring])
        else:
            raise ValueError("axis is x, y or z")
    return sections


def close_profile(profile):
    """A lathe profile of (radius, z) points closed onto the axis at both ends, so it turns into a
    closed solid."""
    pts = [(max(0.0, float(r)), float(z)) for r, z in profile]
    if not pts:
        raise ValueError("a lathe profile needs points")
    if pts[0][0] > 1e-9:
        pts.insert(0, (0.0, pts[0][1]))
    if pts[-1][0] > 1e-9:
        pts.append((0.0, pts[-1][1]))
    return pts


def dome_profile(radius, rise=None, kind="round", steps=12, base=0.0):
    """(radius, z) points of a dome from its rim up: "round" (a half sphere when rise equals the
    radius), "pointed" (two arcs meeting at a point) or "onion" (swelling past the rim, then a
    point). Feed it to lathe()."""
    rise = float(rise if rise is not None else radius)
    out = []
    for i in range(steps + 1):
        t = i / steps
        if kind == "round":
            a = t * math.pi / 2
            out.append((radius * math.cos(a), base + rise * math.sin(a)))
        elif kind == "pointed":
            a = t * math.pi / 2
            out.append((radius * (1 - math.sin(a)) ** 0.85, base + rise * (1 - math.cos(a)) ** 0.6))
        elif kind == "onion":
            swell = 1.0 + 0.28 * math.sin(math.pi * min(1.0, t * 1.6))
            out.append((radius * swell * (1 - t) ** 1.3, base + rise * t))
        else:
            raise ValueError("dome kind is round, pointed or onion")
    out[-1] = (0.0, out[-1][1])
    return out


def _first_normal(t):
    other = (0.0, 0.0, 1.0) if abs(t[2]) < 0.9 else (1.0, 0.0, 0.0)
    return _norm(_cross(t, other))


def tube_rings(points, radius, sides=8):
    """The rings of a round tube along a polyline: one ring of `sides` points at each point, each
    turned with the line (parallel transport, so the tube does not twist), and at a bend stretched
    along the bend so the tube keeps its thickness through the joint (a mitre)."""
    pts = [tuple(float(v) for v in p) for p in points]
    pts = [p for i, p in enumerate(pts) if i == 0 or _dot(_sub(p, pts[i - 1]), _sub(p, pts[i - 1])) > 1e-14]
    if len(pts) < 2:
        raise ValueError("a tube needs two different points")
    dirs = [_norm(_sub(b, a)) for a, b in zip(pts, pts[1:])]
    rings, normal = [], None
    for i, p in enumerate(pts):
        before = dirs[i - 1] if i > 0 else None
        after = dirs[i] if i < len(dirs) else None
        tangent = _norm(_add(before, after)) if before and after else (after or before)
        if tangent == (0.0, 0.0, 0.0):  # the line turns straight back: use the incoming direction
            tangent = before
        if normal is None:
            normal = _first_normal(tangent)
        else:  # carry the last normal over onto this ring's plane
            normal = _norm(_sub(normal, _mul(tangent, _dot(normal, tangent))))
            if normal == (0.0, 0.0, 0.0):
                normal = _first_normal(tangent)
        side = _cross(tangent, normal)
        stretch, bend = 1.0, None
        if before and after:
            cos_half = max(0.2, _dot(tangent, after))
            stretch = 1.0 / cos_half
            bend = _norm(_sub(after, before))
            bend = _norm(_sub(bend, _mul(tangent, _dot(bend, tangent))))
        ring = []
        for k in range(sides):
            a = 2 * math.pi * k / sides
            off = _add(_mul(normal, radius * math.cos(a)), _mul(side, radius * math.sin(a)))
            if bend and bend != (0.0, 0.0, 0.0):
                off = _add(off, _mul(bend, _dot(off, bend) * (stretch - 1.0)))
            ring.append(_add(p, off))
        rings.append(ring)
    return rings


def tile_grid(length, floors, bays, pier=0.6, corner=None, base=0.0):
    """A wall face split into tiles: corner piers at both ends, then `bays` equal bays across, and
    one row per floor. length: the wall's length (m); floors: each floor's height, bottom up; pier:
    the least wall between two bays (only checked); corner: each corner pier's width (pier by
    default); base: the bottom floor's height above the ground. Returns tiles {"bay", "floor", "u0",
    "u1", "z0", "z1"}: u along the wall from its left end as seen from outside, z up. Raises
    ValueError when the bays leave no wall between them."""
    corner = pier if corner is None else float(corner)
    bays = int(bays)
    inner = float(length) - 2 * corner
    if bays < 1 or inner <= 0:
        raise ValueError("the wall is too short for its corner piers and one bay")
    width = inner / bays
    out, z = [], float(base)
    for f, h in enumerate(floors):
        for b in range(bays):
            u0 = corner + b * width
            out.append({"bay": b, "floor": f, "u0": round(u0, 6), "u1": round(u0 + width, 6),
                        "z0": round(z, 6), "z1": round(z + float(h), 6)})
        z += float(h)
    return out


def ground_under(footprint, height_at):
    """The lowest ground height under a footprint (its (x, y) points): an object set there stands on
    the ground everywhere and sinks into it a little where the ground rises."""
    return min(float(height_at(x, y)) for x, y in footprint)


# --- objects (Blender) ----------------------------------------------------------------------


def loft_stations(stations, count=24, axis="y", name="loft"):
    """A closed body through superellipse stations (station_sections), capped at both ends."""
    from . import helpers as h
    return h.loft(station_sections(stations, count, axis), closed=True, cap=True, name=name)


def lathe(profile, segments=32, name="lathe"):
    """A closed turned solid from a (radius, z) profile; the profile is closed onto the axis first."""
    from . import helpers as h
    return h.revolve(close_profile(profile), segments=segments, name=name)


def tube(points, radius, sides=8, caps=True, name="tube"):
    """A round tube along a polyline of (x, y, z) points, mitred at every bend, closed at both ends."""
    import bmesh
    import bpy
    rings = tube_rings(points, radius, sides)
    bm = bmesh.new()
    loops = [[bm.verts.new(p) for p in ring] for ring in rings]
    for a, b in zip(loops, loops[1:]):
        for k in range(sides):
            bm.faces.new((a[k], a[(k + 1) % sides], b[(k + 1) % sides], b[k]))
    if caps:
        bm.faces.new(list(reversed(loops[0])))
        bm.faces.new(loops[-1])
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    obj = bpy.data.objects.new(name, me)
    bpy.context.scene.collection.objects.link(obj)
    return obj


def drop_onto(objs, height_at, samples=3):
    """Move each object up or down so its lowest point stands on the ground under it (height_at(x,
    y) gives the ground's height), sampling its footprint on a samples x samples grid."""
    from . import helpers as h
    if not isinstance(objs, (list, tuple)):
        objs = [objs]
    for obj in objs:
        lo, hi = h.bounds([obj])
        n = max(2, int(samples))
        foot = [(lo.x + (hi.x - lo.x) * i / (n - 1), lo.y + (hi.y - lo.y) * j / (n - 1))
                for i in range(n) for j in range(n)]
        obj.location.z += ground_under(foot, height_at) - lo.z
    return objs


def copies(obj, placements):
    """Copies of obj that share its mesh, one per placement {"at": (x, y, z), "rotation_deg": turn
    about Z (or (x, y, z) degrees), "scale": s}. Returns the copies; obj itself stays where it is."""
    import bpy
    out = []
    for p in placements:
        copy = obj.copy()  # shares obj.data: one mesh for every copy
        for coll in obj.users_collection or [bpy.context.scene.collection]:
            coll.objects.link(copy)
        copy.location = tuple(p.get("at") or (0.0, 0.0, 0.0))
        turn = p.get("rotation_deg") or 0.0
        turn = turn if isinstance(turn, (list, tuple)) else (0.0, 0.0, turn)
        copy.rotation_euler = tuple(math.radians(float(v)) for v in turn)
        s = p.get("scale") or 1.0
        copy.scale = tuple(s) if isinstance(s, (list, tuple)) else (s, s, s)
        out.append(copy)
    return out
