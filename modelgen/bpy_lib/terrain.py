"""The ground of a scene, its water and its routes, and the scene's whole layout (OBJECTS_PLAN.md,
Stage 2). Used as `from bpy_lib import terrain` by the environment path's scripts.

layout(sheet) works out everything about a scene in plain numpy, with no Blender, so the tests and
the path's checks can run it too:

    the height grid      layered noise (5 to 7 layers), shaped for the terrain kind, then worn down
                         so slopes look natural; river beds cut so they always run downhill, lakes
                         cut below their water, zones and building pads flattened with a blend,
                         the ground flattened under every route
    the ground colours   grass, soil, rock, sand and mud mixed by slope, height and zone
    the routes           each a profile along its line: smoothed, flat across, joined to the routes
                         before it, lifted onto a bridge where it crosses a river
    the placements       every tree, bush, rock and prop (nature.place)

The rest builds Blender objects from it: the ground with soil sides down to Z = 0 (a diorama base,
so no view sees a paper-thin edge), the water as thin closed slabs, the routes as swept
cross-sections, the zones' paved and rubber surfaces, the scene's light, its materials and the
report its checks read.

Coordinates: metres, the scene's centre at X = Y = 0, +Y away from the front camera, Z up from the
base of the ground block.
"""

import json
import math

import numpy as np

# --- what the cleaner and the builder share ----------------------------------------------

# carriageway or path width (min, max, default) m, pavement each side m, kerb m, how far the surface
# stands above the ground under it m, flattened shoulder beyond it m, smoothing window along it m
ROUTES = {
    "road": {"width": (5.5, 7.4, 6.4), "pavement": 0.0, "kerb": 0.0, "top": 0.07, "shoulder": 1.0, "smooth": 18.0,
             "surface": "asphalt", "vehicles": True},
    "street": {"width": (5.5, 7.4, 6.2), "pavement": 1.8, "kerb": 0.15, "top": 0.07, "shoulder": 0.4, "smooth": 14.0,
               "surface": "asphalt", "vehicles": True},
    "lane": {"width": (3.0, 4.2, 3.4), "pavement": 0.0, "kerb": 0.0, "top": 0.06, "shoulder": 0.6, "smooth": 10.0,
             "surface": "cobbles", "vehicles": True},
    "footpath": {"width": (1.2, 2.5, 1.6), "pavement": 0.0, "kerb": 0.0, "top": 0.04, "shoulder": 0.3, "smooth": 5.0,
                 "surface": "gravel", "vehicles": False},
    "track": {"width": (2.5, 3.2, 2.8), "pavement": 0.0, "kerb": 0.0, "top": 0.03, "shoulder": 0.4, "smooth": 8.0,
              "surface": "dirt", "vehicles": False},
}

# zones: whether the ground is flattened there, and the surface laid on it (None: the ground's colour)
ZONES = {
    "lawn": {"flatten": False, "surface": None},
    "meadow": {"flatten": False, "surface": None},
    "woodland": {"flatten": False, "surface": None},
    "field": {"flatten": False, "surface": None},
    "garden": {"flatten": False, "surface": None},
    "beach": {"flatten": False, "surface": None},
    "plaza": {"flatten": True, "surface": "paving", "top": 0.05},
    "playground": {"flatten": True, "surface": "play_surface", "top": 0.04},
    "car_park": {"flatten": True, "surface": "asphalt", "top": 0.06},
}

TERRAINS = ("flat", "rolling", "hills", "valley", "island", "terraces")
RELIEF = {"flat": (0.0, 1.0, 0.3), "rolling": (1.0, 10.0, 4.0), "hills": (6.0, 60.0, 20.0),
          "valley": (6.0, 60.0, 18.0), "island": (3.0, 40.0, 10.0), "terraces": (4.0, 40.0, 12.0)}
SIDES = ("none", "back", "front", "left", "right")

BANK = 1.2          # a river's or lake's bank: from the water's edge to the bank top, m
FREEBOARD = 0.4     # the bank top stands at least this far above the water
WATER_SLAB = 0.3    # how thick the water's slab is
BRIDGE_CLEAR = 0.9  # a bridge deck's least height above the water
STEP = 1.0          # routes and rivers are resampled to points this far apart, m

# ground colours, sRGB
GRASS = (0.31, 0.45, 0.16)
GRASS_DRY = (0.47, 0.53, 0.22)
LAWN = (0.25, 0.48, 0.15)
WOOD_FLOOR = (0.27, 0.29, 0.14)
SOIL = (0.42, 0.31, 0.2)
ROCK = (0.5, 0.48, 0.45)
SAND = (0.8, 0.71, 0.5)
MUD = (0.37, 0.32, 0.23)
BED = (0.29, 0.27, 0.21)
VERGE = (0.4, 0.4, 0.25)
FIELD_A = (0.66, 0.6, 0.29)
FIELD_B = (0.5, 0.52, 0.22)
SKIRT = (0.36, 0.26, 0.18)

_CACHE = {}


# --- plain maths ---------------------------------------------------------------------------

def _rng(seed, salt):
    return np.random.default_rng((int(seed) * 7919 + sum(ord(c) * (i + 1) for i, c in enumerate(salt))) % (2 ** 32))


def smoothstep(t):
    t = np.clip(t, 0.0, 1.0)
    return t * t * (3 - 2 * t)


def value_noise(X, Y, spacing, rng):
    """Smooth value noise in [0, 1] over the points X, Y (metres), one random value every `spacing` m."""
    x, y = X / spacing, Y / spacing
    x0, y0 = np.floor(x), np.floor(y)
    gx = (x0 - x0.min()).astype(int)
    gy = (y0 - y0.min()).astype(int)
    lattice = rng.random((int(gy.max()) + 2, int(gx.max()) + 2))
    fx, fy = x - x0, y - y0
    sx = fx * fx * fx * (fx * (fx * 6 - 15) + 10)
    sy = fy * fy * fy * (fy * (fy * 6 - 15) + 10)
    a = lattice[gy, gx] + (lattice[gy, gx + 1] - lattice[gy, gx]) * sx
    b = lattice[gy + 1, gx] + (lattice[gy + 1, gx + 1] - lattice[gy + 1, gx]) * sx
    return a + (b - a) * sy


def fbm(X, Y, spacing, rng, octaves=6, gain=0.5):
    """Layered noise: `octaves` layers, each half the size and `gain` times as strong; in [0, 1]."""
    total, amp, norm = np.zeros_like(X, dtype=float), 1.0, 0.0
    # a gentle warp, so ridges wander instead of following the noise's lattice
    wx = (value_noise(X, Y, spacing * 1.7, rng) - 0.5) * spacing * 0.6
    wy = (value_noise(X, Y, spacing * 1.7, rng) - 0.5) * spacing * 0.6
    for i in range(int(octaves)):
        total += amp * value_noise(X + wx, Y + wy, spacing / (2 ** i), rng)
        norm += amp
        amp *= gain
    return total / norm


def erode(H, cell, iterations=30, talus_deg=36.0, rate=0.25):
    """Thermal wearing-down: wherever a slope is steeper than the talus angle, part of the excess
    slides to the lower neighbour. Leaves soft, natural slopes and keeps the high points."""
    H = H.copy()
    limit = math.tan(math.radians(talus_deg)) * cell
    for _ in range(int(iterations)):
        moved = np.zeros_like(H)
        for dy, dx in ((0, 1), (0, -1), (1, 0), (-1, 0)):
            nb = np.roll(H, (dy, dx), axis=(0, 1))
            if dx == 1:
                nb[:, 0] = H[:, 0]
            if dx == -1:
                nb[:, -1] = H[:, -1]
            if dy == 1:
                nb[0, :] = H[0, :]
            if dy == -1:
                nb[-1, :] = H[-1, :]
            excess = (H - nb) - limit
            flow = np.where(excess > 0, excess * rate * 0.5, 0.0)
            moved -= flow
            give = np.roll(flow, (-dy, -dx), axis=(0, 1))
            if dx == 1:
                give[:, -1] = 0
            if dx == -1:
                give[:, 0] = 0
            if dy == 1:
                give[-1, :] = 0
            if dy == -1:
                give[0, :] = 0
            moved += give
        H += moved
    return H


def resample(points, step=STEP):
    """A polyline's points again, `step` m apart (the ends kept). Returns (pts (n, 2), s (n,))."""
    pts = np.asarray(points, dtype=float).reshape(-1, 2)
    seg = np.linalg.norm(np.diff(pts, axis=0), axis=1)
    keep = np.concatenate([[True], seg > 1e-6])
    pts = pts[keep]
    seg = np.linalg.norm(np.diff(pts, axis=0), axis=1)
    cum = np.concatenate([[0.0], np.cumsum(seg)])
    total = cum[-1]
    n = max(2, int(math.ceil(total / step)) + 1)
    s = np.linspace(0.0, total, n)
    x = np.interp(s, cum, pts[:, 0])
    y = np.interp(s, cum, pts[:, 1])
    return np.stack([x, y], axis=1), s


