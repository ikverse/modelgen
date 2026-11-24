"""Street and park pieces for a scene (OBJECTS_PLAN.md, Stage 2), used as `from bpy_lib import street`:
benches, picnic tables, lamps, bins, bollards, signs, hydrants, a bus shelter, play pieces (swing,
slide, seesaw, climbing dome), a fountain, a well, a market stall, a monument; fences, hedges and
walls along lines; bridges where a route crosses a river.

Every piece is built at its real size from closed boxes, bars and turned shapes, its front toward
-Y and its base at Z = 0, with material slots the scene's materials fill. SIZES (plain Python) holds
each piece's real size range, for the cleaner and the checks.
"""

import json
import math

import numpy as np

# real sizes: default (w, d, h) m, the range its height must be in, its footprint radius for spacing,
# how far beside a route's edge it stands
SIZES = {
    "bench": {"size": (1.7, 0.62, 0.82), "h": (0.75, 0.9), "w": (1.5, 1.9), "radius": 0.9, "offset": 0.5},
    "picnic_table": {"size": (1.8, 1.6, 0.76), "h": (0.72, 0.78), "w": (1.6, 2.0), "radius": 1.2, "offset": 1.0},
    "lamp": {"size": (0.4, 0.4, 4.2), "h": (3.0, 5.0), "radius": 0.3, "offset": 0.4, "faces_route": True},
    "street_lamp": {"size": (0.4, 1.6, 8.5), "h": (8.0, 10.0), "radius": 0.3, "offset": 0.3},
    "bin": {"size": (0.5, 0.5, 0.95), "h": (0.6, 1.1), "radius": 0.3, "offset": 0.4},
    "bollard": {"size": (0.16, 0.16, 0.95), "h": (0.8, 1.0), "radius": 0.12, "offset": 0.3},
    "sign": {"size": (0.6, 0.1, 2.6), "h": (2.2, 3.0), "radius": 0.3, "offset": 0.4},
    "hydrant": {"size": (0.4, 0.3, 0.75), "h": (0.6, 0.85), "radius": 0.25, "offset": 0.3},
    "bus_shelter": {"size": (3.6, 1.6, 2.6), "h": (2.4, 2.9), "w": (3.0, 4.5), "radius": 2.0, "offset": 0.6},
    "swing": {"size": (3.4, 2.0, 2.4), "h": (2.2, 2.6), "w": (3.0, 3.8), "radius": 2.6},
    "slide": {"size": (1.2, 4.6, 2.4), "h": (2.0, 2.6), "radius": 2.6},
    "seesaw": {"size": (0.5, 3.4, 1.15), "h": (0.9, 1.4), "w": (3.0, 3.8), "radius": 1.9},
    "climbing_frame": {"size": (3.6, 3.6, 1.9), "h": (1.6, 2.4), "w": (3.0, 4.2), "radius": 2.3},
    "fountain": {"size": (5.0, 5.0, 2.2), "h": (1.5, 3.5), "w": (3.0, 8.0), "radius": 3.0},
    "well": {"size": (1.6, 1.6, 2.4), "h": (2.0, 2.8), "w": (1.2, 2.0), "radius": 1.2},
    "market_stall": {"size": (2.8, 1.8, 2.5), "h": (2.2, 2.7), "w": (2.4, 3.2), "radius": 1.8},
    "monument": {"size": (1.6, 1.6, 5.0), "h": (3.0, 8.0), "radius": 1.3},
}
LINE_KINDS = {
    "rail": {"height": 1.15, "post_every": 2.4, "what": "a post-and-rail fence"},
    "picket": {"height": 0.95, "post_every": 2.0, "what": "a white picket fence"},
    "railing": {"height": 1.2, "post_every": 2.0, "what": "a metal bow-top railing"},
    "hedge": {"height": 1.3, "what": "a clipped hedge"},
    "stone_wall": {"height": 1.1, "what": "a dry-stone wall"},
    "brick_wall": {"height": 1.2, "what": "a brick garden wall"},
}

SLOTS = ["wood", "metal", "steel", "concrete", "lamp", "glass", "play_frame", "play_accent", "play_blue", "rubber",
         "chain", "stone", "brick", "water", "canvas_a", "canvas_b", "sign", "hydrant", "hedge", "wood_grey",
         "paint_white"]


