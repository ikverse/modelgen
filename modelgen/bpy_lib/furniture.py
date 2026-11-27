"""The furniture path's Blender side (OBJECTS_PLAN.md, Stage 5), used as `from bpy_lib import furniture as kit`.

The wooden pieces (boards, legs, aprons, slats, fronts, pulls) are bpy_lib.prop's pieces. This module
adds the upholstery, the "soft" piece: a closed box of quads whose grid is denser at its rounded
edges, shaped by a chain of plain maps so it cannot tear:

    rounded   every edge rounded by r (a box with a radius, not a bevel)
    swell     the faces bulge out by a few centimetres in their middle (a filled cushion)
    tufts     buttons pulled into one face on a diamond grid, with the pleats running between them
    top       the top edge rises toward the middle (a camel back) by `rise`
    roll      the top of an arm rolls outward over its side (a scroll arm): with a `radius`, round a
              circle standing out from the side by that radius
    lean      the whole piece leans back by `lean` degrees about its bottom edge (a sofa's back)

and, made through the same maps so they sit exactly on the cushion: buttons in the tufts, piping
along the top and bottom edges, and a show-wood rail along the top ridge.
"""

import math
import random

import bmesh
import bpy
from mathutils import Matrix, Vector

from . import helpers as h
from . import materials as m
from . import prop
from .prop import build_part, paint  # noqa: F401  (the scripts call kit.build_part, kit.assemble, kit.paint)

AXIS = {"x": 0, "y": 1, "z": 2}


def _coords(half, r, step, lines=(), fine=True):
    """Grid positions across one axis: dense at both rounded edges, about `step` apart between, and
    through every given line (the buttons' rows and columns, so each button has a vertex)."""
    r = min(r, half * 0.98)
    edge = [-half, -half + r * 0.3, -half + r, half - r, half - r * 0.3, half] if fine else         [-half, -half + r * 0.55, half - r * 0.55, half]  # a coarser rounding, for a piece seen from afar
    inner = [v for v in lines if -half + r + 0.004 < v < half - r - 0.004]
    if inner:
        out = sorted(set(edge) | set(inner))
    else:
        out = set(edge)
        span = 2 * (half - r)
        n = max(1, int(round(span / max(step, 1e-4))))
        for i in range(1, n):
            out.add(-half + r + span * i / n)
        out = sorted(out)
    clean = [out[0]]
    for v in out[1:]:
        if v - clean[-1] > 0.003 or v == out[-1]:
            clean.append(v)
    return clean