def nearest_on_line(PX, PY, pts, s=None):
    """For points PX, PY: the distance to a polyline and the arc length of the nearest point on it.
    Returns (distance, arc length, side): side is +1 left of the line's direction, -1 right."""
    pts = np.asarray(pts, dtype=float)
    if s is None:
        s = np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(pts, axis=0), axis=1))])
    best = np.full(PX.shape, np.inf)
    arc = np.zeros(PX.shape)
    side = np.ones(PX.shape)
    for i in range(len(pts) - 1):
        ax, ay = pts[i]
        bx, by = pts[i + 1]
        dx, dy = bx - ax, by - ay
        ll = dx * dx + dy * dy
        if ll < 1e-12:
            continue
        t = np.clip(((PX - ax) * dx + (PY - ay) * dy) / ll, 0.0, 1.0)
        qx, qy = ax + t * dx - PX, ay + t * dy - PY
        d = np.sqrt(qx * qx + qy * qy)
        better = d < best
        best = np.where(better, d, best)
        arc = np.where(better, s[i] + t * math.sqrt(ll), arc)
        cross = dx * (PY - ay) - dy * (PX - ax)
        side = np.where(better, np.where(cross >= 0, 1.0, -1.0), side)
    return best, arc, side


def in_polygon(PX, PY, poly):
    """Whether each point is inside the polygon (even-odd rule)."""
    poly = np.asarray(poly, dtype=float)
    inside = np.zeros(PX.shape, dtype=bool)
    j = len(poly) - 1
    for i in range(len(poly)):
        xi, yi = poly[i]
        xj, yj = poly[j]
        crosses = ((yi > PY) != (yj > PY)) & (PX < (xj - xi) * (PY - yi) / ((yj - yi) + 1e-12) + xi)
        inside ^= crosses
        j = i
    return inside


def polygon_distance(PX, PY, poly):
    """Distance from each point to the polygon's outline (0 inside is not implied: see in_polygon)."""
    ring = np.vstack([poly, poly[:1]])
    return nearest_on_line(PX, PY, ring)[0]


def rect_polygon(at, size, rotation_deg=0.0):
    """The four corners of a rectangle centred at `at`, size (w, d), turned about Z."""
    w, d = size[0] / 2, size[1] / 2
    a = math.radians(rotation_deg or 0.0)
    c, s = math.cos(a), math.sin(a)
    return [[at[0] + x * c - y * s, at[1] + x * s + y * c] for x, y in ((-w, -d), (w, -d), (w, d), (-w, d))]


def _lerp(a, b, t):
    t = np.asarray(t)[..., None]
    return np.asarray(a) * (1 - t) + np.asarray(b) * t


def _srgb_to_linear(c):
    c = np.asarray(c, dtype=float)
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)


# --- the layout ---------------------------------------------------------------------------