class Kit:
    """A bmesh with the street slots, and closed shapes added straight into it."""

    def __init__(self):
        import bmesh
        self.bm = bmesh.new()

    def m(self, slot):
        return SLOTS.index(slot)

    def box(self, centre, size, slot, turn_deg=0.0, tilt=None):
        """A closed box of size (w, d, h) at its centre, turned about Z (one box per place: a second
        box exactly where one already is would weld into it and leave open edges)."""
        key = tuple(round(float(v), 3) for v in tuple(centre) + tuple(size))
        seen = getattr(self, "seen", None)
        if seen is not None:
            if key in seen:
                return None
            seen.add(key)
        w, d, h = (v / 2 for v in size)
        a = math.radians(turn_deg)
        c, s = math.cos(a), math.sin(a)
        corners = []
        for z in (-h, h):
            for x, y in ((-w, -d), (w, -d), (w, d), (-w, d)):
                corners.append((centre[0] + x * c - y * s, centre[1] + x * s + y * c, centre[2] + z))
        return self._hexa(corners, slot)

    def _hexa(self, corners, slot):
        v = [self.bm.verts.new(p) for p in corners]
        mi = self.m(slot)
        for f in ((0, 3, 2, 1), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)):
            self.bm.faces.new([v[i] for i in f]).material_index = mi
        return v

    def bar(self, p0, p1, w, h, slot, up=(0.0, 0.0, 1.0)):
        """A closed bar of section w x h from p0 to p1 (h measured along `up` turned square to it)."""
        seen = getattr(self, "seen", None)
        if seen is not None:
            key = tuple(sorted((tuple(round(float(v), 3) for v in p0), tuple(round(float(v), 3) for v in p1))))
            if key in seen:
                return None
            seen.add(key)
        p0, p1 = np.asarray(p0, float), np.asarray(p1, float)
        t = p1 - p0
        t /= max(1e-9, np.linalg.norm(t))
        u = np.asarray(up, float)
        side = np.cross(t, u)
        if np.linalg.norm(side) < 1e-6:
            side = np.cross(t, np.array([1.0, 0.0, 0.0]))
        side /= np.linalg.norm(side)
        upv = np.cross(side, t)
        corners = []
        for p in (p0, p1):
            for a, b in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
                corners.append(tuple(p + side * a * w / 2 + upv * b * h / 2))
        order = [corners[i] for i in (0, 1, 2, 3, 4, 5, 6, 7)]
        v = [self.bm.verts.new(p) for p in order]
        mi = self.m(slot)
        for f in ((0, 3, 2, 1), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)):
            self.bm.faces.new([v[i] for i in f]).material_index = mi
        return v

    def rod(self, p0, p1, r, slot, sides=8):
        """A closed round rod (tube) from p0 to p1."""
        p0, p1 = np.asarray(p0, float), np.asarray(p1, float)
        t = p1 - p0
        t /= max(1e-9, np.linalg.norm(t))
        other = np.array([0.0, 0.0, 1.0]) if abs(t[2]) < 0.9 else np.array([1.0, 0.0, 0.0])
        a = np.cross(t, other)
        a /= np.linalg.norm(a)
        b = np.cross(t, a)
        rings = []
        for p in (p0, p1):
            rings.append([self.bm.verts.new(tuple(p + r * (math.cos(2 * math.pi * k / sides) * a +
                                                            math.sin(2 * math.pi * k / sides) * b)))
                          for k in range(sides)])
        mi = self.m(slot)
        for k in range(sides):
            self.bm.faces.new((rings[0][k], rings[0][(k + 1) % sides], rings[1][(k + 1) % sides],
                               rings[1][k])).material_index = mi
        self.bm.faces.new(list(reversed(rings[0]))).material_index = mi
        self.bm.faces.new(rings[1]).material_index = mi

    def path_rod(self, points, r, slot, sides=8):
        """A round rod along a polyline, one closed piece (bent tube, chute rail, hoop)."""
        from .nature import _add_tube
        pts = np.asarray(points, float)
        _add_tube(self.bm, pts, np.full(len(pts), r), sides, self.m(slot), None, tip=False)

    def lathe(self, profile, slot, segments=24, at=(0.0, 0.0, 0.0)):
        """A closed turned solid from (radius, z) points, bottom to top, closed on its axis."""
        prof = [(max(0.0, r), z) for r, z in profile]
        if prof[0][0] > 0:
            prof.insert(0, (0.0, prof[0][1]))
        if prof[-1][0] > 0:
            prof.append((0.0, prof[-1][1]))
        mi = self.m(slot)
        rings = []
        for r, z in prof:
            if r <= 1e-9:
                rings.append([self.bm.verts.new((at[0], at[1], at[2] + z))])
            else:
                rings.append([self.bm.verts.new((at[0] + r * math.cos(2 * math.pi * k / segments),
                                                 at[1] + r * math.sin(2 * math.pi * k / segments), at[2] + z))
                              for k in range(segments)])
        for a, b in zip(rings, rings[1:]):
            if len(a) == 1 and len(b) == 1:
                continue
            if len(a) == 1:
                for k in range(segments):
                    self.bm.faces.new((a[0], b[(k + 1) % segments], b[k])).material_index = mi
            elif len(b) == 1:
                for k in range(segments):
                    self.bm.faces.new((a[k], a[(k + 1) % segments], b[0])).material_index = mi
            else:
                for k in range(segments):
                    self.bm.faces.new((a[k], a[(k + 1) % segments], b[(k + 1) % segments], b[k])).material_index = mi

    def done(self, name, kind, size=None, smooth=False):
        from . import terrain
        co = np.array([v.co[:] for v in self.bm.verts])
        measured = [float(np.ptp(co[:, 0])), float(np.ptp(co[:, 1])), float(co[:, 2].max())]
        info = {"kind": kind, "size": [round(v, 3) for v in measured]}
        return terrain.to_object(self.bm, name, SLOTS, {"mg_piece": json.dumps(info), "mg_scene_piece": kind},
                                 smooth=smooth)


