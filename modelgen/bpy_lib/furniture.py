"""The furniture path's Blender side (OBJECTS_PLAN.md, Stage 5), used as `from bpy_lib import furniture as kit`.

The wooden pieces (boards, legs, aprons, slats, fronts, pulls) are bpy_lib.prop's pieces. This module
adds the upholstery, the "soft" piece: a closed box of quads whose grid is denser at its rounded
edges, shaped by a chain of plain maps so it cannot tear:

    rounded   every edge rounded by r (a box with a radius, not a bevel)
    swell     the faces bulge out by a few centimetres in their middle (a filled cushion)
    tufts     buttons pulled into one face on a diamond grid, with the pleats running between them
    top       the top edge rises toward the middle (a camel back) by `rise`
    roll      the top of an arm rolls outward over its side (a scroll arm)
    lean      the whole piece leans back by `lean` degrees about its bottom edge (a sofa's back)

and, made through the same maps so they sit exactly on the cushion: buttons in the tufts, piping
along the top and bottom edges, and a show-wood rail along the top ridge.
"""

import math

import bmesh
import bpy
from mathutils import Matrix, Vector

from . import helpers as h
from . import prop
from .prop import assemble, build_part, paint  # noqa: F401  (the scripts call kit.build_part, kit.assemble, kit.paint)

AXIS = {"x": 0, "y": 1, "z": 2}


def _coords(half, r, step, lines=()):
    """Grid positions across one axis: dense at both rounded edges, about `step` apart between, and
    through every given line (the buttons' rows and columns, so each button has a vertex)."""
    r = min(r, half * 0.98)
    edge = [-half, -half + r * 0.3, -half + r, half - r, half - r * 0.3, half]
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
        self.lines = dict(p.get("lines") or {})
        self.segments = []
        if self.tufts:
            a = AXIS[self.tufts["face"][-1]]
            o = [i for i in range(3) if i != a]
            for k, ax in enumerate(o):  # grid lines through every button, so each pulls a vertex to its depth
                self.lines.setdefault("xyz"[ax], sorted({round(pt[k], 4) for pt in self.tufts["points"]}))
            pts = [tuple(v) for v in self.tufts["points"]]
            du, dv = self.tufts.get("pitch", (0.12, 0.12))
            reach = math.hypot(du / 2, dv / 2) * 1.08
            if self.tufts.get("pleats", True):
                for i, a in enumerate(pts):
                    for b in pts[i + 1:]:
                        if math.hypot(a[0] - b[0], a[1] - b[1]) <= reach and abs(a[1] - b[1]) > 1e-4:
                            self.segments.append((a, b))

    def rounded(self, p):
        inner = [max(-(hh - self.r), min(hh - self.r, v)) for v, hh in zip(p, self.h)]
        d = Vector([v - i for v, i in zip(p, inner)])
        if d.length > 1e-12:
            return Vector(inner) + d.normalized() * self.r
        return Vector(p)

    def _face_uv(self, q, axis):
        others = [i for i in range(3) if i != axis]
        return q[others[0]], q[others[1]]

    def __call__(self, p, pull=1.0):
        q = self.rounded(p)
        hx, hy, hz = self.h
        # swell: each face bulges outward in its middle
        for a, amount in enumerate(self.swell):
            if not amount:
                continue
            o = [i for i in range(3) if i != a]
            u = max(-1.0, min(1.0, q[o[0]] / self.h[o[0]]))
            v = max(-1.0, min(1.0, q[o[1]] / self.h[o[1]]))
            near = max(0.0, abs(q[a]) / self.h[a]) ** 3
            q[a] += math.copysign(amount, q[a]) * (1 - u * u) * (1 - v * v) * near
        # tufts: buttons pulled in on one face, pleats between them
        if self.tufts:
            face = self.tufts["face"]
            a = AXIS[face[-1]]
            sign = -1.0 if face.startswith("-") else 1.0
            w = max(0.0, sign * q[a] / self.h[a]) ** 6
            if w > 1e-4:
                o = [i for i in range(3) if i != a]
                u, v = q[o[0]], q[o[1]]
                depth, sigma = self.tufts["depth"], self.tufts["radius"]
                pin = 0.0
                for tu, tv in self.tufts["points"]:
                    d2 = (u - tu) ** 2 + (v - tv) ** 2
                    if d2 < (4 * sigma) ** 2:
                        pin = max(pin, math.exp(-d2 / (2 * sigma * sigma)))
                pleat = 0.0
                ps = sigma * 0.32
                for (au, av), (bu, bv) in self.segments:
                    ex, ey = bu - au, bv - av
                    ll = ex * ex + ey * ey
                    t = max(0.0, min(1.0, ((u - au) * ex + (v - av) * ey) / ll))
                    d2 = (u - au - t * ex) ** 2 + (v - av - t * ey) ** 2
                    if d2 < (4 * ps) ** 2:
                        pleat = max(pleat, math.exp(-d2 / (2 * ps * ps)) * 0.45)
                q[a] -= sign * depth * w * max(pin * pull, pleat)
        # the top edge rises toward the middle
        if self.top:
            rise = self.top["rise"]
            u = max(-1.0, min(1.0, q[0] / hx))
            k = (1 - u * u) ** 1.5 if self.top.get("kind", "camel") == "camel" else math.cos(u * math.pi / 2)
            up = (q[2] + hz) / (2 * hz)
            q[2] += rise * k * up
        # an arm's top rolls outward over its side
        if self.roll:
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
    """The box's surface as quads on a lattice, each vertex mapped through the shape."""
    lines = shape.lines
    xs, ys, zs = (_coords(hh, shape.r, st, lines.get(ax, ())) for hh, st, ax in zip(shape.h, steps, "xyz"))
    nx, ny, nz = len(xs) - 1, len(ys) - 1, len(zs) - 1
    bm = bmesh.new()
    verts = {}

    def v(i, j, k):
        key = (i, j, k)
        if key not in verts:
            verts[key] = bm.verts.new(shape((xs[i], ys[j], zs[k])))
        return verts[key]

    for i in (0, nx):
        for j in range(ny):
            for k in range(nz):
                bm.faces.new((v(i, j, k), v(i, j + 1, k), v(i, j + 1, k + 1), v(i, j, k + 1)))
    for j in (0, ny):
        for i in range(nx):
            for k in range(nz):
                bm.faces.new((v(i, j, k), v(i + 1, j, k), v(i + 1, j, k + 1), v(i, j, k + 1)))
    for k in (0, nz):
        for i in range(nx):
            for j in range(ny):
                bm.faces.new((v(i, j, k), v(i + 1, j, k), v(i + 1, j + 1, k), v(i, j + 1, k)))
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
        path = [(side * hx, y, z_out + (hz - z_out) * i / 6) for i in range(6)]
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