class Layout:
    """Everything about a scene worked out from its cleaned sheet, in plain numpy."""

    def __init__(self, sheet):
        self.sheet = sheet
        self.seed = int(sheet.get("seed") or 1)
        self.W, self.D = (float(v) for v in sheet["size"])
        self.background = sheet.get("detail") == "background"
        target = 96 if self.background else 128
        self.cell = float(np.clip(max(self.W, self.D) / target, 0.5, 2.5))
        self.nx = int(round(self.W / self.cell)) + 1
        self.ny = int(round(self.D / self.cell)) + 1
        self.xs = np.linspace(-self.W / 2, self.W / 2, self.nx)
        self.ys = np.linspace(-self.D / 2, self.D / 2, self.ny)
        self.dx = self.xs[1] - self.xs[0]
        self.dy = self.ys[1] - self.ys[0]
        self.X, self.Y = np.meshgrid(self.xs, self.ys)
        water = sheet.get("water") or {}
        depths = [r.get("depth", 1.0) for r in water.get("rivers") or []] + \
                 [lk.get("depth", 1.5) for lk in water.get("lakes") or []]
        self.base = 1.0 + (max(depths) + FREEBOARD + 0.6 if depths else 0.0) + \
            (1.2 if water.get("sea_level") is not None else 0.0)
        self.notes = []
        self._heights()
        self._water()
        self._zones()
        self._pads()
        self._routes()
        self.H_final = self.H
        self._colours()
        from . import nature
        self.placements = nature.place(self)

    # the height grid
    def _heights(self):
        t = self.sheet.get("terrain") or {}
        kind = t.get("kind", "flat")
        relief = float(t.get("relief", RELIEF.get(kind, RELIEF["flat"])[2]))
        rng = _rng(self.seed, "terrain")
        X, Y = self.X, self.Y
        size = max(self.W, self.D)
        spacing = {"flat": 40.0, "rolling": 70.0, "hills": 110.0, "valley": 100.0, "island": 70.0,
                   "terraces": 90.0}.get(kind, 80.0)
        spacing = min(spacing, size * 0.9)
        n = fbm(X, Y, spacing, rng, octaves=7 if not self.background else 5)
        n = (n - n.min()) / max(1e-9, float(np.ptp(n)))
        side = t.get("high_side", "none")
        ramp = {"back": (Y + self.D / 2) / self.D, "front": (self.D / 2 - Y) / self.D,
                "left": (self.W / 2 - X) / self.W, "right": (X + self.W / 2) / self.W}.get(side)
        if kind == "flat":
            e = relief * n
        elif kind == "rolling":
            e = relief * n
        elif kind == "hills":
            e = relief * (n ** 1.25 if ramp is None else 0.45 * n ** 1.25 + 0.55 * smoothstep(ramp * 1.1 - 0.05))
        elif kind == "valley":
            rivers = (self.sheet.get("water") or {}).get("rivers") or []
            if rivers:
                pts, _ = resample(rivers[0]["points"], 2.0)
                dist = nearest_on_line(X, Y, pts)[0]
            else:
                dist = np.abs(Y)
            v = dist / max(1e-6, float(dist.max()))
            e = relief * (0.78 * smoothstep(v * 1.15) ** 0.9 + 0.22 * n)
        elif kind == "island":
            r = np.sqrt((X / (self.W * 0.46)) ** 2 + (Y / (self.D * 0.46)) ** 2)
            wobble = (value_noise(X, Y, size * 0.25, rng) - 0.5) * 0.35
            mask = smoothstep((1.0 - (r + wobble)) / 0.55)
            e = relief * (0.25 + 0.75 * n) * mask
        elif kind == "terraces":
            raw = relief * (n ** 1.2 if ramp is None else 0.4 * n + 0.6 * smoothstep(ramp))
            step = relief / 5.0
            q = np.floor(raw / step)
            f = raw / step - q
            e = (q + smoothstep((f - 0.72) / 0.28)) * step
        else:
            e = relief * n
        if kind not in ("flat", "terraces"):
            e = erode(e, self.cell, iterations=24 if not self.background else 12, talus_deg=36.0)
        self.relief = relief
        self.kind = kind
        self.H = self.base + e

    def height_at(self, x, y, H=None):
        """The ground's height at (x, y), read off the grid (bilinear); x, y may be arrays."""
        H = self.H if H is None else H
        x = np.clip(np.asarray(x, dtype=float), self.xs[0], self.xs[-1])
        y = np.clip(np.asarray(y, dtype=float), self.ys[0], self.ys[-1])
        fx = (x - self.xs[0]) / self.dx
        fy = (y - self.ys[0]) / self.dy
        i0 = np.clip(np.floor(fx).astype(int), 0, self.nx - 2)
        j0 = np.clip(np.floor(fy).astype(int), 0, self.ny - 2)
        tx, ty = fx - i0, fy - j0
        a = H[j0, i0] * (1 - tx) + H[j0, i0 + 1] * tx
        b = H[j0 + 1, i0] * (1 - tx) + H[j0 + 1, i0 + 1] * tx
        return a * (1 - ty) + b * ty

    def slope_grid(self):
        gy, gx = np.gradient(self.H, self.dy, self.dx)
        return np.degrees(np.arctan(np.sqrt(gx * gx + gy * gy)))

    def slope_at(self, x, y):
        if not hasattr(self, "_slope"):
            self._slope = self.slope_grid()
        return self.height_at(x, y, self._slope)

    # water
    def _water(self):
        water = self.sheet.get("water") or {}
        self.rivers, self.lakes = [], []
        sea = water.get("sea_level")
        self.sea_level = None if sea is None else self.base + float(sea)
        if self.sea_level is not None:  # the sea floor falls away below the water at the edges
            edge = np.minimum.reduce([self.X + self.W / 2, self.W / 2 - self.X, self.Y + self.D / 2, self.D / 2 - self.Y])
            sea_floor = self.sea_level - 1.0
            self.H = np.where(edge < 4.0, np.minimum(self.H, sea_floor + (self.H - sea_floor) * smoothstep(edge / 4.0)),
                              self.H)
        for r in water.get("rivers") or []:
            self._river(r)
        for lk in water.get("lakes") or []:
            self._lake(lk)

    def _cross_min(self, pts, half):
        """The lowest ground across a line at each of its points, out to `half` m either side."""
        d = np.gradient(pts, axis=0)
        d /= np.maximum(1e-9, np.linalg.norm(d, axis=1))[:, None]
        nrm = np.stack([-d[:, 1], d[:, 0]], axis=1)
        lows = [self.height_at(pts[:, 0] + nrm[:, 0] * o, pts[:, 1] + nrm[:, 1] * o) for o in
                np.linspace(-half, half, 9)]
        return np.min(np.stack(lows), axis=0), nrm

    def _river(self, r):
        width, depth = float(r["width"]), float(r["depth"])
        pts, s = resample(r["points"])
        hw = width / 2
        start = self.height_at(*pts[0])
        end = self.height_at(*pts[-1])
        if end > start:  # water runs from the high end to the low end
            pts, s = pts[::-1].copy(), s[-1] - s[::-1]
        low, nrm = self._cross_min(pts, hw + BANK + 0.6)
        k = max(1, int(6 / STEP))
        smooth = np.convolve(np.pad(low, k, mode="edge"), np.ones(2 * k + 1) / (2 * k + 1), mode="valid")
        level = np.minimum.accumulate(np.minimum(smooth, low)) - FREEBOARD
        level = np.minimum.accumulate(level)
        dist, arc, _ = nearest_on_line(self.X, self.Y, pts, s)
        lv = np.interp(arc, s, level)
        bed = lv - depth * (1 - np.clip(dist / hw, 0, 1) ** 2) - 0.05
        bank = lv - 0.05 + (FREEBOARD + 0.15) * np.clip((dist - hw) / BANK, 0, 1)
        target = np.where(dist <= hw, bed, bank)
        H = self.H
        inside = dist <= hw + BANK
        H = np.where(inside, np.minimum(H, target), H)
        bank_top = (dist >= hw + 0.6) & inside
        H = np.where(bank_top, np.maximum(H, lv + 0.2), H)
        blend = (dist > hw + BANK) & (dist < hw + BANK + 4.0)
        t = smoothstep((dist - hw - BANK) / 4.0)
        H = np.where(blend & (H > target), target + (H - target) * t, H)
        self.H = H
        self.rivers.append({"points": pts, "s": s, "level": level, "width": width, "depth": depth, "normal": nrm})

    def _lake(self, lk):
        cx, cy = (float(v) for v in lk["at"])
        R, depth = float(lk["radius"]), float(lk["depth"])
        ang = np.linspace(0, 2 * np.pi, 48, endpoint=False)
        ring = self.height_at(cx + np.cos(ang) * (R + BANK + 0.5), cy + np.sin(ang) * (R + BANK + 0.5))
        level = float(ring.min()) - FREEBOARD
        dist = np.sqrt((self.X - cx) ** 2 + (self.Y - cy) ** 2)
        bed = level - depth * (1 - np.clip(dist / R, 0, 1) ** 2) - 0.05
        bank = level - 0.05 + (FREEBOARD + 0.15) * np.clip((dist - R) / BANK, 0, 1)
        target = np.where(dist <= R, bed, bank)
        inside = dist <= R + BANK
        H = np.where(inside, np.minimum(self.H, target), self.H)
        H = np.where((dist >= R + 0.6) & inside, np.maximum(H, level + 0.2), H)
        blend = (dist > R + BANK) & (dist < R + BANK + 4.0)
        t = smoothstep((dist - R - BANK) / 4.0)
        self.H = np.where(blend & (H > target), target + (H - target) * t, H)
        self.lakes.append({"at": (cx, cy), "radius": R, "level": level, "depth": depth})

    def water_level_at(self, x, y):
        """The water's surface over (x, y), or nan where there is no water (arrays)."""
        x = np.asarray(x, dtype=float)
        y = np.asarray(y, dtype=float)
        out = np.full(x.shape, np.nan)
        for r in self.rivers:
            d, arc, _ = nearest_on_line(x, y, r["points"], r["s"])
            out = np.where(d <= r["width"] / 2 + 0.6, np.interp(arc, r["s"], r["level"]), out)
        for lk in self.lakes:
            d = np.hypot(x - lk["at"][0], y - lk["at"][1])
            out = np.where(d <= lk["radius"] + 0.6, lk["level"], out)
        if self.sea_level is not None:
            ground = self.height_at(x, y)
            out = np.where(np.isnan(out) & (ground < self.sea_level + 0.3), self.sea_level, out)
        return out

    def near_water(self, x, y, margin):
        """Whether (x, y) is in the water or within `margin` m of its edge (arrays)."""
        x = np.asarray(x, dtype=float)
        y = np.asarray(y, dtype=float)
        out = np.zeros(x.shape, dtype=bool)
        for r in self.rivers:
            out |= nearest_on_line(x, y, r["points"], r["s"])[0] <= r["width"] / 2 + margin
        for lk in self.lakes:
            out |= np.hypot(x - lk["at"][0], y - lk["at"][1]) <= lk["radius"] + margin
        if self.sea_level is not None:
            out |= self.height_at(x, y) < self.sea_level + 0.3 + margin * 0.1
        return out

    # zones and pads
    def _zones(self):
        self.zones = []
        for z in self.sheet.get("zones") or []:
            poly = np.asarray(z["points"], dtype=float)
            inside = in_polygon(self.X, self.Y, poly)
            info = ZONES.get(z["kind"], ZONES["lawn"])
            level = None
            if info["flatten"] and inside.any():
                level = float(np.median(self.H[inside]))
                self._flatten(inside, polygon_distance(self.X, self.Y, poly), level, 4.0)
            self.zones.append({**z, "poly": poly, "level": level, "mask": inside})

    def _flatten(self, core, dist, level, blend):
        """Set the ground to `level` where core is True and blend it back over `blend` m outside."""
        t = smoothstep(np.where(core, 0.0, dist / blend))
        self.H = np.where(core, level, np.where(dist < blend, level + (self.H - level) * t, self.H))

    def _pads(self):
        """Building pads (footprint plus a 1 m apron) and item pads, flattened with a blend."""
        self.pads = []
        self.pad_core = np.zeros(self.X.shape, dtype=bool)  # a route's blend leaves these alone
        for i, b in enumerate(self.sheet.get("buildings") or []):
            w, d = b["size"][0] + 2.0, b["size"][1] + 2.0
            poly = np.asarray(rect_polygon(b["at"], (w, d), b.get("rotation_deg", 0.0)))
            core = in_polygon(self.X, self.Y, poly)
            fine = self.height_at(*np.asarray(rect_polygon(b["at"], b["size"][:2], b.get("rotation_deg", 0.0))).T)
            level = float(np.mean(np.append(fine, self.height_at(*b["at"]))))
            self._flatten(core, polygon_distance(self.X, self.Y, poly), level, 4.0)
            self.pad_core |= core
            self.pads.append({"kind": "building", "index": i, "level": level, "poly": poly})
        for i, it in enumerate(self.sheet.get("items") or []):
            if it["kind"] == "bridge" or self._in_flat_zone(*it["at"]):
                continue
            r = float(it.get("radius") or 1.0) + 0.6 + self.cell
            dist = np.hypot(self.X - it["at"][0], self.Y - it["at"][1])
            level = float(self.height_at(*it["at"]))
            for p in self.pads:  # pieces close together stand on one level, not on two pads fighting
                if p["kind"] == "item" and math.dist(p["at"], it["at"]) < p["r"] + r + 2.5:
                    level = p["level"]
                    break
            self._flatten(dist <= r, np.maximum(0.0, dist - r), level, 2.5)
            self.pad_core |= dist <= r
            self.pads.append({"kind": "item", "index": i, "level": level, "at": list(it["at"]), "r": r})

    def _in_flat_zone(self, x, y):
        for z in self.zones:
            if z["level"] is not None and bool(in_polygon(np.array([x]), np.array([y]), z["poly"])[0]):
                return True
        return False

    # routes
    def _routes(self):
        self.routes = []
        bridges = [it for it in self.sheet.get("items") or [] if it["kind"] == "bridge"]
        for k, r in enumerate(self.sheet.get("routes") or []):
            info = ROUTES[r["kind"]]
            pts, s = resample(r["points"])
            hw = float(r["width"]) / 2
            total = hw + info["pavement"]
            core = total + info["shoulder"]
            z = self.height_at(pts[:, 0], pts[:, 1])
            win = max(1, int(info["smooth"] / STEP / 2))
            z = np.convolve(np.pad(z, win, mode="edge"), np.ones(2 * win + 1) / (2 * win + 1), mode="valid")
            fixed = np.zeros(len(pts), dtype=bool)
            # where it meets or crosses a route before it, it takes that route's height
            for j, o in enumerate(self.routes):
                d, arc, _ = nearest_on_line(pts[:, 0], pts[:, 1], o["points"], o["s"])
                touch = d <= o["total"] + 0.5
                if touch.any():
                    oz = np.interp(arc, o["s"], o["z"])
                    z = np.where(touch, oz, z)
                    z = self._ease(z, s, touch, 8.0)
                    fixed |= touch
            on_bridge = np.zeros(len(pts), dtype=bool)
            spans = []
            for b in bridges:
                if b.get("route") != k:
                    continue
                d = np.hypot(pts[:, 0] - b["at"][0], pts[:, 1] - b["at"][1])
                run = d <= b["span"] / 2
                if not run.any():
                    continue
                idx = np.nonzero(run)[0]
                a, e = idx[0], idx[-1]
                lv = np.nanmax(self.water_level_at(np.array([b["at"][0]]), np.array([b["at"][1]])))
                lv = float(lv) if np.isfinite(lv) else float(min(z[a], z[e])) - 1.0
                deck = max(float(z[max(0, a - 1)]), float(z[min(len(z) - 1, e + 1)]), lv + BRIDGE_CLEAR + 0.4)
                z = np.where(run, deck, z)
                z = self._ease(z, s, run, 10.0)
                on_bridge |= run
                spans.append({"item": b, "deck": deck, "from": pts[a].tolist(), "to": pts[e].tolist(),
                              "heading": math.degrees(math.atan2(pts[e][1] - pts[a][1], pts[e][0] - pts[a][0])),
                              "water": lv})
            rec = {"kind": r["kind"], "index": k, "points": pts, "s": s, "z": z, "hw": hw, "total": total,
                   "core": core, "info": info, "on_bridge": on_bridge, "spans": spans,
                   "priority_drop": 0.015 * k}
            self._flatten_route(rec)
            self.routes.append(rec)
        for rec in self.routes:
            self._trim(rec)

    @staticmethod
    def _ease(z, s, held, length):
        """Blend a profile back from the samples `held` to its own values over `length` m either side."""
        if not held.any():
            return z
        idx = np.nonzero(held)[0]
        gaps = np.min(np.abs(s[:, None] - s[idx][None, :]), axis=1)
        held_z = z[idx][np.argmin(np.abs(s[:, None] - s[idx][None, :]), axis=1)]
        t = smoothstep(gaps / length)
        return np.where(held, z, held_z + (z - held_z) * t)

    def _flatten_route(self, rec):
        pts, s, z = rec["points"], rec["s"], rec["z"]
        keep = ~rec["on_bridge"]
        if keep.sum() < 2:
            return
        d, arc, _ = nearest_on_line(self.X, self.Y, pts, s)
        near_bridge = np.zeros(self.X.shape, dtype=bool)
        for sp in rec["spans"]:  # the river under a bridge keeps its banks
            near_bridge |= np.hypot(self.X - sp["item"]["at"][0], self.Y - sp["item"]["at"][1]) < sp["item"]["span"] / 2 - 0.5
        for r in self.rivers:  # a route never fills a river's channel or its banks
            near_bridge |= nearest_on_line(self.X, self.Y, r["points"], r["s"])[0] <= r["width"] / 2 + BANK
        level = np.interp(arc, s, z)
        mine = (d <= rec["core"]) & ~near_bridge
        for o in self.routes:  # a route before this one keeps its own ground
            od = nearest_on_line(self.X, self.Y, o["points"], o["s"])[0]
            mine &= od > o["core"]
        blend = 2.5
        t = smoothstep((d - rec["core"]) / blend)
        out = (d > rec["core"]) & (d < rec["core"] + blend) & ~near_bridge & ~self.pad_core
        self.H = np.where(mine, level, np.where(out, level + (self.H - level) * t, self.H))

    def _trim(self, rec):
        """The runs of a route's surface that are built: not on a bridge, and stopped where it meets
        a route before it (at that route's carriageway edge for a road, its outer edge for a path)."""
        pts = rec["points"]
        ok = ~rec["on_bridge"]
        side_ok = ok.copy()
        for o in self.routes:
            if o["index"] >= rec["index"]:
                continue
            d = nearest_on_line(pts[:, 0], pts[:, 1], o["points"], o["s"])[0]
            vehicle = rec["info"]["vehicles"] and o["info"]["vehicles"]
            ok &= d > (o["hw"] if vehicle else o["total"])
            side_ok &= d > o["total"]
        sides = np.ones(len(pts), dtype=bool)
        for o in self.routes:  # later roads cut this one's pavements where they join it
            if o["index"] <= rec["index"] or not (o["info"]["vehicles"] and rec["info"]["vehicles"]):
                continue
            d = nearest_on_line(pts[:, 0], pts[:, 1], o["points"], o["s"])[0]
            sides &= d > o["total"] + 0.3
        rec["runs"] = _runs(ok)
        rec["side_runs"] = _runs(side_ok & sides) if rec["info"]["pavement"] > 0 else []

    # colours
    def _colours(self):
        rng = _rng(self.seed, "colour")
        X, Y, H = self.X, self.Y, self.H
        patches = value_noise(X, Y, 9.0, rng)
        fine = value_noise(X, Y, 2.2, rng)
        dry = smoothstep((value_noise(X, Y, 28.0, rng) - 0.45) / 0.4)
        col = _lerp(GRASS, GRASS_DRY, dry * 0.7 + (patches - 0.5) * 0.4)
        col = col * (0.9 + 0.2 * fine)[..., None]
        for z in self.zones:
            m = z["mask"]
            kind = z["kind"]
            if kind == "lawn" or kind == "garden":
                stripes = 0.94 + 0.06 * (np.floor((X * 0.7071 + Y * 0.7071) / 1.6) % 2)
                c = np.asarray(LAWN) * stripes[..., None] * (0.95 + 0.1 * fine)[..., None]
            elif kind == "woodland":
                c = _lerp(WOOD_FLOOR, SOIL, patches * 0.5)
            elif kind == "field":
                rows = (np.floor(X / 2.4) % 2)[..., None]
                c = np.asarray(FIELD_A) * (1 - rows) + np.asarray(FIELD_B) * rows
            elif kind == "beach":
                c = np.asarray(SAND) * (0.96 + 0.08 * fine)[..., None]
            elif kind == "meadow":
                c = _lerp(GRASS, GRASS_DRY, 0.35 + 0.5 * patches)
            else:
                c = _lerp(SOIL, GRASS_DRY, 0.4)
            edge = smoothstep(polygon_distance(X, Y, z["poly"]) / 1.5)[..., None]
            col = np.where(m[..., None], c * edge + col * (1 - edge), col)
        slope = self.slope_grid()
        self._slope = slope
        col = _lerp(col, SOIL, smoothstep((slope - 30.0) / 8.0) * 0.6)
        col = _lerp(col, ROCK, smoothstep((slope - 34.0) / 6.0))
        for rec in self.routes:
            d = nearest_on_line(X, Y, rec["points"], rec["s"])[0]
            col = _lerp(col, VERGE, smoothstep(1.0 - (d - rec["total"]) / max(0.3, rec["info"]["shoulder"] + 0.6)) * 0.85)
        lv = self.water_level_at(X, Y)
        has = ~np.isnan(lv)
        under = has & (H < np.nan_to_num(lv, nan=-1e9) - 0.02)
        shore = self.near_water(X, Y, 2.5) & ~under
        sandy = self.sea_level is not None
        col = np.where(shore[..., None], _lerp(col, SAND if sandy else MUD, 0.75), col)
        col = np.where(under[..., None], np.asarray(SAND if sandy else BED) * 0.85, col)
        self.colours = np.clip(col, 0, 1)