# --- the pieces -----------------------------------------------------------------------------

def bench(name, style="park"):
    """A park bench, 1.7 m: two cast-iron side frames, five timber slats on the seat at 0.45 m and
    three on the back, raked back about 15 degrees, arm rests."""
    k = Kit()
    W, seat = 1.7, 0.45
    for x in (-W / 2 + 0.1, W / 2 - 0.1):
        k.bar((x, -0.22, 0.0), (x, -0.2, seat - 0.02), 0.05, 0.05, "metal")    # front leg
        k.bar((x, 0.2, 0.0), (x, 0.24, seat - 0.02), 0.05, 0.05, "metal")      # back leg
        k.bar((x, -0.25, seat - 0.04), (x, 0.26, seat - 0.04), 0.05, 0.05, "metal")  # seat rail
        k.bar((x, 0.22, seat - 0.06), (x, 0.32, 0.84), 0.05, 0.05, "metal")    # back post
        k.bar((x, -0.24, 0.63), (x, 0.27, 0.63), 0.055, 0.04, "metal")         # arm rest
        k.bar((x, -0.22, seat - 0.02), (x, -0.23, 0.62), 0.04, 0.04, "metal")  # arm post
    for i in range(5):
        y = -0.21 + i * 0.105
        k.box((0.0, y, seat), (W, 0.085, 0.035), "wood")
    for i in range(3):
        t = 0.2 + i * 0.27
        y = 0.24 + (0.32 - 0.24) * t
        z = seat + 0.07 + (0.84 - seat - 0.07) * t
        k.bar((-W / 2 + 0.04, y, z), (W / 2 - 0.04, y, z), 0.09, 0.03, "wood", up=(0.0, -0.26, 0.97))
    return k.done(name, "bench")


def picnic_table(name):
    """A picnic table, 1.8 m: top at 0.76 m, two benches at 0.45 m, A-frame legs."""
    k = Kit()
    L = 1.8
    for i in range(5):
        k.box((0.0, -0.3 + i * 0.15, 0.745), (L, 0.14, 0.035), "wood")
    for y in (-0.6, 0.6):
        for i in range(2):
            k.box((0.0, y + (-0.08 + i * 0.16), 0.445), (L, 0.14, 0.035), "wood")
    for x in (-0.65, 0.65):
        k.bar((x, -0.78, 0.0), (x, 0.0, 0.73), 0.07, 0.04, "wood")
        k.bar((x, 0.78, 0.0), (x, 0.0, 0.73), 0.07, 0.04, "wood")
        k.box((x, 0.0, 0.41), (0.05, 1.58, 0.06), "wood")
        k.box((x, 0.0, 0.715), (0.06, 0.8, 0.05), "wood")
    return k.done(name, "picnic_table")


def lamp(name):
    """A park lamp, 4.2 m: a tapered post on a base, a lantern head with a glass and a cap."""
    k = Kit()
    k.lathe([(0.14, 0.0), (0.14, 0.35), (0.07, 0.42), (0.055, 3.6), (0.07, 3.62), (0.07, 3.68)], "metal", 12)
    k.lathe([(0.0, 3.68), (0.11, 3.7), (0.17, 4.05), (0.0, 4.05)], "lamp", 8)
    k.lathe([(0.0, 4.04), (0.22, 4.04), (0.2, 4.08), (0.0, 4.22)], "metal", 8)
    return k.done(name, "lamp")


def street_lamp(name):
    """A street lamp, 8.5 m: a tapered steel column and an arm reaching out over the road (-Y)."""
    k = Kit()
    k.lathe([(0.12, 0.0), (0.12, 0.5), (0.09, 0.55), (0.06, 8.3), (0.0, 8.35)], "steel", 10)
    k.path_rod([(0.0, 0.0, 8.1), (0.0, -0.4, 8.35), (0.0, -1.3, 8.4)], 0.04, "steel", 6)
    k.box((0.0, -1.45, 8.36), (0.28, 0.6, 0.1), "steel")
    k.box((0.0, -1.45, 8.3), (0.22, 0.5, 0.03), "lamp")
    return k.done(name, "street_lamp")


def bin_(name):
    """A litter bin, 0.95 m: a round steel body on a post with a domed lid."""
    k = Kit()
    k.lathe([(0.04, 0.0), (0.04, 0.35)], "metal", 8)
    k.lathe([(0.2, 0.32), (0.23, 0.36), (0.23, 0.86), (0.2, 0.88), (0.0, 0.88)], "metal", 16)
    k.lathe([(0.0, 0.87), (0.24, 0.87), (0.22, 0.91), (0.12, 0.95), (0.0, 0.96)], "metal", 16)
    return k.done(name, "bin")


def bollard(name):
    k = Kit()
    k.lathe([(0.08, 0.0), (0.08, 0.85), (0.07, 0.9), (0.0, 0.95)], "metal", 12)
    k.lathe([(0.085, 0.72), (0.085, 0.77), (0.0, 0.77)], "paint_white", 12)
    return k.done(name, "bollard")