class _Shape:
    """The chain of maps from a point on the plain box (centred on 0) to the cushion's surface."""

    def __init__(self, p):
        self.h = [s / 2 for s in p["size"]]
        self.c = Vector(p["centre"])
        self.r = min(p.get("r", 0.02), min(self.h) * 0.98)
        self.swell = p.get("swell") or [0.0, 0.0, 0.0]
        self.tufts = p.get("tufts")
        self.top = p.get("top")
        self.roll = p.get("roll")
        self.lean = math.radians(p.get("lean", 0.0))
        self.fine = bool(p.get("fine", True))
        self.pillow = p.get("pillow")
        self.creases = []
        if self.pillow:
            rng = random.Random(self.pillow.get("seed", 0))
            for _ in range(4):
                a = rng.uniform(0, math.pi)
                self.creases.append((math.cos(a), math.sin(a), 2 * math.pi / rng.uniform(0.18, 0.4), rng.uniform(0, 6.28)))
        self.wrinkle = p.get("wrinkle")
        self.drape = p.get("drape")
        self.waves = []
        if self.wrinkle:  # a handful of soft folds, each a wave in its own direction, from the piece's seed
            rng = random.Random(self.wrinkle.get("seed", 0))
            for _ in range(int(self.wrinkle.get("count", 6))):
                a = rng.uniform(0, math.pi)
                length = rng.uniform(0.25, 0.7) * self.wrinkle.get("length", 1.0)
                self.waves.append((math.cos(a), math.sin(a), 2 * math.pi / length, rng.uniform(0, 6.28), rng.uniform(0.4, 1.0)))
        self.lines = dict(p.get("lines") or {})
        self.segments = []  # (a, b, kind): a fold between two buttons, or a tail running out from an edge button
        self.reach = 0.0
        if self.tufts:
            a = AXIS[self.tufts["face"][-1]]
            o = [i for i in range(3) if i != a]
            pts = [tuple(v) for v in self.tufts["points"]]
            du, dv = self.tufts.get("pitch", (0.12, 0.12))
            rows = sorted({round(v, 4) for _, v in pts})
            if len(rows) > 1:  # the rows as they were laid out, which may not be exactly the pitch apart
                dv = (rows[-1] - rows[0]) / (len(rows) - 1)
            # how far a pillow reaches from its fold: from a diamond's edge to its middle
            self.reach = (du / 2 * dv) / math.hypot(du / 2, dv)
            near = math.hypot(du / 2, dv) * 1.08
            for n, p0 in enumerate(pts):
                for p1 in pts[n + 1:]:
                    if math.hypot(p0[0] - p1[0], p0[1] - p1[1]) <= near and abs(p0[1] - p1[1]) > 1e-4:
                        self.segments.append((p0, p1, "fold"))
            lo_v, hi_v = min(v for _, v in pts), max(v for _, v in pts)
            lim = self.h[o[1]] - self.r
            for u, v in pts:  # the folds that run on from the first and last rows toward the edges
                if abs(v - hi_v) < 1e-4:
                    self.segments.append(((u, v), (u, min(lim, v + dv * 0.9)), "tail"))
                if abs(v - lo_v) < 1e-4:
                    self.segments.append(((u, v), (u, max(-lim, v - dv * 0.9)), "tail"))
            # grid lines an eighth of a button apart across and a quarter of a row apart up: through every
            # button, along every fold (a fold crosses the grid corner to corner) and four across each pillow
            u0 = min(u for u, _ in pts)
            nu = int(round((max(u for u, _ in pts) - u0) / (du / 8)))
            us = [round(u0 + (k - 2) * du / 8, 5) for k in range(nu + 5)]
            nv = int(round((rows[-1] - rows[0]) / (dv / 4))) if len(rows) > 1 else 0
            vs = [round(rows[0] + (k - 4) * dv / 4, 5) for k in range(nv + 9)]
            self.lines["xyz"[o[0]]] = us
            self.lines["xyz"[o[1]]] = vs
            self.du, self.dv = du, dv

    def tuft_depth(self, u, v):
        """How deep the cover is pulled at (u, v) of the buttoned face: 1 at a button, most of that
        along the folds between buttons, rising over each pillow to stand proud of the plain face
        (a negative depth, as far as the tufts' `puff`) in the middle of its diamond."""
        best = 0.0
        reach = self.reach
        puff = self.tufts.get("puff", 0.0) / max(self.tufts["depth"], 1e-6)
        nearest = reach
        for (au, av), (bu, bv), kind in self.segments:
            ex, ey = bu - au, bv - av
            ll = ex * ex + ey * ey
            if ll < 1e-12:
                continue
            t = max(0.0, min(1.0, ((u - au) * ex + (v - av) * ey) / ll))
            d = math.hypot(u - au - t * ex, v - av - t * ey)
            if d >= reach:
                continue
            nearest = min(nearest, d if kind == "fold" else reach - (reach - d) * (1 - t))
            fold = self.tufts.get("fold", 0.86)  # how deep a fold runs, against its buttons' own depth
            along = fold + (1 - fold) * abs(2 * t - 1) ** 1.5 if kind == "fold" else                 min(0.7, fold) * (1 - t) ** 0.8
            pillow = math.sin(math.pi / 2 * d / reach) ** 0.7
            best = max(best, along * (1 - pillow))
        return best - puff * math.sin(math.pi / 2 * nearest / reach)

    def on_fold(self, u, v):
        """Whether (u, v) lies on a fold between two buttons (or on a button)."""
        for (au, av), (bu, bv), kind in self.segments:
            if kind != "fold":
                continue
            ex, ey = bu - au, bv - av
            t = max(0.0, min(1.0, ((u - au) * ex + (v - av) * ey) / (ex * ex + ey * ey)))
            if math.hypot(u - au - t * ex, v - av - t * ey) < 2e-4:
                return True
        return False

    def rounded(self, p):
        inner = [max(-(hh - self.r), min(hh - self.r, v)) for v, hh in zip(p, self.h)]
        d = Vector([v - i for v, i in zip(p, inner)])
        if d.length > 1e-12:
            return Vector(inner) + d.normalized() * self.r
        return Vector(p)

    def _face_uv(self, q, axis):
        others = [i for i in range(3) if i != axis]
        return q[others[0]], q[others[1]]

    def _pillow(self, p):
        """A pillow from the plain box: across its thin axis it is full in the middle and thins to a
        seam at its edges (fuller low down, where its filling settles); its corners run out into soft
        points and its sides draw in between them; a few shallow creases cross its faces."""
        pw = self.pillow
        t = AXIS[pw.get("thin", "y")]
        a, b = [i for i in range(3) if i != t]
        u = max(-1.0, min(1.0, p[a] / self.h[a]))
        v = max(-1.0, min(1.0, p[b] / self.h[b]))
        full = ((1 - abs(u) ** 2.6) * (1 - abs(v) ** 2.6)) ** 0.55
        full *= 1 + pw.get("sag", 0.12) * -v * (1 - u * u)
        seam = pw.get("seam", 0.006)
        q = Vector(p)
        side = p[t] / self.h[t]
        crease = sum(math.sin(k * (p[a] * cx + p[b] * cy) + ph) for cx, cy, k, ph in self.creases) / 2.0
        q[t] = side * (seam + (self.h[t] - seam) * full) + math.copysign(pw.get("crease", 0.004), side) * crease * full
        corner = (abs(u) * abs(v)) ** 5
        pinch = pw.get("pinch", 0.03)
        q[a] += math.copysign(pinch, u) * (corner - 0.45 * abs(u) ** 6 * (1 - v * v))
        q[b] += math.copysign(pinch, v) * (corner - 0.45 * abs(v) ** 6 * (1 - u * u))
        return q

    def __call__(self, p, pull=1.0):
        q = self._pillow(p) if self.pillow else self.rounded(p)
        hx, hy, hz = self.h
        # swell: each face bulges outward in its middle
        for a, amount in enumerate(self.swell):
            if not amount:
                continue
            if self.tufts and a == AXIS[self.tufts["face"][-1]] and \
                    (q[a] > 0) == self.tufts["face"].startswith("-"):
                continue  # the side away from the buttons stays flat
            o = [i for i in range(3) if i != a]
            u = max(-1.0, min(1.0, q[o[0]] / self.h[o[0]]))
            v = max(-1.0, min(1.0, q[o[1]] / self.h[o[1]]))
            near = max(0.0, abs(q[a]) / self.h[a]) ** 3
            q[a] += math.copysign(amount, q[a]) * (1 - u * u) * (1 - v * v) * near
        # tufts: buttons pulled in on one face, a fold from each to its neighbours, a pillow in each diamond
        if self.tufts:
            face = self.tufts["face"]
            a = AXIS[face[-1]]
            sign = -1.0 if face.startswith("-") else 1.0
            w = max(0.0, sign * q[a] / self.h[a]) ** 6
            if w > 1e-4:
                o = [i for i in range(3) if i != a]
                q[a] -= sign * self.tufts["depth"] * w * self.tuft_depth(q[o[0]], q[o[1]])
        # soft folds across a cover: its top face rises and falls
        if self.wrinkle:
            up = max(0.0, q[2] / hz) ** 2
            if up > 1e-4:
                total = sum(w * math.sin(k * (q[0] * cx + q[1] * cy) + ph) for cx, cy, k, ph, w in self.waves)
                q[2] += self.wrinkle["height"] * up * total / max(1.0, len(self.waves) ** 0.5)
        # a cover hanging over the edges of what it lies on: past the edge it bends down round it
        if self.drape:
            zb = -hz
            for axis, key, signs in ((0, "x", (-1.0, 1.0)), (1, "y_foot", (-1.0,))):
                edge = self.drape.get(key)
                if edge is None:
                    continue
                for sg in signs:
                    over = sg * q[axis] - edge
                    if over > 0:
                        t = min(1.0, over / 0.07)
                        ang = math.pi / 2 * t * t * (3 - 2 * t)
                        rise = q[2] - zb
                        q[axis] = sg * (edge + over * math.cos(ang) + rise * math.sin(ang))
                        q[2] = zb - over * math.sin(ang) + rise * math.cos(ang)
        # the top edge rises toward the middle
        if self.top:
            rise = self.top["rise"]
            u = max(-1.0, min(1.0, q[0] / hx))
            k = (1 - u * u) ** 1.5 if self.top.get("kind", "camel") == "camel" else math.cos(u * math.pi / 2)
            up = (q[2] + hz) / (2 * hz)
            q[2] += rise * k * up
        # an arm's top rolls outward over its side
        if self.roll and self.roll.get("radius"):
            # a scroll: the top of the outer face is wrapped round a circle that stands out from the
            # side by its radius, its top level with the arm's top, so the arm reads as a roll over a
            # straight side. The strip beside the outer face follows it, less the further in it is.
            side, R = self.roll["side"], self.roll["radius"]
            d = side * q[0] - (hx - self.r)
            zb = hz - 2 * R
            if d > 0 and q[2] > zb:
                w = min(1.0, d / self.r)
                phi = -math.pi / 2 + math.pi * min(1.0, (q[2] - zb) / (2 * R))
                q[0] += w * (side * (hx + R * math.cos(phi)) - q[0])
                q[2] += w * (hz - R + R * math.sin(phi) - q[2])
        elif self.roll:
            side = self.roll["side"]
            t = max(0.0, (q[2] + hz) / (2 * hz) - 0.45) / 0.55
            outer = max(0.0, (side * q[0] / hx + 1) / 2)
            q[0] += side * self.roll["amount"] * t ** 2.2 * (0.35 + 0.65 * outer)
            q[2] += self.roll["amount"] * 0.35 * t ** 3
        # the whole piece leans back about its bottom edge
        if self.lean:
            q[1] += (q[2] + hz) * math.tan(self.lean)
        return q + self.c