def _runs(mask):
    """Index ranges [a, b] (inclusive) of each run of True, at least 2 long."""
    out, start = [], None
    for i, v in enumerate(list(mask) + [False]):
        if v and start is None:
            start = i
        elif not v and start is not None:
            if i - start >= 2:
                out.append((start, i - 1))
            start = None
    return out


def layout(sheet):
    """The scene's layout (Layout), worked out once per sheet and kept for the run."""
    key = json.dumps(sheet, sort_keys=True, default=str)
    if key not in _CACHE:
        _CACHE.clear()
        _CACHE[key] = Layout(sheet)
    return _CACHE[key]


def height_image(sheet, size=513):
    """The ground as a 16-bit height image (size x size, 0 = the block's base, 65535 = its top) and
    a colour-mix image (RGB 8-bit), as numpy arrays, for engines that build their own terrain.
    Returns (heights uint16, colours uint8, metres per step)."""
    L = layout(sheet)
    u = np.linspace(-L.W / 2, L.W / 2, size)
    v = np.linspace(-L.D / 2, L.D / 2, size)
    U, V = np.meshgrid(u, v)
    h = L.height_at(U, V)
    top = float(h.max())
    img = np.round(h / max(top, 1e-6) * 65535).astype(np.uint16)[::-1]
    cols = np.stack([L.height_at(U, V, L.colours[..., c]) for c in range(3)], axis=-1)
    return img, np.round(np.clip(cols, 0, 1) * 255).astype(np.uint8)[::-1], top / 65535


# --- Blender: shared bits -------------------------------------------------------------------

def slot(name):
    """The placeholder material of a slot ("asphalt", "bark", "leaves"...); the materials script
    fills each slot with the scene's style."""
    import bpy
    key = f"slot_{name}"
    mat = bpy.data.materials.get(key)
    if mat is None:
        mat = bpy.data.materials.new(key)
        mat["mg_slot"] = name
    return mat