def sign(name):
    k = Kit()
    k.lathe([(0.035, 0.0), (0.035, 2.55), (0.0, 2.56)], "steel", 8)
    k.box((0.0, -0.045, 2.25), (0.6, 0.02, 0.6), "sign")
    return k.done(name, "sign")


def hydrant(name):
    k = Kit()
    k.lathe([(0.14, 0.0), (0.14, 0.06), (0.1, 0.08), (0.1, 0.56), (0.12, 0.6), (0.06, 0.72), (0.0, 0.75)],
            "hydrant", 12)
    k.rod((-0.18, 0.0, 0.42), (0.18, 0.0, 0.42), 0.04, "hydrant")
    k.rod((0.0, -0.17, 0.45), (0.0, 0.0, 0.45), 0.05, "hydrant")
    return k.done(name, "hydrant")


def bus_shelter(name):
    """A bus shelter, 3.6 x 1.6 x 2.6 m: four posts, a glass back and ends, a flat roof, a bench."""
    k = Kit()
    W, D, H = 3.6, 1.5, 2.5
    for x in (-W / 2, W / 2):
        for y in (-D / 2 + 0.05, D / 2 - 0.05):
            k.box((x, y, H / 2), (0.08, 0.08, H), "steel")
    k.box((0.0, D / 2 - 0.05, H / 2 + 0.05), (W - 0.08, 0.02, H - 0.4), "glass")
    for x in (-W / 2, W / 2):
        k.box((x, 0.1, H / 2 + 0.05), (0.02, D - 0.4, H - 0.4), "glass")
    k.box((0.0, 0.0, H + 0.05), (W + 0.3, D + 0.3, 0.1), "steel")
    k.box((0.0, D / 2 - 0.3, 0.45), (2.0, 0.35, 0.04), "wood")
    for x in (-0.9, 0.9):
        k.box((x, D / 2 - 0.3, 0.215), (0.06, 0.3, 0.43), "steel")
    return k.done(name, "bus_shelter")


def swing(name):
    """A two-seat swing, beam 2.4 m up and 3.4 m long on splayed A-frame legs of 76 mm tube; flat
    rubber seats on chains, 0.45 m above the ground."""
    k = Kit()
    L, H, spread = 3.4, 2.4, 1.0
    r = 0.038
    for x in (-L / 2, L / 2):
        for y in (-spread, spread):
            k.rod((x * 1.04, y, -0.05), (x, 0.0, H), r, "play_frame", 10)
        k.rod((x * 1.02, -spread * 0.45, 1.25), (x * 1.02, spread * 0.45, 1.25), 0.025, "play_frame", 8)
    k.rod((-L / 2 - 0.08, 0.0, H), (L / 2 + 0.08, 0.0, H), r * 1.15, "play_frame", 10)
    for xs in (-0.75, 0.75):
        for dx in (-0.2, 0.2):
            k.rod((xs + dx, 0.0, H - 0.04), (xs + dx, 0.0, 0.5), 0.008, "chain", 4)
        k.box((xs, 0.0, 0.47), (0.46, 0.18, 0.04), "rubber")
        for dx in (-0.21, 0.21):
            k.box((xs + dx, 0.0, 0.5), (0.04, 0.05, 0.06), "chain")
    return k.done(name, "swing")


def slide(name):
    """A slide: a 1.5 m platform on four posts with a barrier, a ladder of rungs up its back, a
    0.5 m-wide chute with side walls running 3 m down to a level run-out 0.3 m up (toward -Y)."""
    k = Kit()
    P = 1.5
    for x in (-0.5, 0.5):
        for y in (0.6, 1.6):
            k.box((x, y, (P + 0.9) / 2), (0.09, 0.09, P + 0.9), "play_frame")
    k.box((0.0, 1.1, P), (1.08, 1.08, 0.05), "wood")
    for x in (-0.5, 0.5):
        k.box((x, 1.1, P + 0.45), (0.04, 1.0, 0.04), "play_frame")
        k.box((x, 1.1, P + 0.72), (0.05, 1.0, 0.05), "play_frame")
    k.box((0.0, 1.6, P + 0.5), (1.0, 0.03, 0.75), "play_blue")
    for x in (-0.25, 0.25):  # the ladder at the back
        k.bar((x, 2.4, -0.05), (x, 1.62, P + 0.02), 0.06, 0.06, "play_frame")
    for i in range(1, 6):
        t = i / 6
        k.rod((-0.25, 2.4 - 0.78 * t, P * t), (0.25, 2.4 - 0.78 * t, P * t), 0.018, "steel", 6)
    # the chute: a run down and out, its bed and two walls lofted together as closed pieces
    s = np.linspace(0, 1, 9)
    ys = 0.56 - s * 3.2
    zs = P - 0.02 - (P - 0.32) * (3 * s ** 2 - 2 * s ** 3)
    pts = np.stack([np.zeros_like(s), ys, zs], axis=1)
    bed = [(-0.27, -0.02), (0.27, -0.02), (0.27, 0.02), (-0.27, 0.02)]
    _loft(k, pts, bed, "play_accent")
    for x in (-0.27, 0.27):
        _loft(k, pts, [(x - 0.02, 0.0), (x + 0.02, 0.0), (x + 0.02, 0.17), (x - 0.02, 0.17)], "play_accent")
    for x in (-0.25, 0.25):
        k.box((x, -2.55, 0.15), (0.05, 0.05, 0.3), "play_frame")
    return k.done(name, "slide")