def _grid_box(shape, steps):
    """The box's surface on a lattice, each vertex mapped through the shape. Faces are quads, except
    on a buttoned face: there each cell is split along its deeper diagonal, so every fold is a real
    edge of the mesh and stays a sharp crease."""
    lines = shape.lines
    fine = [shape.fine] * 3
    if shape.tufts:  # across a buttoned cushion's thickness a coarser rounding will do: its long edges carry
        fine[AXIS[shape.tufts["face"][-1]]] = False  # every one of the buttoned face's grid lines
    xs, ys, zs = (_coords(hh, shape.r, st, lines.get(ax, ()), fn) for hh, st, ax, fn in zip(shape.h, steps, "xyz", fine))
    grid = (xs, ys, zs)
    nx, ny, nz = len(xs) - 1, len(ys) - 1, len(zs) - 1
    bm = bmesh.new()
    verts = {}
    folds = []  # the vertices that lie on a fold: a button or the run between two buttons
    tuft_axis = tuft_index = None
    if shape.tufts:
        tuft_axis = AXIS[shape.tufts["face"][-1]]
        tuft_index = 0 if shape.tufts["face"].startswith("-") else (nx, ny, nz)[tuft_axis]
        o = [i for i in range(3) if i != tuft_axis]

    def v(key):
        if key not in verts:
            i, j, k = key
            verts[key] = bm.verts.new(shape((xs[i], ys[j], zs[k])))
        return verts[key]

    rear_index = None
    if shape.tufts and shape.fine:
        rear_index = (nx, ny, nz)[tuft_axis] - tuft_index
        n0, n1 = (nx, ny, nz)[o[0]], (nx, ny, nz)[o[1]]
        if n0 < 6 or n1 < 6:
            rear_index = None

    def rear_key(a, b):
        key = [0, 0, 0]
        key[tuft_axis], key[o[0]], key[o[1]] = rear_index, a, b
        return tuple(key)

    def face(keys, axis):
        if rear_index is not None and axis == tuft_axis and keys[0][axis] == rear_index:
            a = min(key[o[0]] for key in keys)
            b = min(key[o[1]] for key in keys)
            if 2 <= a <= n0 - 3 and 2 <= b <= n1 - 3:
                return  # inside the flat middle of the back: one face, made below
        if axis == tuft_axis and keys[0][axis] == tuft_index:
            uv = [(grid[o[0]][key[o[0]]], grid[o[1]][key[o[1]]]) for key in keys]
            d = [shape.tuft_depth(*c) for c in uv]
            folds.extend(v(key) for key, c in zip(keys, uv) if shape.on_fold(*c))
            if max(d) > 1e-4 or min(d) < -1e-4:
                if d[0] + d[2] >= d[1] + d[3]:
                    bm.faces.new((v(keys[0]), v(keys[1]), v(keys[2])))
                    bm.faces.new((v(keys[0]), v(keys[2]), v(keys[3])))
                else:
                    bm.faces.new((v(keys[0]), v(keys[1]), v(keys[3])))
                    bm.faces.new((v(keys[1]), v(keys[2]), v(keys[3])))
                return
        bm.faces.new([v(key) for key in keys])

    for i in (0, nx):
        for j in range(ny):
            for k in range(nz):
                face(((i, j, k), (i, j + 1, k), (i, j + 1, k + 1), (i, j, k + 1)), 0)
    for j in (0, ny):
        for i in range(nx):
            for k in range(nz):
                face(((i, j, k), (i + 1, j, k), (i + 1, j, k + 1), (i, j, k + 1)), 1)
    for k in (0, nz):
        for i in range(nx):
            for j in range(ny):
                face(((i, j, k), (i + 1, j, k), (i + 1, j + 1, k), (i, j + 1, k)), 2)
    if rear_index is not None and shape.tufts.get("rear") == "grid":
        # the middle of the back as a coarse, even grid: a back that rises to a camel top is not flat,
        # and one face across it is cut into long fans. Each cell takes the fine vertices on its rim.
        every = 8
        cols = sorted(set(range(2, n0 - 2, every)) | {n0 - 2})
        rows = sorted(set(range(2, n1 - 2, every)) | {n1 - 2})
        for a0, a1 in zip(cols, cols[1:]):
            for b0, b1 in zip(rows, rows[1:]):
                rim = [rear_key(a, b0) for a in (range(a0, a1 + 1) if b0 == 2 else (a0, a1))]
                rim += [rear_key(a1, b) for b in (range(b0 + 1, b1 + 1) if a1 == n0 - 2 else (b1,))]
                rim += [rear_key(a, b1) for a in (range(a1 - 1, a0 - 1, -1) if b1 == n1 - 2 else (a0,))]
                rim += [rear_key(a0, b) for b in (range(b1 - 1, b0, -1) if a0 == 2 else ())]
                bm.faces.new([v(key) for key in rim])
    elif rear_index is not None:  # the flat middle of the back as a single face
        ring = [rear_key(a, 2) for a in range(2, n0 - 1)] + [rear_key(n0 - 2, b) for b in range(3, n1 - 1)] + \
               [rear_key(a, n1 - 2) for a in range(n0 - 3, 1, -1)] + [rear_key(2, b) for b in range(n1 - 3, 2, -1)]
        bm.faces.new([v(key) for key in ring])
    if folds:
        layer = bm.loops.layers.color.new("mg_fold")
        marked = set(folds)
        for f in bm.faces:
            for loop in f.loops:
                loop[layer] = (1.0, 1.0, 1.0, 1.0) if loop.vert in marked else (0.0, 0.0, 0.0, 1.0)
    return prop.mesh_object(bm, "soft")