def to_object(bm, name, slots, keys=None, smooth=False):
    """A bmesh as a part object with its slot materials (face material_index = slots' order), no
    bevel (scene pieces are game pieces), and any keys stored on it."""
    import bmesh
    import bpy
    from . import helpers as h
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    for sname in slots:
        me.materials.append(slot(sname))
    for p in me.polygons:
        p.use_smooth = smooth
    obj = bpy.data.objects.new(name, me)
    bpy.context.scene.collection.objects.link(obj)
    obj[h.NO_BEVEL_KEY] = True
    for k, v in (keys or {}).items():
        obj[k] = v
    return obj


def sweep(bm, pts, z, profile, mat=0, close=True):
    """A closed profile [(across, up)...] (counter-clockwise seen along the line) swept along the
    points pts (n, 2) at heights z (n,), kept upright, capped at both ends. Returns the rings."""
    pts = np.asarray(pts, dtype=float)
    n = len(pts)
    d = np.gradient(pts, axis=0)
    d /= np.maximum(1e-9, np.linalg.norm(d, axis=1))[:, None]
    left = np.stack([-d[:, 1], d[:, 0]], axis=1)
    rings = []
    for i in range(n):
        rings.append([bm.verts.new((pts[i, 0] + left[i, 0] * a, pts[i, 1] + left[i, 1] * a, z[i] + b))
                      for a, b in profile])
    m = len(profile)
    for i in range(n - 1):
        for k in range(m):
            f = bm.faces.new((rings[i][k], rings[i][(k + 1) % m], rings[i + 1][(k + 1) % m], rings[i + 1][k]))
            f.material_index = mat
    if close:
        f = bm.faces.new(list(reversed(rings[0])))
        f.material_index = mat
        f = bm.faces.new(rings[-1])
        f.material_index = mat
    return rings


def slab(bm, poly, top, bottom, mat=0):
    """A closed flat slab over a polygon (counter-clockwise points), from bottom to top."""
    poly = [tuple(p) for p in poly]
    area = sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(poly, poly[1:] + poly[:1]))
    if area < 0:
        poly = poly[::-1]
    up = [bm.verts.new((x, y, top)) for x, y in poly]
    lo = [bm.verts.new((x, y, bottom)) for x, y in poly]
    bm.faces.new(up).material_index = mat
    bm.faces.new(list(reversed(lo))).material_index = mat
    n = len(poly)
    for i in range(n):
        bm.faces.new((lo[i], lo[(i + 1) % n], up[(i + 1) % n], up[i])).material_index = mat


# --- Blender: the ground, water, routes and surfaces --------------------------------------

def build_ground(sheet):
    """The ground as one closed block: the height grid on top, soil sides down to Z = 0, a flat
    bottom; colours per face corner (grass, rock, sand, soil) in the colour attribute "Col"."""
    import bmesh
    L = layout(sheet)
    bm = bmesh.new()
    H = L.H
    grid = [[bm.verts.new((float(L.xs[i]), float(L.ys[j]), float(H[j, i]))) for i in range(L.nx)] for j in range(L.ny)]
    faces = []
    for j in range(L.ny - 1):
        for i in range(L.nx - 1):
            # the diagonal follows the terrain (the lower pair joined), so ridges are not sawn
            a, b, c, d = grid[j][i], grid[j][i + 1], grid[j + 1][i + 1], grid[j + 1][i]
            if abs(H[j, i] - H[j + 1, i + 1]) <= abs(H[j, i + 1] - H[j + 1, i]):
                faces.append(((a, b, c), (j, i)))
                faces.append(((a, c, d), (j, i)))
            else:
                faces.append(((a, b, d), (j, i)))
                faces.append(((b, c, d), (j, i)))
    layer = bm.faces.layers.int.new("cell")
    for vs, cell in faces:
        f = bm.faces.new(vs)
        f[layer] = cell[0] * L.nx + cell[1] + 1
    edge = [grid[0][i] for i in range(L.nx)] + [grid[j][L.nx - 1] for j in range(1, L.ny)] + \
           [grid[L.ny - 1][i] for i in range(L.nx - 2, -1, -1)] + [grid[j][0] for j in range(L.ny - 2, 0, -1)]
    low = [bm.verts.new((v.co.x, v.co.y, 0.0)) for v in edge]
    n = len(edge)
    for k in range(n):
        bm.faces.new((edge[k], low[k], low[(k + 1) % n], edge[(k + 1) % n]))
    bm.faces.new(list(reversed(low)))
    obj = to_object(bm, "ground", ["ground"], {"mg_scene_piece": "ground"}, smooth=sheet.get("style") != "lowpoly")
    _ground_colours(obj, L)
    return obj


def _ground_colours(obj, L):
    me = obj.data
    attr = me.color_attributes.new("Col", "FLOAT_COLOR", "CORNER")
    nl, npoly, nv = len(me.loops), len(me.polygons), len(me.vertices)
    loop_vert = np.zeros(nl, dtype=np.int64)
    me.loops.foreach_get("vertex_index", loop_vert)
    starts = np.zeros(npoly, dtype=np.int64)
    totals = np.zeros(npoly, dtype=np.int64)
    me.polygons.foreach_get("loop_start", starts)
    me.polygons.foreach_get("loop_total", totals)
    co = np.zeros(nv * 3)
    me.vertices.foreach_get("co", co)
    co = co.reshape(-1, 3)
    cells = me.attributes.get("cell")
    cell_of = np.zeros(npoly, dtype=np.int64)
    if cells is not None:
        cells.data.foreach_get("value", cell_of)
    poly_of_loop = np.repeat(np.arange(npoly), totals)
    order = np.argsort(np.repeat(starts, totals) + np.concatenate([np.arange(t) for t in totals]))
    poly_of_loop = poly_of_loop[order]
    p = co[loop_vert]
    i = np.clip(np.round((p[:, 0] - L.xs[0]) / L.dx).astype(int), 0, L.nx - 1)
    j = np.clip(np.round((p[:, 1] - L.ys[0]) / L.dy).astype(int), 0, L.ny - 1)
    lin = _srgb_to_linear(L.colours.reshape(-1, 3))
    top = lin[j * L.nx + i]
    skirt = _srgb_to_linear(SKIRT)[None, :] * (0.75 + 0.25 * np.clip(p[:, 2] / max(1.0, L.base), 0, 1))[:, None]
    rgb = np.where((cell_of[poly_of_loop] > 0)[:, None], top, skirt)
    if L.sheet.get("style") == "lowpoly":  # one colour per face: the flat-colour look
        sums = np.zeros((npoly, 3))
        np.add.at(sums, poly_of_loop, rgb)
        rgb = (sums / totals[:, None])[poly_of_loop]
    out = np.concatenate([rgb, np.ones((nl, 1))], axis=1)
    attr.data.foreach_set("color", out.reshape(-1).astype(np.float32))
    me.color_attributes.active_color = attr
    if cells is not None:
        me.attributes.remove(cells)


def build_water(sheet):
    """Every water surface as a thin closed slab at its level: rivers (stepping down along their
    flow), lakes, the sea. Returns None when the scene has no water."""
    import bmesh
    L = layout(sheet)
    if not (L.rivers or L.lakes or L.sea_level is not None):
        return None
    bm = bmesh.new()
    for r in L.rivers:
        hw = r["width"] / 2 + 0.6
        sweep(bm, r["points"], r["level"], [(-hw, -WATER_SLAB), (hw, -WATER_SLAB), (hw, 0.0), (-hw, 0.0)][::-1])
    for lk in L.lakes:
        R = lk["radius"] + 0.6
        ang = np.linspace(0, 2 * np.pi, 40, endpoint=False)
        poly = [(lk["at"][0] + R * math.cos(a), lk["at"][1] + R * math.sin(a)) for a in ang]
        slab(bm, poly, lk["level"], lk["level"] - WATER_SLAB)
    if L.sea_level is not None:
        slab(bm, [(-L.W / 2, -L.D / 2), (L.W / 2, -L.D / 2), (L.W / 2, L.D / 2), (-L.W / 2, L.D / 2)],
             L.sea_level, L.sea_level - WATER_SLAB)
    obj = to_object(bm, "water", ["water"], {"mg_scene_piece": "water"}, smooth=False)
    from . import helpers as h
    h.attach(obj, "ground")
    return obj


SURFACE_SLOTS = ["asphalt", "cobbles", "gravel", "dirt", "kerb", "paving", "play_surface", "line"]