def _loft(k, pts, profile, slot):
    """A closed piece of a profile [(across, up)] swept along points in the YZ plane (X across)."""
    bm = k.bm
    mi = k.m(slot)
    rings = [[bm.verts.new((p[0] + a, p[1], p[2] + b)) for a, b in profile] for p in pts]
    m = len(profile)
    for r0, r1 in zip(rings, rings[1:]):
        for j in range(m):
            bm.faces.new((r0[j], r1[j], r1[(j + 1) % m], r0[(j + 1) % m])).material_index = mi
    bm.faces.new(rings[0]).material_index = mi
    bm.faces.new(list(reversed(rings[-1]))).material_index = mi


def seesaw(name):
    """A seesaw: a 3.4 m plank on a pivot 0.55 m up, seats with handles at each end."""
    k = Kit()
    k.box((0.0, 0.0, 0.25), (0.5, 0.3, 0.5), "play_frame")
    k.rod((-0.28, 0.0, 0.54), (0.28, 0.0, 0.54), 0.05, "steel", 10)
    tilt = math.radians(9)
    L = 3.4
    p0 = (0.0, -L / 2 * math.cos(tilt), 0.6 - L / 2 * math.sin(tilt))
    p1 = (0.0, L / 2 * math.cos(tilt), 0.6 + L / 2 * math.sin(tilt))
    k.bar(p0, p1, 0.26, 0.07, "wood")
    for sgn in (-1, 1):
        t = 0.42 * sgn
        y = L * t * math.cos(tilt)
        z = 0.6 + L * t * math.sin(tilt)
        k.bar((0.0, y - 0.15, z + 0.06 + 0.15 * math.sin(tilt) * -1), (0.0, y + 0.15, z + 0.06 + 0.15 * math.sin(tilt)),
              0.32, 0.07, "rubber")
        hy = y - 0.28 * sgn
        hz = 0.6 + (hy / math.cos(tilt)) * math.sin(tilt)
        k.rod((0.0, hy, hz - 0.02), (0.0, hy, hz + 0.32), 0.02, "steel", 6)
        k.rod((-0.16, hy, hz + 0.3), (0.16, hy, hz + 0.3), 0.02, "steel", 6)
    k.box((0.0, -1.55, 0.06), (0.3, 0.3, 0.12), "rubber")
    return k.done(name, "seesaw")


def climbing_frame(name):
    """A climbing dome, 3.6 m across and 1.8 m high: the upper half of a geodesic sphere of steel
    bars with a ball at every joint."""
    from .nature import icosphere
    k = Kit()
    R = 1.8
    V, F = icosphere(2)
    V = V[:, [0, 2, 1]]  # an axis through a vertex points up
    keep = V[:, 2] >= -0.02
    edges = set()
    for a, b, c in F:
        for u, v in ((a, b), (b, c), (c, a)):
            if keep[u] and keep[v]:
                edges.add((min(u, v), max(u, v)))
    pts = V * R
    pts[:, 2] = np.maximum(pts[:, 2], 0.0)
    for u, v in edges:
        if pts[u][2] < 0.01 and pts[v][2] < 0.01:
            continue
        k.rod(pts[u], pts[v], 0.022, "play_frame", 6)
    for i in np.nonzero(keep)[0]:
        p = pts[i]
        k.box((p[0], p[1], max(0.03, p[2])), (0.07, 0.07, 0.07), "play_accent")
    k.lathe([(0.0, -0.03), (R + 0.05, -0.03), (R + 0.05, 0.04), (0.0, 0.04)], "play_frame", 24)
    return k.done(name, "climbing_frame")


def fountain(name):
    """A fountain: a round stone basin 5 m across with a 0.45 m rim and water in it, a column and a
    bowl in the middle."""
    k = Kit()
    R = 2.5
    k.lathe([(0.0, 0.0), (R, 0.0), (R, 0.45), (R - 0.3, 0.45), (R - 0.3, 0.15), (0.0, 0.15)], "stone", 32)
    k.lathe([(0.0, 0.14), (R - 0.32, 0.14), (R - 0.32, 0.36), (0.0, 0.36)], "water", 32)
    k.lathe([(0.35, 0.1), (0.3, 0.5), (0.18, 0.7), (0.15, 1.5), (0.25, 1.6), (0.0, 1.6)], "stone", 16)
    k.lathe([(0.0, 1.55), (0.25, 1.55), (0.85, 1.75), (0.9, 1.85), (0.0, 1.8)], "stone", 24)
    k.lathe([(0.0, 1.8), (0.12, 1.85), (0.08, 2.15), (0.0, 2.2)], "stone", 12)
    return k.done(name, "fountain", smooth=True)