def _edge_loop(shape, z_sign, count=48):
    """Points round the box's top (z_sign 1) or bottom (-1) edge, at the middle of its rounding."""
    hx, hy, hz = shape.h
    r = shape.r
    pts = []
    corners = [(hx - r, hy - r, 0), (-(hx - r), hy - r, 90), (-(hx - r), -(hy - r), 180), ((hx - r), -(hy - r), 270)]
    per = max(2, count // 4)
    for cx, cy, a0 in corners:
        for i in range(per):
            a = math.radians(a0 + 90 * i / (per - 1))
            pts.append((cx + r * math.cos(a), cy + r * math.sin(a), z_sign * hz))
    return pts


def soft(p):
    """Upholstery: one closed cushion, its buttons, its piping and its show-wood ridge rail."""
    shape = _Shape(p)
    steps = p.get("step") or [0.05, 0.05, 0.05]
    if not isinstance(steps, (list, tuple)):
        steps = [steps] * 3
    obj = _grid_box(shape, steps)
    out = [obj]
    if p.get("slot"):
        prop.set_slot(obj, p["slot"])
    t = shape.tufts
    if t and t.get("button"):
        a = AXIS[t["face"][-1]]
        sign = -1.0 if t["face"].startswith("-") else 1.0
        o = [i for i in range(3) if i != a]
        br = t["button"]
        for tu, tv in t["points"]:
            q = [0.0, 0.0, 0.0]
            q[a], q[o[0]], q[o[1]] = sign * shape.h[a], tu, tv
            at = shape(q)
            at[a] += sign * br * 0.4
            b = h.sphere(1.0, segments=6, rings=3, name="button")
            prop.bake(b)
            scale = [br, br, br]
            scale[a] = br * 0.6
            b.data.transform(Matrix.Diagonal((*scale, 1.0)))
            b.data.transform(Matrix.Translation(at))
            prop.set_slot(b, t.get("button_slot", "button"))
            out.append(b)
    pipe = p.get("piping")
    if pipe:
        for z_sign in pipe.get("edges", (1, -1)):
            pts = [shape(q) for q in _edge_loop(shape, z_sign, pipe.get("count", 48))]
            pts.append(pts[0])
            tube = prop.forms.tube([tuple(v) for v in pts], pipe["radius"], sides=6, name="piping")
            prop.set_slot(tube, pipe.get("slot", p.get("slot")))
            out.append(tube)
    rail = p.get("face_rail")
    if rail:
        hx, hy, hz = shape.h
        r = shape.r
        y = -hy if rail.get("face", "-y") == "-y" else hy
        side = rail.get("outer", 1)
        n = rail.get("count", 20)
        z_out = -hz + rail.get("from", 0.0)
        z_in = -hz + rail.get("inner_from", 0.0)
        up = rail.get("side_count", 6)
        path = [(side * hx, y, z_out + (hz - z_out) * i / up) for i in range(up)]
        path += [(side * hx - side * 2 * hx * i / n, y, hz) for i in range(n + 1)]
        path += [(-side * hx, y, hz - (hz - z_in) * i / 6) for i in range(1, 7)]
        pts = [shape(q) for q in path]
        tube = prop.forms.tube([tuple(v) for v in pts], rail["radius"], sides=6, name="face_rail")
        prop.set_slot(tube, rail.get("slot", "wood"))
        out.append(tube)
    ridge = p.get("ridge")
    if ridge:
        hx, hy, hz = shape.h
        n = ridge.get("count", 24)
        y0 = ridge.get("y", 0.0)
        pts = []
        for i in range(n + 1):
            x = -hx * ridge.get("span", 0.98) + 2 * hx * ridge.get("span", 0.98) * i / n
            q = shape((x, y0, hz))
            pts.append((q[0], q[1], q[2] + ridge.get("lift", 0.0)))
        tube = prop.forms.tube(pts, ridge["radius"], sides=6, name="ridge")
        prop.set_slot(tube, ridge.get("slot", "wood"))
        out.append(tube)
    for o_ in out:
        o_["mg_own_slots"] = 1
    return out


prop.BUILDERS["soft"] = soft


def assemble(parts, layout, report_path=None):
    """prop.assemble, then the buttoned parts shaded so that each pillow is one round swell and each
    fold a hard crease: an edge stays sharp when both its ends lie on a fold (mg_fold, written when the
    cushion was built) or when it bends more than the layout's angle for that part (a board's corner)."""
    report = prop.assemble(parts, layout, report_path)
    for name, angle in (layout.get("smooth") or {}).items():
        obj = parts.get(name)
        if obj is None:
            continue
        me = obj.data
        if "custom_normal" in me.attributes:  # the weighted normals a finished part carries
            me.attributes.remove(me.attributes["custom_normal"])
        me.shade_smooth()
        if hasattr(me, "set_sharp_from_angle"):
            me.set_sharp_from_angle(angle=math.radians(angle))
        marks = me.color_attributes.get("mg_fold")
        if marks is None:
            continue
        on_fold = [False] * len(me.vertices)
        if marks.domain == "CORNER":
            for loop in me.loops:
                if marks.data[loop.index].color[0] > 0.5:
                    on_fold[loop.vertex_index] = True
        else:
            for vert in me.vertices:
                on_fold[vert.index] = marks.data[vert.index].color[0] > 0.5
        sharp = me.attributes.get("sharp_edge") or me.attributes.new("sharp_edge", "BOOLEAN", "EDGE")
        for edge in me.edges:
            a, b = edge.vertices
            if on_fold[a] and on_fold[b]:
                sharp.data[edge.index].value = True
    return report


# --- materials: what furniture is made of, with the texture a close look shows -----------------------

def _vec(nt, op, a, b=None, scale=None):
    node = nt.nodes.new("ShaderNodeVectorMath")
    node.operation = op
    for i, val in enumerate((a, b)):
        if val is None:
            continue
        if isinstance(val, tuple):
            node.inputs[i].default_value = val
        else:
            nt.links.new(val, node.inputs[i])
    if scale is not None:
        node.inputs["Scale"].default_value = scale
    return node.outputs[0]


def _mapped(nt, vector, scale):
    mp = nt.nodes.new("ShaderNodeMapping")
    mp.inputs["Scale"].default_value = scale
    nt.links.new(vector, mp.inputs["Vector"])
    return mp.outputs["Vector"]


def _object_coords(nt):
    return nt.nodes.new("ShaderNodeTexCoord").outputs["Object"]


def board_wood(spec):
    """Wood as boards show it: growth rings and fine fibres along the grain, open pores, and every
    board cut from its own part of the tree (each piece carries a number, mg_board, that moves the
    pattern and shifts its tone), so two boards side by side never match like one printed sheet.
    contrast: how dark the late wood is against the colour (rustic is stronger); pores: 0 to 1."""
    color = m._linear(tuple(spec.get("color") or (0.42, 0.26, 0.14)))
    contrast = float(spec.get("contrast", 0.55))
    rough = float(spec.get("roughness", 0.45))
    grain = float(spec.get("grain_scale", 16.0))
    axis = str(spec.get("axis", "X")).upper()
    mat, nt, bsdf = m._new("wood", color, 0.0, rough)
    board = nt.nodes.new("ShaderNodeAttribute")
    board.attribute_name = "mg_board"
    shifted = _vec(nt, "ADD", _object_coords(nt), _vec(nt, "SCALE", board.outputs["Color"], scale=7.3))
    stretch = {"X": (0.05, 1.0, 1.0), "Y": (1.0, 0.05, 1.0), "Z": (1.0, 1.0, 0.05)}[axis]
    vec = _mapped(nt, shifted, tuple(v * grain / m.RING_DENSITY for v in stretch))
    warp = m._noise(nt, vec, 1.3, 4.0, 0.6)
    warped = _vec(nt, "ADD", vec, _vec(nt, "SCALE", warp.outputs["Color"], scale=float(spec.get("figure", 0.4))))
    wave = nt.nodes.new("ShaderNodeTexWave")
    wave.wave_type = "BANDS"  # straight boards: plain-sawn lines along the grain, never a ring's bullseye
    wave.bands_direction = {"X": "Y", "Y": "X", "Z": "X"}[axis]
    wave.wave_profile = "SIN"  # soft early and late wood; a saw's hard edge reads as a joint between slats
    wave.inputs["Scale"].default_value = 1.0
    wave.inputs["Distortion"].default_value = float(spec.get("distortion", 3.5))
    wave.inputs["Detail"].default_value = 3.0
    nt.links.new(warped, wave.inputs["Vector"])
    fibres = m._noise(nt, _mapped(nt, shifted, tuple(v * grain * 30 for v in stretch)), 1.0, 3.0)
    fac = m._math(nt, "ADD", m._math(nt, "MULTIPLY", wave.outputs["Fac"], 0.3),
                  m._math(nt, "MULTIPLY", fibres.outputs["Fac"], 0.7))
    base = m._ramp(nt, fac, m._scaled(color, contrast), m._scaled(color, 1.08), 0.15, 0.85)
    # each board its own tone
    sep = nt.nodes.new("ShaderNodeSeparateColor") if hasattr(bpy.types, "ShaderNodeSeparateColor") else \
        nt.nodes.new("ShaderNodeSeparateRGB")
    nt.links.new(board.outputs["Color"], sep.inputs[0])
    tone = m._map_range(nt, sep.outputs[0], 0.86, 1.1)
    toned = _vec(nt, "SCALE", base, scale=1.0)
    nt.links.new(tone, toned.node.inputs["Scale"])
    # pores: short dark dashes along the grain
    pores = m._noise(nt, _mapped(nt, shifted, tuple((14.0 if v < 0.5 else 900.0) for v in stretch)), 1.0, 1.0)
    pore = m._map_range(nt, pores.outputs["Fac"], 0.0, 1.0, 0.62, 0.7)
    pore = m._math(nt, "MULTIPLY", pore, float(spec.get("pores", 0.5)))
    nt.links.new(m._mix_color(nt, pore, toned, m._scaled(color, contrast * 0.7)), m._socket(bsdf, "base_color"))
    nt.links.new(m._map_range(nt, fac, rough + 0.1, rough - 0.06), m._socket(bsdf, "roughness"))
    height = m._math(nt, "SUBTRACT", fac, m._math(nt, "MULTIPLY", pore, 1.5))
    m._bump(nt, bsdf, height, 0.12, 0.0006)
    return mat


def upholstery(spec):
    """An upholstery cloth. weave: "velvet" (a short pile: no threads, lighter where it turns away
    from the eye, brushed darker and lighter in patches), "wool" (a chunky two-thread weave), "linen"
    (a finer weave with slubs: uneven threads), "plain" (a smooth tight weave)."""
    color = m._linear(tuple(spec.get("color") or (0.3, 0.32, 0.36)))
    weave = spec.get("weave", "wool")
    rough = float(spec.get("roughness", 0.9))
    mat, nt, bsdf = m._new("upholstery", color, 0.0, rough)
    m._set(bsdf, "specular", 0.15)
    coords = _object_coords(nt)
    patches = m._noise(nt, _mapped(nt, coords, (9.0, 9.0, 9.0)), 1.0, 3.0, 0.6)
    if weave == "velvet":
        m._set(bsdf, "sheen", 0.45)
        tone = m._ramp(nt, patches.outputs["Fac"], m._scaled(color, 0.72), m._scaled(color, 1.12), 0.3, 0.7)
        facing = nt.nodes.new("ShaderNodeLayerWeight")
        facing.inputs["Blend"].default_value = 0.35
        pile = m._map_range(nt, facing.outputs["Facing"], 0.0, 0.4, 0.5, 1.0)
        nt.links.new(m._mix_color(nt, pile, tone, m._scaled(color, 1.45)), m._socket(bsdf, "base_color"))
        nap = m._noise(nt, _mapped(nt, coords, (700.0, 700.0, 700.0)), 1.0, 2.0)
        m._bump(nt, bsdf, m._math(nt, "ADD", nap.outputs["Fac"], m._math(nt, "MULTIPLY", patches.outputs["Fac"], 2.0)),
                0.2, 0.0005)
        return mat
    m._set(bsdf, "sheen", float(spec.get("sheen", 0.4)))
    # no regular thread lines: at a render's size they beat against the pixels. Wool is nubs (cells), linen
    # is slubs (uneven threads running both ways), a plain weave is a fine even grain.
    if weave == "wool":
        cells = nt.nodes.new("ShaderNodeTexVoronoi")
        cells.inputs["Scale"].default_value = 260.0
        nt.links.new(coords, cells.inputs["Vector"])
        fac = m._map_range(nt, cells.outputs["Distance"], 1.0, 0.0, 0.0, 0.6)
        strength, distance = 0.7, 0.0012
    elif weave == "linen":
        a = m._noise(nt, _mapped(nt, coords, (22.0, 420.0, 420.0)), 1.0, 2.0)
        b = m._noise(nt, _mapped(nt, coords, (420.0, 22.0, 22.0)), 1.0, 2.0)
        fac = m._math(nt, "MULTIPLY", m._math(nt, "ADD", a.outputs["Fac"], b.outputs["Fac"]), 0.5)
        strength, distance = 0.55, 0.0008
    else:
        fine = m._noise(nt, _mapped(nt, coords, (800.0, 800.0, 800.0)), 1.0, 2.0)
        fac = fine.outputs["Fac"]
        strength, distance = 0.2, 0.0004
    tone = m._ramp(nt, patches.outputs["Fac"], m._scaled(color, 0.84), m._scaled(color, 1.1), 0.3, 0.7)
    thread = m._ramp(nt, fac, m._scaled(color, 0.7), m._scaled(color, 1.12), 0.3, 0.75)
    nt.links.new(m._mix_color(nt, m._math(nt, "ADD", 0.5, 0.0), tone, thread), m._socket(bsdf, "base_color"))
    m._bump(nt, bsdf, fac, strength, distance)
    return mat


def aged_leather(spec):
    """Leather with its pebbled grain, lighter where it is rubbed and darker down in the tufts and folds."""
    color = tuple(spec.get("color") or (0.32, 0.18, 0.1))
    mat = m.leather(color=color, roughness=float(spec.get("roughness", 0.5)), grain_scale=240.0, name="leather")
    nt = mat.node_tree
    bsdf = next(n for n in nt.nodes if n.type == "BSDF_PRINCIPLED")
    base = m._socket(bsdf, "base_color")
    current = base.links[0].from_socket
    geo = nt.nodes.new("ShaderNodeNewGeometry")
    fold = m._map_range(nt, geo.outputs["Pointiness"], 1.0, 0.0, 0.44, 0.5)   # hollows only; flat faces read 0.5
    rub = m._map_range(nt, geo.outputs["Pointiness"], 0.0, 1.0, 0.5, 0.58)
    lin = m._linear(color)
    dark = m._mix_color(nt, fold, current, m._scaled(lin, 0.45))
    nt.links.new(m._mix_color(nt, m._math(nt, "MULTIPLY", rub, 0.5), dark, m._scaled(lin, 1.5)), base)
    return mat


def worn_metal(spec):
    """Brass or steel fittings that have been handled: polished, with duller, darker patches."""
    color = m._linear(tuple(spec.get("color") or (0.78, 0.6, 0.3)))
    rough = float(spec.get("roughness", 0.2))
    mat, nt, bsdf = m._new("worn_metal", color, 1.0, rough)
    coords = _object_coords(nt)
    wear = m._noise(nt, _mapped(nt, coords, (90.0, 90.0, 90.0)), 1.0, 4.0, 0.65)
    nt.links.new(m._ramp(nt, wear.outputs["Fac"], m._scaled(color, 0.6), color, 0.35, 0.65), m._socket(bsdf, "base_color"))
    nt.links.new(m._map_range(nt, wear.outputs["Fac"], rough + 0.28, rough, 0.35, 0.65), m._socket(bsdf, "roughness"))
    brush = m._noise(nt, _mapped(nt, coords, (30.0, 30.0, 1500.0)), 1.0, 1.0)
    m._bump(nt, bsdf, brush.outputs["Fac"], 0.08, 0.0002)
    return mat


prop.MATERIALS.update({"board_wood": board_wood, "upholstery": upholstery, "aged_leather": aged_leather,
                       "worn_metal": worn_metal})