def build_routes(sheet):
    """Every route's surface: the carriageway or path as a slab swept along its line a few cm above
    the flattened ground, kerbs and pavements beside a street, stopped where it meets a route before
    it and where it goes onto a bridge. Returns None when there are no routes."""
    import bmesh
    L = layout(sheet)
    if not L.routes:
        return None
    bm = bmesh.new()
    for rec in L.routes:
        info, hw = rec["info"], rec["hw"]
        top = info["top"] - rec["priority_drop"]
        mat = SURFACE_SLOTS.index(info["surface"])
        for a, b in rec["runs"]:
            pts, z = rec["points"][a:b + 1], rec["z"][a:b + 1]
            prof = [(-hw, -0.25), (hw, -0.25), (hw, top), (-hw, top)]
            sweep(bm, pts, z, prof, mat)
            if info["surface"] == "asphalt" and hw > 2.5 and len(pts) > 4:  # a dashed centre line
                _dashes(bm, pts, z + top, SURFACE_SLOTS.index("line"))
        for a, b in rec["side_runs"]:
            pts, z = rec["points"][a:b + 1], rec["z"][a:b + 1]
            kerb_top = top + info["kerb"]
            out = hw + info["pavement"]
            for sign in (1, -1):
                lo, hi = sorted((sign * (hw - 0.02), sign * out))
                prof = [(lo, -0.25), (hi, -0.25), (hi, kerb_top), (lo, kerb_top)]
                sweep(bm, pts, z, prof, SURFACE_SLOTS.index("paving"))
                k0, k1 = sorted((sign * (hw - 0.02), sign * (hw + 0.13)))
                sweep(bm, pts, z, [(k0, kerb_top), (k1, kerb_top), (k1, kerb_top + 0.012), (k0, kerb_top + 0.012)],
                      SURFACE_SLOTS.index("kerb"))
    obj = to_object(bm, "routes", SURFACE_SLOTS, {"mg_scene_piece": "routes"})
    from . import helpers as h
    h.attach(obj, "ground")
    return obj


def _dashes(bm, pts, z, mat, dash=3.0, gap=6.0):
    s = np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(pts, axis=0), axis=1))])
    t = 2.0
    while t + dash < s[-1] - 2.0:
        sel = (s >= t) & (s <= t + dash)
        if sel.sum() >= 2:
            sweep(bm, pts[sel], z[sel], [(-0.06, -0.004), (0.06, -0.004), (0.06, 0.012), (-0.06, 0.012)], mat)
        t += dash + gap


def build_surfaces(sheet):
    """The paved, asphalt and rubber surfaces laid on the zones that have one (a plaza, a car park,
    a playground's soft fall surface). Returns None when no zone has a surface."""
    import bmesh
    L = layout(sheet)
    todo = [z for z in L.zones if ZONES.get(z["kind"], {}).get("surface") and z["level"] is not None]
    if not todo:
        return None
    bm = bmesh.new()
    for z in todo:
        info = ZONES[z["kind"]]
        slab(bm, z["poly"].tolist(), z["level"] + info["top"], z["level"] - 0.2, SURFACE_SLOTS.index(info["surface"]))
        if z["kind"] == "car_park":
            _bay_lines(bm, z, info["top"])
    obj = to_object(bm, "surfaces", SURFACE_SLOTS, {"mg_scene_piece": "surfaces"})
    from . import helpers as h
    h.attach(obj, "ground")
    return obj


def _bay_lines(bm, zone, top):
    """White bay lines along the long side of a car park, 2.5 m apart, 5 m deep."""
    poly = zone["poly"]
    lo, hi = poly.min(axis=0), poly.max(axis=0)
    z = zone["level"] + top
    x = lo[0] + 1.0
    while x < hi[0] - 1.0:
        for y0, y1 in ((lo[1] + 0.5, lo[1] + 5.0), (hi[1] - 5.0, hi[1] - 0.5)):
            if y1 - y0 > 2.0:
                slab(bm, [(x - 0.05, y0), (x + 0.05, y0), (x + 0.05, y1), (x - 0.05, y1)], z + 0.012, z - 0.005,
                     SURFACE_SLOTS.index("line"))
        x += 2.5


# --- Blender: the assembly ------------------------------------------------------------------