def well(name):
    """A village well: a round stone wall 0.8 m high, two posts, a winch and a pitched roof."""
    k = Kit()
    R = 0.75
    k.lathe([(0.0, 0.0), (R, 0.0), (R, 0.8), (R - 0.25, 0.8), (R - 0.25, 0.6), (0.0, 0.6)], "stone", 20)
    for x in (-R + 0.12, R - 0.12):
        k.box((x, 0.0, 1.5), (0.12, 0.12, 1.84), "wood")  # posts from inside the wall up to the ridge
    k.rod((-R + 0.05, 0.0, 1.55), (R - 0.05, 0.0, 1.55), 0.06, "wood", 8)
    k.box((0.0, 0.0, 2.4), (2 * R + 0.2, 0.1, 0.1), "wood")  # the ridge beam on the posts
    pitch = math.atan2(0.45, 0.75)
    for sgn in (-1, 1):  # two roof boards resting on the ridge, pitched down to the eaves
        k.bar((0.0, sgn * 0.03, 2.47), (0.0, sgn * 0.85, 2.47 - 0.82 * math.tan(pitch)), 2 * R + 0.4, 0.04, "wood_grey",
              up=(0.0, sgn * math.sin(pitch), math.cos(pitch)))
    return k.done(name, "well")


def market_stall(name):
    """A market stall: a 2.8 m trestle counter, four poles and a striped canvas awning."""
    k = Kit()
    W, D = 2.8, 1.6
    k.box((0.0, -0.3, 0.88), (W, 0.9, 0.04), "wood")
    for x in (-W / 2 + 0.1, W / 2 - 0.1):
        k.box((x, -0.3, 0.43), (0.06, 0.8, 0.86), "wood")
    for x in (-W / 2, W / 2):
        for y in (-D / 2, D / 2):
            k.rod((x, y, 0.0), (x, y, 2.4 if y > 0 else 2.15), 0.03, "wood", 6)
    stripes = 8
    for i in range(stripes):
        x0 = -W / 2 + W * i / stripes
        k.bar((x0 + W / stripes / 2, -D / 2 - 0.2, 2.12), (x0 + W / stripes / 2, D / 2 + 0.05, 2.42), W / stripes,
              0.02, "canvas_a" if i % 2 == 0 else "canvas_b")
    return k.done(name, "market_stall")


def monument(name):
    """A monument: a stepped plinth and a tapering obelisk."""
    k = Kit()
    k.box((0.0, 0.0, 0.2), (1.6, 1.6, 0.4), "stone")
    k.box((0.0, 0.0, 0.6), (1.2, 1.2, 0.4), "stone")
    bm = k.bm
    mi = k.m("stone")
    lo = [bm.verts.new((x, y, 0.79)) for x, y in ((-0.4, -0.4), (0.4, -0.4), (0.4, 0.4), (-0.4, 0.4))]
    hi = [bm.verts.new((x, y, 4.6)) for x, y in ((-0.22, -0.22), (0.22, -0.22), (0.22, 0.22), (-0.22, 0.22))]
    tip = bm.verts.new((0.0, 0.0, 5.0))
    bm.faces.new(list(reversed(lo))).material_index = mi
    for i in range(4):
        bm.faces.new((lo[i], lo[(i + 1) % 4], hi[(i + 1) % 4], hi[i])).material_index = mi
        bm.faces.new((hi[i], hi[(i + 1) % 4], tip)).material_index = mi
    return k.done(name, "monument")


BUILDERS = {"bench": bench, "picnic_table": picnic_table, "lamp": lamp, "street_lamp": street_lamp, "bin": bin_,
            "bollard": bollard, "sign": sign, "hydrant": hydrant, "bus_shelter": bus_shelter, "swing": swing,
            "slide": slide, "seesaw": seesaw, "climbing_frame": climbing_frame, "fountain": fountain, "well": well,
            "market_stall": market_stall, "monument": monument}


def build_piece(name, sheet):
    """The street or park piece a part is named after (prop_<kind>)."""
    kind = name[len("prop_"):]
    return BUILDERS[kind](name)


# --- lines: fences, hedges, walls -----------------------------------------------------------

def line_samples(L, points, closed, step):
    """Points every `step` m along a line (closed: back to its start), with the gaps where a route
    crosses it or water runs; returns runs of [(x, y)]."""
    from . import terrain as t
    pts = [list(p) for p in points]
    if closed:
        pts = pts + [pts[0]]
    P, _ = t.resample(pts, step)
    free = np.ones(len(P), dtype=bool)
    for rec in L.routes:
        d = t.nearest_on_line(P[:, 0], P[:, 1], rec["points"], rec["s"])[0]
        free &= d > rec["total"] + 0.6
    free &= ~L.near_water(P[:, 0], P[:, 1], 0.8)
    for b in L.sheet.get("buildings") or []:
        poly = np.asarray(t.rect_polygon(b["at"], (b["size"][0] + 0.6, b["size"][1] + 0.6), b.get("rotation_deg", 0.0)))
        free &= ~t.in_polygon(P[:, 0], P[:, 1], poly)
    from .terrain import _runs
    return [P[a:b + 1] for a, b in _runs(free)]