def _placed_script(here, slot, file):
    """A placed model's own assembly or materials script (placed/<slot>/<file> beside the scene's),
    loaded as a module; None when the model has none."""
    import importlib.util
    import os
    if not here:
        return None
    path = os.path.join(os.path.dirname(os.path.abspath(here)), "placed", slot, file)
    if not os.path.isfile(path):
        return None
    spec = importlib.util.spec_from_file_location(f"mg_placed_{slot}_{file[:-3]}", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _own_parts(slot, b, parts):
    """({the model's own part name: the scene's part}, {own name: the scene's name}) for a placed model."""
    names = b.get("parts") or {}
    if not names:  # a sheet written before the names were kept: by the slot's prefix
        names = {(n[len(slot) + 1:] if n != slot else slot): n for n in parts if n == slot or n.startswith(slot + "_")}
    return {own: parts[name] for own, name in names.items() if name in parts}, names


def _assemble_placed(here, slot, b, parts):
    """Run a placed model's own assembly on its parts, built about the origin as in a model of its
    own, and give back every object of it (those its assembly made too). The names its parts are
    declared attached to become the scene's names for them."""
    import bpy
    from . import helpers as h
    own, names = _own_parts(slot, b, parts)
    before = set(bpy.data.objects)
    module = _placed_script(here, slot, "assembly.py")
    if module is not None and own:
        module.assemble(own)
    objs = list(own.values()) + [o for o in bpy.data.objects if o not in before and o.type == "MESH"]
    for o in objs:
        tied = [n for n in (o.get(h.ATTACH_KEY) or "").split(",") if n]
        if tied:
            o[h.ATTACH_KEY] = ",".join(names.get(n, n) for n in tied)
    return objs


def assemble_scene(sheet, parts, here):
    """Place every piece the parts made (copies share their part's mesh), stand each on the ground
    under it, light the scene, and write the report the path's checks read (path_report.json)."""
    import os
    import bpy
    from . import forms, helpers as h
    L = layout(sheet)
    groups = {}
    for p in L.placements:
        groups.setdefault(p["mesh"], []).append(p)
    unused = [name for name in parts if name.startswith(("tree_", "bush_", "rock_", "grass_", "flower_", "prop_",
                                                          "log", "stump")) and name not in groups]
    for name in unused:  # a piece nothing was placed for (no room for it) leaves the scene
        obj = parts.get(name)
        if obj is not None:
            bpy.data.objects.remove(obj, do_unlink=True)
            parts.pop(name, None)
    standing = _standing_bvh([parts.get(n) for n in ("ground", "routes", "surfaces", "bridges") if parts.get(n)])
    placed = []
    for name, rows in groups.items():
        obj = parts.get(name)
        if obj is None:
            continue
        objs = [obj] + forms.copies(obj, [{"at": (r["at"][0], r["at"][1], 0.0)} for r in rows[1:]])
        for o, p in zip(objs, rows):
            o.location = (p["at"][0], p["at"][1], 0.0)
            o.rotation_euler = (0.0, 0.0, math.radians(p.get("rotation_deg", 0.0)))
            s = p.get("scale", 1.0)
            o.scale = (s, s, s)
            for under in ("ground", "surfaces", "routes", "boundary"):  # standing on or set into these
                h.attach(o, under)
            placed.append((o, p))
    report_rows = _drop(placed, standing)
    from mathutils import Matrix
    for i, b in enumerate(sheet.get("buildings") or []):
        slot = f"building_{i}"
        pad = next((p for p in L.pads if p["kind"] == "building" and p["index"] == i), None)
        level = pad["level"] if pad else float(L.height_at(*b["at"]))
        objs = _assemble_placed(here, slot, b, parts)
        bpy.context.view_layer.update()
        move = (Matrix.Translation((b["at"][0], b["at"][1], level))
                @ Matrix.Rotation(math.radians(b.get("rotation_deg", 0.0)), 4, "Z"))
        for o in objs:
            if o.parent is None or o.parent not in objs:  # a part carried by another follows it
                o.matrix_world = move @ o.matrix_world
            h.attach(o, "ground")
    for name in ("water", "routes", "surfaces", "boundary", "bridges"):
        if parts.get(name):
            h.attach(parts[name], "ground")
    outdoor_light(sheet)
    bpy.context.view_layer.update()
    report = scene_report(sheet, parts, report_rows, standing)
    report["folder"] = os.path.dirname(os.path.abspath(here))
    with open(os.path.join(os.path.dirname(here), "path_report.json"), "w", encoding="utf-8") as f:
        json.dump(report, f, indent=1, default=float)
    return report


def _standing_bvh(objs):
    """One BVH of the surfaces things stand on (ground, routes, paved surfaces, bridge decks)."""
    from mathutils.bvhtree import BVHTree
    verts, polys = [], []
    for obj in objs:
        mw = obj.matrix_world
        base = len(verts)
        verts += [mw @ v.co for v in obj.data.vertices]
        polys += [tuple(base + i for i in p.vertices) for p in obj.data.polygons]
    return BVHTree.FromPolygons(verts, polys) if polys else None


def surface_z(bvh, x, y, fallback=0.0):
    """The height of the topmost standing surface at (x, y)."""
    from mathutils import Vector
    if bvh is None:
        return fallback
    hit = bvh.ray_cast(Vector((x, y, 10000.0)), Vector((0.0, 0.0, -1.0)))
    return float(hit[0].z) if hit[0] is not None else fallback


def _footprint(obj, n=3):
    """World (x, y) points over an object's base (its mesh's bounds under its turn and scale)."""
    from mathutils import Vector
    bb = [Vector(c) for c in obj.bound_box]
    lo = Vector((min(c.x for c in bb), min(c.y for c in bb), min(c.z for c in bb)))
    hi = Vector((max(c.x for c in bb), max(c.y for c in bb), max(c.z for c in bb)))
    a = obj.rotation_euler.z
    s = obj.scale.x
    c, sn = math.cos(a), math.sin(a)
    out = []
    for i in range(n):
        for j in range(n):
            px = (lo.x + (hi.x - lo.x) * i / (n - 1)) * s
            py = (lo.y + (hi.y - lo.y) * j / (n - 1)) * s
            out.append((obj.location.x + px * c - py * sn, obj.location.y + px * sn + py * c))
    return out, lo.z * s, (hi.z - lo.z) * s


def _drop(placed, bvh):
    """Stand every placed piece on the surface under it: its base on the lowest point under its
    footprint, rocks then sunk a share of their height. Returns the rows the report keeps."""
    rows = []
    for o, p in placed:
        foot, base, height = _footprint(o, 4 if p["kind"] in ("prop", "item") else 3)
        centre = surface_z(bvh, o.location.x, o.location.y)
        under = [surface_z(bvh, x, y, centre) for x, y in foot]
        low = min(under)
        sink = float(p.get("sink", 0.0)) * height
        if p["kind"] in ("tree", "bush", "grass", "flower"):
            low = min(low, centre) - 0.02  # a trunk or stems go a little into the ground
        o.location.z = low - base - sink
        rows.append({"name": o.name, "mesh": p["mesh"], "kind": p["kind"], "what": p.get("what"),
                     "at": [round(o.location.x, 3), round(o.location.y, 3)],
                     "rotation_deg": round(p.get("rotation_deg", 0.0), 2), "scale": round(p.get("scale", 1.0), 3),
                     "radius": round(p.get("radius", 0.5), 3), "height": round(height, 3),
                     "base_z": round(low - sink, 4), "ground_centre": round(centre, 4),
                     "ground_spread": round(max(under) - low, 4), "gap": round(low - sink - centre, 4),
                     "sink_share": round(sink / height, 4) if height > 0 else 0.0})
    return rows


# --- Blender: light ---------------------------------------------------------------------------

def outdoor_light(sheet):
    """Daylight for a scene: a sun 42 degrees up from the front left and a blue sky, the rig's
    outdoor studio (rig.add_outdoor_light). The scene is marked, so every later render of the saved
    model is lit the same way."""
    from . import rig
    elevation = float(sheet.get("sun_elevation_deg", rig.SUN_DEFAULT[0]))
    azimuth = float(sheet.get("sun_azimuth_deg", rig.SUN_DEFAULT[1]))
    rig.mark_outdoor(elevation, azimuth)
    return rig.add_outdoor_light(elevation, azimuth)


# --- Blender: the report ----------------------------------------------------------------------

def _unique_meshes(objs):
    seen, tris = set(), 0
    for o in objs:
        if o.data.name in seen:
            continue
        seen.add(o.data.name)
        tris += sum(len(p.vertices) - 2 for p in o.data.polygons)
    return seen, tris


def scene_report(sheet, parts, rows, bvh):
    """What the scene's checks need measured inside Blender (path_report.json)."""
    import bpy
    from . import helpers as h
    L = layout(sheet)
    objs = [o for o in bpy.context.scene.objects if o.type == "MESH" and o.get(h.PART_KEY)]
    meshes, unique_tris = _unique_meshes(objs)
    ground = parts.get("ground")
    route_gaps = []
    if parts.get("routes") and ground is not None:
        gb = _standing_bvh([ground])
        rb = _standing_bvh([parts["routes"]])
        for rec in L.routes:
            for a, b in rec["runs"]:
                for i in range(a, b + 1, 4):
                    x, y = rec["points"][i]
                    top = surface_z(rb, x, y, None)
                    under = surface_z(gb, x, y, None)
                    if top is not None and under is not None:
                        route_gaps.append(round(top - under, 4))
    surface_gaps = []
    if parts.get("surfaces") and ground is not None:
        gb = _standing_bvh([ground])
        sb = _standing_bvh([parts["surfaces"]])
        for z in L.zones:
            if z["level"] is None:
                continue
            for x, y in z["poly"].mean(axis=0)[None, :].tolist() + (z["poly"] * 0.8 + z["poly"].mean(axis=0) * 0.2).tolist():
                top, under = surface_z(sb, x, y, None), surface_z(gb, x, y, None)
                if top is not None and under is not None:
                    surface_gaps.append(round(top - under, 4))
    buildings = []
    for i, b in enumerate(sheet.get("buildings") or []):
        foot = rect_polygon(b["at"], b["size"][:2], b.get("rotation_deg", 0.0))
        zs = [surface_z(bvh, x, y) for x, y in foot + [b["at"]]]
        buildings.append({"index": i, "spread": round(max(zs) - min(zs), 4), "at": b["at"], "size": b["size"]})
    trees = {}
    for name, obj in parts.items():
        info = obj.get("mg_tree") if obj is not None else None
        if info:
            trees[name] = json.loads(info)
    pieces = {}
    for name, obj in parts.items():
        info = obj.get("mg_piece") if obj is not None else None
        if info:
            pieces[name] = json.loads(info)
    rivers = [{"levels": [round(float(v), 4) for v in r["level"][::max(1, len(r["level"]) // 60)]],
               "falls": bool(np.all(np.diff(r["level"]) <= 1e-9))} for r in L.rivers]
    lakes = []
    for lk in L.lakes:
        d = np.hypot(L.X - lk["at"][0], L.Y - lk["at"][1])
        inside = d <= lk["radius"]
        lakes.append({"at": list(lk["at"]), "level": lk["level"],
                      "highest_ground_inside": float(L.H[inside].max()) if inside.any() else None})
    ground_min = None
    if ground is not None:
        ground_min = min(v.co.z for v in ground.data.vertices)
    landmark = sheet.get("landmark") or {}
    return {
        "folder": None, "style": sheet.get("style"), "size": [L.W, L.D], "area": L.W * L.D,
        "objects": len(objs), "meshes": len(meshes), "unique_triangles": unique_tris,
        "placed": rows, "buildings": buildings, "trees": trees, "pieces": pieces,
        "route_gaps": route_gaps, "surface_gaps": surface_gaps, "rivers": rivers, "lakes": lakes,
        "ground": {"min_z": ground_min, "closed_sides": ground is not None and ground_min is not None and ground_min <= 1e-6,
                   "base": L.base},
        "landmark": landmark, "coverage": coverage(L), "styles": sorted({str(o.get("mg_style") or sheet.get("style"))
                                                                         for o in objs}),
        "notes": L.notes,
    }


def coverage(L):
    """The share of the ground the scene's pieces cover seen from above: crowns, props, buildings,
    routes and surfaces."""
    area = 0.0
    for p in L.placements:
        r = p.get("crown", p.get("radius", 0.4)) * p.get("scale", 1.0)
        area += math.pi * r * r * (0.75 if p["kind"] == "tree" else 1.0)
    for b in L.sheet.get("buildings") or []:
        area += b["size"][0] * b["size"][1]
    for rec in L.routes:
        area += float(rec["s"][-1]) * 2 * rec["total"]
    for z in L.zones:
        if ZONES.get(z["kind"], {}).get("surface"):
            area += float(z["mask"].sum()) * L.dx * L.dy
    return round(min(1.0, area / (L.W * L.D)), 4)


# --- Blender: materials ---------------------------------------------------------------------

def ground_material(style, name="ground"):
    """The ground's colours (the "Col" attribute) under a matte surface; a realistic scene adds a
    fine light-and-dark grain and a soft bump, so near grass and rock do not read as flat paint."""
    import bpy
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nt = mat.node_tree
    bsdf = next(n for n in nt.nodes if n.type == "BSDF_PRINCIPLED")
    attr = nt.nodes.new("ShaderNodeVertexColor")
    attr.layer_name = "Col"
    bsdf.inputs["Roughness"].default_value = 0.95
    if style == "lowpoly":
        nt.links.new(attr.outputs["Color"], bsdf.inputs["Base Color"])
        return mat
    noise = nt.nodes.new("ShaderNodeTexNoise")
    noise.inputs["Scale"].default_value = 3.0
    noise.inputs["Detail"].default_value = 8.0
    coord = nt.nodes.new("ShaderNodeTexCoord")
    nt.links.new(coord.outputs["Object"], noise.inputs["Vector"])
    shade = nt.nodes.new("ShaderNodeMapRange")
    shade.inputs["To Min"].default_value = 0.82
    shade.inputs["To Max"].default_value = 1.12
    nt.links.new(noise.outputs["Fac"], shade.inputs["Value"])
    mix = nt.nodes.new("ShaderNodeMix")
    mix.data_type = "RGBA"
    mix.blend_type = "MULTIPLY"
    mix.inputs["Factor"].default_value = 1.0
    nt.links.new(attr.outputs["Color"], mix.inputs[6])
    comb = nt.nodes.new("ShaderNodeCombineColor")
    for k in range(3):
        nt.links.new(shade.outputs["Result"], comb.inputs[k])
    nt.links.new(comb.outputs["Color"], mix.inputs[7])
    nt.links.new(mix.outputs[2], bsdf.inputs["Base Color"])
    bump = nt.nodes.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value = 0.25
    fine = nt.nodes.new("ShaderNodeTexNoise")
    fine.inputs["Scale"].default_value = 40.0
    nt.links.new(coord.outputs["Object"], fine.inputs["Vector"])
    nt.links.new(fine.outputs["Fac"], bump.inputs["Height"])
    nt.links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])
    return mat


def _flat(color, roughness=0.8, name="flat", metallic=0.0):
    from . import materials as m
    mat = m.matte(color=color, roughness=roughness, name=name)
    if metallic:
        bsdf = next(n for n in mat.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
        bsdf.inputs["Metallic"].default_value = metallic
    return mat


def slot_materials(style, sheet):
    """One material per slot for the scene's style: "realistic" uses ModelGen's patterned materials,
    "lowpoly" plain flat colours. Leaves and bark take their species' colours (slot leaves_<species>,
    bark_<species>)."""
    from . import materials as m
    real = style != "lowpoly"
    play = sheet.get("play_colours") or {}
    out = {
        "asphalt": m.concrete(color=(0.2, 0.2, 0.21), roughness=0.9, stains=0.12, name="asphalt") if real else
        _flat((0.24, 0.24, 0.26), name="asphalt"),
        "cobbles": m.stone(color=(0.46, 0.43, 0.39), mottle=0.3, scale=6.0, name="cobbles") if real else
        _flat((0.5, 0.47, 0.42), name="cobbles"),
        "gravel": m.stone(color=(0.66, 0.6, 0.5), mottle=0.18, scale=14.0, name="gravel") if real else
        _flat((0.7, 0.64, 0.52), name="gravel"),
        "dirt": m.stone(color=(0.5, 0.39, 0.27), mottle=0.2, scale=5.0, name="dirt") if real else
        _flat((0.52, 0.4, 0.28), name="dirt"),
        "kerb": m.concrete(color=(0.68, 0.67, 0.64), name="kerb") if real else _flat((0.72, 0.71, 0.68), name="kerb"),
        "paving": m.stone(color=(0.64, 0.6, 0.55), mottle=0.12, scale=3.0, name="paving") if real else
        _flat((0.68, 0.64, 0.58), name="paving"),
        "play_surface": m.rubber(color=tuple(play.get("surface", (0.62, 0.24, 0.16))), roughness=0.85,
                                 name="play_surface"),
        "line": _flat((0.92, 0.92, 0.88), 0.6, name="line"),
        "water": _water(real),
        "wood": m.wood(color=(0.5, 0.33, 0.18), name="wood") if real else _flat((0.55, 0.36, 0.2), name="wood"),
        "wood_grey": m.wood(color=(0.52, 0.48, 0.42), name="wood_grey") if real else _flat((0.55, 0.5, 0.44),
                                                                                              name="wood_grey"),
        "metal": m.painted(color=(0.12, 0.14, 0.13), roughness=0.45, wear=0.15, name="metal_dark"),
        "steel": m.brushed_metal(color=(0.7, 0.71, 0.72), roughness=0.35, name="steel"),
        "play_frame": m.painted(color=tuple(play.get("frame", (0.13, 0.42, 0.22))), roughness=0.4, wear=0.1,
                                name="play_frame"),
        "play_accent": m.plastic(color=tuple(play.get("accent", (0.92, 0.66, 0.08))), roughness=0.35,
                                 name="play_accent"),
        "play_blue": m.plastic(color=tuple(play.get("panel", (0.12, 0.36, 0.7))), roughness=0.35, name="play_blue"),
        "rubber": m.rubber(name="rubber"),
        "chain": m.brushed_metal(color=(0.6, 0.6, 0.6), roughness=0.4, name="chain"),
        "stone": m.stone(color=(0.58, 0.55, 0.5), mottle=0.3, scale=3.0, name="stone") if real else
        _flat((0.6, 0.57, 0.52), name="stone"),
        "brick": m.brick(name="brick") if real else _flat((0.6, 0.3, 0.22), name="brick"),
        "rock": m.stone(color=(0.5, 0.48, 0.45), mottle=0.35, scale=2.0, name="rock") if real else
        _flat((0.55, 0.53, 0.5), name="rock"),
        "concrete": m.concrete(name="concrete") if real else _flat((0.66, 0.65, 0.62), name="concrete"),
        "lamp": m.lamp(color=(1.0, 0.95, 0.85), glow=0.0, name="lamp_glass"),
        "glass": m.window_glass(name="shelter_glass"),
        "canvas_a": m.fabric(color=(0.72, 0.16, 0.14), name="canvas_red") if real else _flat((0.75, 0.2, 0.16),
                                                                                              name="canvas_red"),
        "canvas_b": m.fabric(color=(0.9, 0.88, 0.82), name="canvas_white") if real else _flat((0.92, 0.9, 0.84),
                                                                                                 name="canvas_white"),
        "sign": m.painted(color=(0.1, 0.3, 0.6), roughness=0.4, wear=0.05, name="sign_face"),
        "hydrant": m.painted(color=(0.72, 0.1, 0.08), roughness=0.4, wear=0.2, name="hydrant_red"),
        "hedge": m.foliage(color=(0.17, 0.33, 0.12), name="hedge") if real else _flat((0.2, 0.4, 0.15), name="hedge"),
        "flower_a": _flat((0.85, 0.75, 0.15), 0.6, name="flower_yellow"),
        "flower_b": _flat((0.75, 0.2, 0.45), 0.6, name="flower_pink"),
        "flower_c": _flat((0.92, 0.92, 0.9), 0.6, name="flower_white"),
        "grass_blade": m.foliage(color=(0.3, 0.46, 0.15), variation=0.2, name="grass_blade") if real else
        _flat((0.33, 0.5, 0.17), name="grass_blade"),
        "paint_white": m.painted(color=(0.92, 0.92, 0.9), roughness=0.5, wear=0.1, name="paint_white"),
        "stand_in": _flat((0.82, 0.8, 0.76), 0.8, name="stand_in"),
        "stub_roof": _flat((0.5, 0.26, 0.2), 0.8, name="stub_roof"),
    }
    for name, spec in (sheet.get("species") or {}).items():
        leaf, bark = tuple(spec["leaf"]), tuple(spec["bark"])
        out[f"leaves_{name}"] = m.foliage(color=leaf, variation=0.35, name=f"leaves_{name}") if real else \
            _flat(leaf, 0.85, name=f"leaves_{name}")
        out[f"bark_{name}"] = m.stone(color=bark, mottle=0.35 if name == "birch" else 0.2, scale=8.0,
                                      name=f"bark_{name}") if real else _flat(bark, 0.9, name=f"bark_{name}")
    out["leaves_bush"] = m.foliage(color=(0.2, 0.36, 0.13), variation=0.35, name="leaves_bush") if real else \
        _flat((0.22, 0.4, 0.15), 0.85, name="leaves_bush")
    out["bark_bush"] = _flat((0.3, 0.25, 0.2), 0.9, name="bark_bush")
    return out


def _water(real):
    from . import materials as m
    mat = m.matte(color=(0.05, 0.17, 0.2) if real else (0.18, 0.42, 0.55), roughness=0.04 if real else 0.3,
                  name="water")
    bsdf = next(n for n in mat.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
    for key in ("Specular IOR Level", "Specular"):
        if key in bsdf.inputs:
            bsdf.inputs[key].default_value = 0.6
            break
    return mat


def apply_materials(sheet, parts, here=None):
    """Fill every slot of every part with the scene's style; the ground takes its colours; a placed
    model (a building, a vehicle, a prop) is coloured by its own path's materials script."""
    from . import materials as m
    style = sheet.get("style", "realistic")
    mats = slot_materials(style, sheet)
    ground_mat = ground_material(style)
    coloured = set()
    for i, b in enumerate(sheet.get("buildings") or []):
        slot = f"building_{i}"
        own, names = _own_parts(slot, b, parts)
        module = _placed_script(here, slot, "materials.py")
        if module is not None and own:
            module.apply(own)
            coloured |= {names[n] for n in own}
    for name, objs in parts.items():
        for obj in objs:
            obj["mg_style"] = style
            if name == "ground":
                m.assign(obj, ground_mat)
                continue
            if name in coloured:
                continue
            if name.startswith("building_"):
                if not any(s and s.get("mg_slot") for s in obj.data.materials):
                    m.assign(obj, mats["stand_in"])
                continue
            for s in list(obj.data.materials):
                key = s.get("mg_slot") if s is not None else None
                if key and key in mats:
                    m.assign_slot(obj, key, mats[key])
            if style == "lowpoly":
                for p in obj.data.polygons:
                    p.use_smooth = False
            elif name.startswith(("tree_", "bush_")):  # leaf masses and bark shade soft, not chipped
                obj.data.shade_smooth()
                for key in ("sharp_edge", "sharp_face", "custom_normal"):
                    if obj.data.attributes.get(key) is not None:
                        obj.data.attributes.remove(obj.data.attributes[key])
                if getattr(obj.data, "has_custom_normals", False):
                    import bpy
                    with bpy.context.temp_override(object=obj, active_object=obj):
                        bpy.ops.mesh.customdata_custom_splitnormals_clear()