def _boundary_lines(L):
    b = L.sheet.get("boundary") or {}
    out = list(L.sheet.get("fences") or [])
    if b.get("kind") in ("fence", "hedge", "wall"):
        inset = 1.2
        w, d = L.W / 2 - inset, L.D / 2 - inset
        style = b.get("style") or {"fence": "rail", "hedge": "hedge", "wall": "stone_wall"}[b["kind"]]
        out.append({"style": style, "points": [[-w, -d], [w, -d], [w, d], [-w, d]], "closed": True})
    return out


def build_lines(sheet):
    """Every fence, hedge and wall of the scene (the zones' and the boundary) in one part, each
    following the ground, with gaps where routes cross. Returns None when there are none."""
    from . import terrain as t
    L = t.layout(sheet)
    lines = _boundary_lines(L)
    if not lines:
        return None
    k = Kit()
    k.seen = set()
    rng = np.random.default_rng(int(sheet.get("seed") or 1) + 77)
    for ln in lines:
        style = ln["style"]
        spec = LINE_KINDS[style]
        step = 0.5 if style in ("hedge", "stone_wall", "brick_wall") else spec["post_every"]
        for run in line_samples(L, ln["points"], ln.get("closed", False), step):
            z = L.height_at(run[:, 0], run[:, 1])
            if style in ("rail", "picket", "railing"):
                _fence(k, run, z, style, spec)
            elif style == "hedge":
                h = float(ln.get("height") or spec["height"])
                prof = [(0.42 * math.cos(a), h * 0.5 + h * 0.5 * math.sin(a) * (1.0 if math.sin(a) > 0 else 1.15))
                        for a in np.linspace(0, 2 * math.pi, 10, endpoint=False)]
                _sweep_lumpy(k, run, z - 0.15, prof, "hedge", rng, 0.07)
            else:
                h = float(ln.get("height") or spec["height"])
                if style == "stone_wall":
                    prof = [(-0.32, -0.3), (0.32, -0.3), (0.22, h), (-0.22, h)]
                    _sweep_lumpy(k, run, z, prof, "stone", rng, 0.035)
                else:
                    prof = [(-0.115, -0.3), (0.115, -0.3), (0.115, h), (-0.115, h)]
                    _sweep_lumpy(k, run, z, prof, "brick", rng, 0.0)
                    _sweep_lumpy(k, run, z, [(-0.16, h - 0.01), (0.16, h - 0.01), (0.16, h + 0.08), (-0.16, h + 0.08)],
                                 "concrete", rng, 0.0)
    obj = k.done("boundary", "boundary")
    from . import helpers as h
    h.attach(obj, "ground")
    return obj


def _sweep_lumpy(k, run, z, profile, slot, rng, lumpy):
    from . import terrain as t
    rings = t.sweep(k.bm, run, z, [(a, b) for a, b in profile][::-1], k.m(slot))
    if lumpy:
        for ring in rings:
            for v in ring:
                v.co.x += float(rng.normal(0, lumpy))
                v.co.y += float(rng.normal(0, lumpy))
                v.co.z += float(rng.normal(0, lumpy * 0.6))


def _fence(k, run, z, style, spec):
    H = spec["height"]
    keep = [0] + [i for i in range(1, len(run)) if np.hypot(*(run[i] - run[i - 1])) > 0.3]
    run, z = run[keep], z[keep]
    if len(run) < 2:
        return
    post = {"rail": 0.12, "picket": 0.09, "railing": 0.06}[style]
    slot = {"rail": "wood_grey", "picket": "paint_white", "railing": "metal"}[style]
    tops = []
    for (x, y), gz in zip(run, z):
        k.box((x, y, gz + (H - 0.3) / 2), (post, post, H + 0.3), slot)
        tops.append((x, y, gz))
    rails = {"rail": [0.45, 0.95], "picket": [0.25, 0.75], "railing": [0.1, H - 0.08]}[style]
    for (x0, y0, z0), (x1, y1, z1) in zip(tops, tops[1:]):
        seg = math.hypot(x1 - x0, y1 - y0)
        cut = min(0.3, post * 0.3) / max(1e-6, seg)  # rails end inside the posts, never on another rail's end
        a = (x0 + (x1 - x0) * cut, y0 + (y1 - y0) * cut, z0 + (z1 - z0) * cut)
        b = (x1 - (x1 - x0) * cut, y1 - (y1 - y0) * cut, z1 - (z1 - z0) * cut)
        for hgt in rails:
            k.bar((a[0], a[1], a[2] + hgt), (b[0], b[1], b[2] + hgt), 0.04 if style != "railing" else 0.02,
                  0.1 if style == "rail" else 0.05 if style == "picket" else 0.03, slot)
        if style in ("picket", "railing"):
            gap = 0.15 if style == "picket" else 0.12
            n = int(math.hypot(x1 - x0, y1 - y0) / gap)
            for i in range(1, n):
                t = i / n
                x, y, zz = x0 + (x1 - x0) * t, y0 + (y1 - y0) * t, z0 + (z1 - z0) * t
                if style == "picket":
                    k.box((x, y, zz + 0.47), (0.075, 0.022, 0.94), slot,
                          math.degrees(math.atan2(y1 - y0, x1 - x0)))
                else:
                    k.box((x, y, zz + H / 2 - 0.04), (0.016, 0.016, H - 0.1), slot)


# --- bridges ----------------------------------------------------------------------------------

def build_bridges(sheet):
    """Every bridge where a route crosses a river: a stone arch for a road or a lane (its deck level
    with the road, an arched underside over the water, parapets), a timber footbridge for a path.
    Returns None when there is none."""
    from . import terrain as t
    L = t.layout(sheet)
    spans = [(rec, sp) for rec in L.routes for sp in rec["spans"]]
    if not spans:
        return None
    k = Kit()
    for rec, sp in spans:
        a, b = np.array(sp["from"]), np.array(sp["to"])
        axis = b - a
        length = float(np.linalg.norm(axis))
        axis = axis / max(1e-9, length)
        ext = 1.2
        a, b = a - axis * ext, b + axis * ext
        length += 2 * ext
        top = sp["deck"] + rec["info"]["top"] - rec["priority_drop"] + 0.015
        width = rec["total"] * 2 + 0.2
        stone = rec["info"]["vehicles"] or sp["item"].get("style") == "stone_arch"
        if stone:
            _arch(k, L, a, axis, length, width, top, sp["water"], sp["item"]["span"])
        else:
            _footbridge(k, L, a, axis, length, width, top)
    obj = k.done("bridges", "bridge")
    from . import helpers as h
    h.attach(obj, "ground")
    return obj


def _arch(k, L, a, axis, length, width, top, water, span):
    """A stone arch bridge: one solid from bank to bank, its underside an arch over the water."""
    bm = k.bm
    mi = k.m("stone")
    side = np.array([-axis[1], axis[0]])
    u = np.linspace(0.0, length, 25)
    half = span / 2
    mid = length / 2
    spring = water - 0.25
    rise = max(0.6, top - 0.45 - spring)
    rings = []
    for uu in u:
        c = a + axis * uu
        x = (uu - mid) / max(0.5, half - 0.6)
        ground = float(L.height_at(c[0], c[1]))
        if abs(x) < 1.0:
            bottom = spring + rise * math.sqrt(max(0.0, 1 - x * x))
        else:
            bottom = min(ground, top) - 0.6
        bottom = min(bottom, top - 0.35)
        ring = []
        for s, zz in ((-width / 2, bottom), (width / 2, bottom), (width / 2, top), (-width / 2, top)):
            p = c + side * s
            ring.append(bm.verts.new((p[0], p[1], zz)))
        rings.append(ring)
    for r0, r1 in zip(rings, rings[1:]):
        for j in range(4):
            bm.faces.new((r0[j], r1[j], r1[(j + 1) % 4], r0[(j + 1) % 4])).material_index = mi
    bm.faces.new(rings[0]).material_index = mi
    bm.faces.new(list(reversed(rings[-1]))).material_index = mi
    for s in (-width / 2 + 0.2, width / 2 - 0.2):
        p0 = a + side * s
        p1 = a + axis * length + side * s
        k.bar((p0[0], p0[1], top + 0.45), (p1[0], p1[1], top + 0.45), 0.4, 0.92, "stone")
        k.bar((p0[0], p0[1], top + 0.95), (p1[0], p1[1], top + 0.95), 0.5, 0.1, "stone")


def _footbridge(k, L, a, axis, length, width, top):
    """A timber footbridge: two beams, a plank deck, posts and two rails each side, stone pads."""
    side = np.array([-axis[1], axis[0]])
    w = max(1.4, width)
    b = a + axis * length
    for s in (-w / 2 + 0.15, w / 2 - 0.15):
        p0, p1 = a + side * s, b + side * s
        k.bar((p0[0], p0[1], top - 0.2), (p1[0], p1[1], top - 0.2), 0.2, 0.3, "wood")
    k.bar((a[0], a[1], top - 0.03), (b[0], b[1], top - 0.03), w, 0.06, "wood_grey", up=(0.0, 0.0, 1.0))
    n = max(2, int(length / 1.6))
    for s in (-w / 2 + 0.05, w / 2 - 0.05):
        posts = []
        for i in range(n + 1):
            p = a + axis * (length * i / n) + side * s
            k.box((p[0], p[1], top + 0.5), (0.1, 0.1, 1.06), "wood")
            posts.append(p)
        p0, p1 = posts[0], posts[-1]
        for hgt in (0.55, 1.02):
            k.bar((p0[0], p0[1], top + hgt), (p1[0], p1[1], top + hgt), 0.06, 0.08, "wood")
    for p in (a, b):
        g = float(L.height_at(p[0], p[1]))
        k.box((p[0], p[1], (top - 0.35 + g - 0.5) / 2), (w + 0.4, 1.0, max(0.3, top - 0.35 - g + 0.5)), "stone")
