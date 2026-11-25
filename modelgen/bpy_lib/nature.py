"""Trees, bushes, rocks, grass and flowers for a scene, and where every piece of a scene goes
(OBJECTS_PLAN.md, Stage 2). Used as `from bpy_lib import nature`.

Trees are grown, not drawn: branches grow from the trunk toward points scattered inside the
species' crown shape (space colonisation, after Runions et al.), their thickness follows the pipe
rule, and the crown is clusters of leaf masses on the branch tips, never one ball. Every leaf mass
and every branch shares a vertex with the branch it grows from, so a tree is one connected piece.

The maths (place, grow_tree, clusters) is plain numpy and runs outside Blender too; the functions
that make objects need Blender. The species table (modelgen/species.yaml) comes in the sheet.
"""

import json
import math

import numpy as np

# how many different meshes each kind of piece has (copies of these fill the scene)
VARIANTS = {"tree": 3, "bush": 3, "rock": 4, "grass": 2, "flower": 3, "log": 1, "stump": 1}
VARIANTS_BACKGROUND = {"tree": 2, "bush": 2, "rock": 2, "grass": 1, "flower": 1, "log": 1, "stump": 1}
# what each scatter kind is: its footprint radius (m) for spacing, least spacing, steepest slope
PLANTS = {
    "bush": {"radius": 0.7, "spacing": 1.8, "slope": 32.0},
    "rock": {"radius": 0.6, "spacing": 1.4, "slope": 50.0},
    "boulder": {"radius": 1.2, "spacing": 3.5, "slope": 50.0},
    "grass": {"radius": 0.2, "spacing": 0.8, "slope": 38.0},
    "flower": {"radius": 0.2, "spacing": 0.7, "slope": 30.0},
    "log": {"radius": 1.4, "spacing": 4.0, "slope": 20.0},
    "stump": {"radius": 0.45, "spacing": 3.0, "slope": 25.0},
}
MAX_PIECES = 900       # placed pieces in a whole scene (the measuring after the build grows with them)
MAX_TREES = 260
TREE_SLOPE = 30.0
BUILDING_CLEAR = {"tree": 4.0, "bush": 2.0, "rock": 3.0, "grass": 1.0, "flower": 1.0, "log": 3.0, "stump": 3.0,
                  "prop": 3.0}


def _rng(seed, salt):
    return np.random.default_rng((int(seed) * 104729 + sum(ord(c) * (i + 3) for i, c in enumerate(salt))) % (2 ** 32))


def mid(r):
    return (float(r[0]) + float(r[1])) / 2


# --- where everything goes ---------------------------------------------------------------

class _Fields:
    """Grids over the scene for fast point tests: distance to the nearest route edge, to water,
    to a building; slope; the zone a point is in; whether a paved surface is there."""

    def __init__(self, L):
        from . import terrain as t
        X, Y = L.X, L.Y
        self.L = L
        big = 1e6
        route = np.full(X.shape, big)
        for rec in L.routes:
            d = t.nearest_on_line(X, Y, rec["points"], rec["s"])[0] - rec["total"]
            route = np.minimum(route, d)
        self.route = route
        water = np.full(X.shape, big)
        for r in L.rivers:
            water = np.minimum(water, t.nearest_on_line(X, Y, r["points"], r["s"])[0] - r["width"] / 2)
        for lk in L.lakes:
            water = np.minimum(water, np.hypot(X - lk["at"][0], Y - lk["at"][1]) - lk["radius"])
        if L.sea_level is not None:
            water = np.where(L.H < L.sea_level + 0.3, -1.0, water)
        self.water = water
        build = np.full(X.shape, big)
        for b in L.sheet.get("buildings") or []:
            poly = np.asarray(t.rect_polygon(b["at"], b["size"][:2], b.get("rotation_deg", 0.0)))
            d = t.polygon_distance(X, Y, poly)
            d = np.where(t.in_polygon(X, Y, poly), -1.0, d)
            build = np.minimum(build, d)
        for it in L.sheet.get("items") or []:
            if it["kind"] == "bridge":
                d = np.hypot(X - it["at"][0], Y - it["at"][1]) - it["span"] / 2 - 1.0
                build = np.minimum(build, d)
        self.build = build
        self.slope = L.slope_grid()
        surf = np.zeros(X.shape, dtype=bool)
        for z in L.zones:
            if t.ZONES.get(z["kind"], {}).get("surface"):
                surf |= z["mask"]
        self.surface = surf

    def at(self, grid, x, y):
        L = self.L
        i = int(round((x - L.xs[0]) / L.dx))
        j = int(round((y - L.ys[0]) / L.dy))
        i = min(L.nx - 1, max(0, i))
        j = min(L.ny - 1, max(0, j))
        return grid[j, i]


class _Hash:
    """A spatial hash of placed footprints, for spacing tests."""

    def __init__(self, size=4.0):
        self.size = size
        self.cells = {}

    def _key(self, x, y):
        return int(math.floor(x / self.size)), int(math.floor(y / self.size))

    def add(self, x, y, r, kind):
        self.cells.setdefault(self._key(x, y), []).append((x, y, r, kind))

    def clear(self, x, y, r, spacing, kind):
        reach = int(math.ceil((r + spacing + 8.0) / self.size))
        kx, ky = self._key(x, y)
        for i in range(kx - reach, kx + reach + 1):
            for j in range(ky - reach, ky + reach + 1):
                for ox, oy, orad, okind in self.cells.get((i, j), ()):
                    need = (spacing if okind == kind else 0.0) or (r + orad)
                    need = max(need, r + orad)
                    if (x - ox) ** 2 + (y - oy) ** 2 < need * need:
                        return False
        return True


def _face(nx, ny):
    """The turn (degrees) that makes a piece's front (-Y) face the direction (nx, ny)."""
    return math.degrees(math.atan2(-nx, ny)) + 180.0


def place(L):
    """Every placed piece of the scene: {"mesh", "kind", "what", "at", "rotation_deg", "scale",
    "radius", "crown", "sink"}. Largest first: the sheet's items, then furniture along the routes,
    then trees, bushes, rocks, grass and flowers per zone, each kind keeping its own distance, with
    clearings where a density noise is low; nothing on a route, in water, on a steep slope or near a
    building. Random turns; sizes 0.85 to 1.15."""
    from . import street, terrain as t
    sheet = L.sheet
    F = _Fields(L)
    H = _Hash()
    rng = _rng(L.seed, "place")
    out = []
    variants = VARIANTS_BACKGROUND if L.background else VARIANTS
    margin = 1.0
    for i, it in enumerate(sheet.get("items") or []):
        if it["kind"] == "bridge":
            continue
        size = street.SIZES.get(it["kind"], {})
        r = float(it.get("radius") or size.get("radius", 1.0))
        x, y = it["at"]
        out.append({"mesh": f"prop_{it['kind']}", "kind": "item", "what": it["kind"], "at": [x, y],
                    "rotation_deg": float(it.get("rotation_deg", 0.0)), "scale": 1.0, "radius": r, "sink": 0.0,
                    "item": i})
        H.add(x, y, r, "item")

    def ok_general(x, y, r, kind, slope, on_surface=False, clear_building=None, route_gap=None):
        if abs(x) > L.W / 2 - margin - r * 0.5 or abs(y) > L.D / 2 - margin - r * 0.5:
            return False
        if F.at(F.water, x, y) < r + 0.6:
            return False
        if F.at(F.route, x, y) < (r + 0.4 if route_gap is None else route_gap):
            return False
        if F.at(F.slope, x, y) > slope:
            return False
        if F.at(F.build, x, y) < (clear_building if clear_building is not None else BUILDING_CLEAR.get(kind, 3.0)) + r:
            return False
        if not on_surface and F.at(F.surface, x, y):
            return False
        return True

    # furniture along the routes: lamps, benches, bins, bollards, signs, hydrants
    for rule in sheet.get("furniture") or []:
        kind = rule["kind"]
        size = street.SIZES.get(kind, {})
        r = size.get("radius", 0.4)
        routes = [rec for rec in L.routes if rule.get("route") is None or rec["index"] == rule.get("route")]
        for rec in routes:
            every = float(rule.get("every", 20.0))
            sides = {"left": [1], "right": [-1], "both": [1, -1], "alternate": [1, -1]}.get(rule.get("side", "alternate"),
                                                                                         [1])
            s_end = float(rec["s"][-1])
            pos = every * (0.35 + 0.3 * rng.random())
            n = 0
            while pos < s_end - 2.0:
                k = int(np.searchsorted(rec["s"], pos))
                k = min(len(rec["points"]) - 2, max(1, k))
                p = rec["points"][k]
                d = rec["points"][k + 1] - rec["points"][k - 1]
                d = d / max(1e-9, np.linalg.norm(d))
                left = np.array([-d[1], d[0]])
                use = [sides[n % len(sides)]] if rule.get("side", "alternate") == "alternate" else sides
                for sgn in use:
                    off = rec["total"] + size.get("offset", 0.6) + r
                    x, y = (p + left * off * sgn).tolist()
                    # set beside its route by construction: it only must not stand on another route
                    if rec["on_bridge"][k] or not ok_general(x, y, r * 0.6, "prop", 18.0, on_surface=True,
                                                            clear_building=1.0, route_gap=0.0):
                        continue
                    if not H.clear(x, y, r, 0.0, "prop"):
                        continue
                    facing = -left * sgn  # toward the route
                    rot = _face(*facing) if size.get("faces_route", True) else float(rng.random() * 360)
                    out.append({"mesh": f"prop_{kind}", "kind": "prop", "what": kind, "at": [x, y],
                                "rotation_deg": rot, "scale": 1.0, "radius": r, "sink": 0.0})
                    H.add(x, y, r, "prop")
                    if kind == "bench" and rule.get("bins", True) and n % 2 == 0:
                        bx, by = (np.array([x, y]) + d * 1.3).tolist()
                        if ok_general(bx, by, 0.3, "prop", 18.0, True, 1.0, 0.0) and H.clear(bx, by, 0.3, 0.0, "prop"):
                            out.append({"mesh": "prop_bin", "kind": "prop", "what": "bin", "at": [bx, by],
                                        "rotation_deg": rot, "scale": 1.0, "radius": 0.3, "sink": 0.0})
                            H.add(bx, by, 0.3, "prop")
                n += 1
                pos += every * (0.88 + 0.24 * rng.random())

    # nature, per zone and on the open ground; trees first, then smaller things
    species = sheet.get("species") or {}
    jobs = []
    for zi, z in enumerate(L.zones):
        for sc in z.get("scatter") or []:
            jobs.append((sc, z["mask"], z["poly"]))
    open_mask = np.ones(L.X.shape, dtype=bool)
    for z in L.zones:
        open_mask &= ~z["mask"]
    for sc in sheet.get("scatter") or []:
        jobs.append((sc, open_mask, None))
    order = {"tree": 0, "boulder": 1, "log": 2, "stump": 3, "bush": 4, "rock": 5, "flower": 6, "grass": 7}
    jobs.sort(key=lambda j: order.get("tree" if j[0]["what"] in species else j[0]["what"], 8))
    trees = 0
    clear_noise = t.value_noise(L.X, L.Y, 22.0, _rng(L.seed, "clearings"))
    for sc, mask, poly in jobs:
        what = sc["what"]
        is_tree = what in species
        area = float(mask.sum()) * L.dx * L.dy
        if area <= 0:
            continue
        count = int(round(float(sc["density"]) * area / 100.0))
        if is_tree:
            spec = species[what]
            crown = mid(spec["crown_width"]) * mid(spec["height"]) / 2
            r = max(0.6, spec["trunk"] * 1.5)
            spacing = max(4.0, crown * 1.3) if sc.get("spacing") is None else float(sc["spacing"])
            count = min(count, MAX_TREES - trees)
            kind, slope = "tree", TREE_SLOPE
        else:
            info = PLANTS.get(what, PLANTS["bush"])
            r, spacing, slope = info["radius"], float(sc.get("spacing") or info["spacing"]), info["slope"]
            crown = r
            kind = "rock" if what == "boulder" else what
        count = min(count, MAX_PIECES - len(out))
        if count <= 0:
            continue
        idx = np.argwhere(mask)
        made, tries = 0, 0
        clump = what in ("grass", "flower", "bush")
        while made < count and tries < count * 40:
            tries += 1
            j, i = idx[int(rng.integers(len(idx)))]
            x = float(L.xs[i] + (rng.random() - 0.5) * L.dx)
            y = float(L.ys[j] + (rng.random() - 0.5) * L.dy)
            if poly is not None and not bool(t.in_polygon(np.array([x]), np.array([y]), poly)[0]):
                continue
            # clearings: density follows a slow noise, so woods have glades and grass grows in drifts
            gate = F.at(clear_noise, x, y)
            if rng.random() > t.smoothstep((gate - (0.25 if is_tree else 0.35)) / 0.35):
                continue
            if not ok_general(x, y, r, kind, slope):
                continue
            tag = "tree" if is_tree else what  # trees of any species keep the trees' distance
            if not H.clear(x, y, r, spacing, tag):
                continue
            # many species share the triangle budget: two meshes each when there are three or more
            n_tree = variants["tree"] if len(species) < 3 else min(2, variants["tree"])
            v = int(rng.integers(n_tree if is_tree else variants[kind]))
            mesh = f"tree_{what}_{v}" if is_tree else (f"{kind}_{v}" if kind not in ("log", "stump") else kind)
            if what == "boulder":
                mesh = f"rock_{variants['rock'] - 1}"
            scale = float(0.85 + 0.3 * rng.random())
            if what == "boulder":
                scale *= 1.8
            sink = 0.0
            if kind == "rock":
                sink = float(0.15 + 0.15 * rng.random())
            elif is_tree:
                sink = 0.012
            out.append({"mesh": mesh, "kind": "tree" if is_tree else kind, "what": what, "at": [x, y],
                        "rotation_deg": float(rng.random() * 360.0), "scale": round(scale, 3), "radius": r,
                        "crown": crown, "sink": sink, "spacing": spacing})
            H.add(x, y, r, tag)
            made += 1
            if is_tree:
                trees += 1
            if clump and made < count and rng.random() < 0.5:  # plants come in little groups
                for _ in range(int(rng.integers(1, 4))):
                    cx = x + float(rng.normal(0, spacing * 1.2))
                    cy = y + float(rng.normal(0, spacing * 1.2))
                    if made >= count or not ok_general(cx, cy, r, kind, slope) or not H.clear(cx, cy, r, spacing, what):
                        continue
                    if poly is not None and not bool(t.in_polygon(np.array([cx]), np.array([cy]), poly)[0]):
                        continue
                    v = int(rng.integers(variants[kind]))
                    out.append({"mesh": f"{kind}_{v}", "kind": kind, "what": what, "at": [cx, cy],
                                "rotation_deg": float(rng.random() * 360.0),
                                "scale": round(float(0.85 + 0.3 * rng.random()), 3), "radius": r, "crown": r,
                                "sink": 0.0, "spacing": spacing})
                    H.add(cx, cy, r, what)
                    made += 1
        if made < count * 0.5 and count >= 4:
            L.notes.append(f"only {made} of {count} {what} found room")
    return out


def meshes_used(placements):
    """The part names the placements need, in a stable order."""
    return sorted({p["mesh"] for p in placements})


# --- trees: the plain maths ---------------------------------------------------------------

def _envelope(spec, H, W, cb, rng, n):
    """n points scattered inside the crown's shape."""
    shape = spec["shape"]
    pts = []
    lobes = []
    depth = H - cb
    if shape in ("ellipsoid", "oval", "weeping", "flat_top", "umbrella"):
        if shape == "flat_top":
            centre, radii = (0.0, 0.0, H - depth * 0.32), (W / 2, W / 2, depth * 0.32)
        elif shape == "umbrella":
            centre, radii = (0.0, 0.0, H - depth * 0.4), (W / 2, W / 2, depth * 0.42)
        else:
            centre, radii = (0.0, 0.0, cb + depth / 2), (W / 2, W / 2, depth / 2)
        lobes.append((np.array(centre), np.array(radii) * 0.82))
        for _ in range(int(spec.get("lobes", 3))):
            a = rng.random() * 2 * math.pi
            off = np.array([math.cos(a) * radii[0] * 0.42, math.sin(a) * radii[1] * 0.42,
                            (rng.random() - 0.4) * radii[2] * 0.5])
            lobes.append((np.array(centre) + off, np.array(radii) * (0.5 + 0.12 * rng.random())))
        lo = np.array(centre) - np.array(radii)
        hi = np.array(centre) + np.array(radii)
        while len(pts) < n:
            p = lo + (hi - lo) * rng.random(3)
            if any(np.sum(((p - c) / r) ** 2) <= 1.0 for c, r in lobes):
                pts.append(p)
    elif shape in ("cone", "column"):
        while len(pts) < n:
            z = cb + depth * rng.random()
            t = (z - cb) / depth
            if shape == "cone":
                rmax = W / 2 * (1.0 - t) ** 0.95
            else:
                rmax = W / 2 * (1.0 - t) ** 0.45 * min(1.0, 0.45 + t * 5.0) ** 0.5
            r = rmax * math.sqrt(rng.random())
            a = rng.random() * 2 * math.pi
            pts.append(np.array([r * math.cos(a), r * math.sin(a), z]))
    return np.array(pts)


def grow_tree(spec, height, seed, detail="full"):
    """A tree's skeleton grown toward its crown: {"nodes" (n, 3), "parent" (n,), "radius" (n,),
    "height", "width", "crown_base"}. Plain numpy."""
    rng = _rng(seed, "tree")
    H = float(height)
    W = H * (spec["crown_width"][0] + (spec["crown_width"][1] - spec["crown_width"][0]) * rng.random())
    cb = H * (spec["crown_base"][0] + (spec["crown_base"][1] - spec["crown_base"][0]) * rng.random())
    excurrent = spec["kind"] == "conifer"
    n_points = 460 if detail == "full" else 260
    D = max(0.22, H / 28.0)
    A = _envelope(spec, H, W, cb, rng, n_points)
    nodes, parent = [np.zeros(3)], [-1]
    top = H * 0.97 if excurrent else cb + (H - cb) * (0.22 if spec["shape"] != "umbrella" else 0.05)
    lean = rng.normal(0, 0.04, 2) * H
    z, k = 0.0, 0
    while z < top:
        z = min(top, z + D)
        t = z / max(top, 1e-6)
        wobble = rng.normal(0, 0.015, 2) * H * (0.3 if excurrent else 1.0)
        p = np.array([lean[0] * t * t + wobble[0] * t, lean[1] * t * t + wobble[1] * t, z])
        nodes.append(p)
        parent.append(k)
        k += 1
    if spec["shape"] == "umbrella":  # an acacia's few stems fan out from low down
        fork = max(1, len(nodes) // 2)
        for i in range(3):
            a = 2 * math.pi * i / 3 + rng.random()
            base = nodes[fork]
            prev = fork
            for step in range(1, int((cb - base[2]) / D) + 3):
                q = base + np.array([math.cos(a) * step * D * 0.55, math.sin(a) * step * D * 0.55, step * D * 0.85])
                nodes.append(q)
                parent.append(prev)
                prev = len(nodes) - 1
    influence = max(3.0 * D, 0.45 * W) if not excurrent else max(3.0 * D, 0.6 * W)
    kill = 1.7 * D
    alive = np.ones(len(A), dtype=bool)
    droop = {"weeping": -0.55, "cone": -0.25}.get(spec["shape"], 0.0)
    rise = 0.18 if spec["shape"] in ("oval", "column") else 0.05
    for _ in range(140):
        if not alive.any() or len(nodes) > 1600:
            break
        P = np.array(nodes)
        a = A[alive]
        d = np.linalg.norm(a[:, None, :] - P[None, :, :], axis=2)
        near = np.argmin(d, axis=1)
        dmin = d[np.arange(len(a)), near]
        use = dmin < influence
        if not use.any():
            break
        grown = 0
        for node in np.unique(near[use]):
            pulls = a[use & (near == node)] - P[node]
            v = (pulls / np.maximum(1e-9, np.linalg.norm(pulls, axis=1))[:, None]).sum(axis=0)
            v = v / max(1e-9, np.linalg.norm(v))
            outward = np.hypot(P[node][0], P[node][1]) / max(0.5, W / 2)
            v = v + np.array([0.0, 0.0, rise + droop * min(1.0, outward)])
            v = v / max(1e-9, np.linalg.norm(v))
            q = P[node] + v * D
            if np.min(np.linalg.norm(P - q, axis=1)) < 0.35 * D:
                continue
            nodes.append(q)
            parent.append(int(node))
            grown += 1
        if not grown:
            break
        P = np.array(nodes)
        idx = np.nonzero(alive)[0]
        dd = np.min(np.linalg.norm(A[idx][:, None, :] - P[None, -grown:, :], axis=2), axis=1)
        alive[idx[dd < kill]] = False
    nodes = np.array(nodes)
    parent = np.array(parent)
    radius = np.zeros(len(nodes))
    tip = 0.012
    radius[:] = 0.0
    for i in range(len(nodes) - 1, -1, -1):
        if radius[i] == 0.0:
            radius[i] = tip
        if parent[i] >= 0:
            radius[parent[i]] = (radius[parent[i]] ** 2.4 + radius[i] ** 2.4) ** (1 / 2.4)
    scale = (spec["trunk"] / 2) * (H / mid(spec["height"])) ** 0.8 / max(1e-9, radius[0])
    radius *= scale
    return {"nodes": nodes, "parent": parent, "radius": radius, "height": H, "width": W, "crown_base": cb}


def children_of(parent):
    out = [[] for _ in parent]
    for i, p in enumerate(parent):
        if p >= 0:
            out[p].append(i)
    return out


def chains(tree, max_segments=220, min_radius=0.03):
    """The branches as chains of node indices to build as tubes: each chain follows its thickest
    child, and every other child starts a chain of its own at its parent node. Thin twigs are left
    out (the leaf masses cover them), so a tree keeps to its triangle share."""
    r = tree["radius"]
    order = np.sort(r)[::-1]
    cut = max(min_radius, float(order[min(len(order) - 1, max_segments)]))
    kids = children_of(tree["parent"])
    keep = r >= cut
    keep[0] = True
    out = []
    todo = [(0, None)]
    while todo:
        start, from_node = todo.pop()
        chain = [from_node] if from_node is not None else []
        node = start
        while True:
            chain.append(node)
            ks = [c for c in kids[node] if keep[c]]
            if not ks:
                break
            ks.sort(key=lambda c: -r[c])
            for other in ks[1:]:
                todo.append((other, node))
            node = ks[0]
        if len(chain) >= 2:
            out.append(chain)
    return out, keep


def clusters(tree, spec, keep, rng, max_count=40, min_count=12):
    """The leaf masses: tips of the full skeleton gathered into cells about a cluster's size, one
    mass per cell at its tips' centre, each held by the nearest built branch node. Returns
    [(centre (3,), radius, host node)]."""
    nodes, W = tree["nodes"], tree["width"]
    kids = children_of(tree["parent"])
    tips = np.array([i for i in range(len(nodes)) if not kids[i]])
    if len(tips) == 0:
        tips = np.array([len(nodes) - 1])
    built = np.nonzero(keep)[0]
    size = max(0.35, float(spec.get("cluster", 0.22)) * W * 0.62)
    found = []
    for _ in range(12):
        cells = {}
        for i in tips:
            p = nodes[i]
            key = tuple(np.floor(p / np.array([size, size, size * 0.8])).astype(int))
            cells.setdefault(key, []).append(p)
        found = [np.mean(v, axis=0) for v in cells.values()]
        if len(found) > max_count:
            size *= 1.18
        elif len(found) < min_count and size > 0.3:
            size *= 0.85
        else:
            break
    out = []
    for c in found:
        dist = np.linalg.norm(nodes[built] - c, axis=1)
        host = int(built[int(np.argmin(dist))])
        rad = size * (0.58 + 0.34 * rng.random())
        gap = float(np.linalg.norm(nodes[host] - c))
        if gap > rad * 0.55:  # pulled onto its branch, so it never floats
            c = nodes[host] + (c - nodes[host]) * (rad * 0.55 / gap)
        out.append((c, rad, host))
    return out


def icosphere(subdiv=1):
    """(verts (n, 3) on the unit sphere, faces (m, 3))."""
    t = (1 + 5 ** 0.5) / 2
    v = [(-1, t, 0), (1, t, 0), (-1, -t, 0), (1, -t, 0), (0, -1, t), (0, 1, t), (0, -1, -t), (0, 1, -t),
         (t, 0, -1), (t, 0, 1), (-t, 0, -1), (-t, 0, 1)]
    f = [(0, 11, 5), (0, 5, 1), (0, 1, 7), (0, 7, 10), (0, 10, 11), (1, 5, 9), (5, 11, 4), (11, 10, 2), (10, 7, 6),
         (7, 1, 8), (3, 9, 4), (3, 4, 2), (3, 2, 6), (3, 6, 8), (3, 8, 9), (4, 9, 5), (2, 4, 11), (6, 2, 10),
         (8, 6, 7), (9, 8, 1)]
    verts = [np.array(p, dtype=float) / np.linalg.norm(p) for p in v]
    for _ in range(subdiv):
        mids = {}
        nf = []

        def midpoint(a, b):
            key = (min(a, b), max(a, b))
            if key not in mids:
                m = verts[a] + verts[b]
                verts.append(m / np.linalg.norm(m))
                mids[key] = len(verts) - 1
            return mids[key]
        for a, b, c in f:
            ab, bc, ca = midpoint(a, b), midpoint(b, c), midpoint(c, a)
            nf += [(a, ab, ca), (b, bc, ab), (c, ca, bc), (ab, bc, ca)]
        f = nf
    return np.array(verts), np.array(f)


# --- Blender: building the pieces ---------------------------------------------------------

def _tube_rings(points, radii, sides):
    """Rings along a polyline with a radius per point, turned with the line (parallel transport)."""
    pts = np.asarray(points, dtype=float)
    n = len(pts)
    rings = []
    normal = None
    for i in range(n):
        if i == 0:
            t = pts[1] - pts[0]
        elif i == n - 1:
            t = pts[-1] - pts[-2]
        else:
            t = pts[i + 1] - pts[i - 1]
        t = t / max(1e-9, np.linalg.norm(t))
        if normal is None:
            other = np.array([0.0, 0.0, 1.0]) if abs(t[2]) < 0.9 else np.array([1.0, 0.0, 0.0])
            normal = np.cross(t, other)
        normal = normal - t * np.dot(normal, t)
        if np.linalg.norm(normal) < 1e-9:
            other = np.array([0.0, 0.0, 1.0]) if abs(t[2]) < 0.9 else np.array([1.0, 0.0, 0.0])
            normal = np.cross(t, other)
        normal = normal / np.linalg.norm(normal)
        side = np.cross(t, normal)
        ring = [pts[i] + radii[i] * (math.cos(2 * math.pi * k / sides) * normal + math.sin(2 * math.pi * k / sides) * side)
                for k in range(sides)]
        rings.append(ring)
    return rings


def _add_tube(bm, points, radii, sides, mat, shared_first=None, tip=True):
    """A closed tube; returns its rings of BMVerts. shared_first: (vert index in the first ring, a
    BMVert to use in its place), so the tube shares that vertex with what it grows from."""
    rings_co = _tube_rings(points, radii, sides)
    rings = []
    for i, ring in enumerate(rings_co):
        last = i == len(rings_co) - 1
        if last and tip:
            rings.append([bm.verts.new(tuple(points[-1]))])
            continue
        vs = [bm.verts.new(tuple(p)) for p in ring]
        rings.append(vs)
    if shared_first is not None:
        k, vert = shared_first
        old = rings[0][k]
        rings[0][k] = vert
        bm.verts.remove(old)
    for a, b in zip(rings, rings[1:]):
        if len(b) == 1:
            for k in range(sides):
                bm.faces.new((a[k], a[(k + 1) % sides], b[0])).material_index = mat
        else:
            for k in range(sides):
                bm.faces.new((a[k], a[(k + 1) % sides], b[(k + 1) % sides], b[k])).material_index = mat
    bm.faces.new(list(reversed(rings[0]))).material_index = mat
    if len(rings[-1]) > 1:
        bm.faces.new(rings[-1]).material_index = mat
    return rings


def _nearest_pair(cands, verts_co):
    """(index into verts_co, candidate BMVert) closest together."""
    best, pick = 1e18, (0, cands[0])
    for v in cands:
        d = np.sum((verts_co - np.array(v.co)) ** 2, axis=1)
        k = int(np.argmin(d))
        if d[k] < best:
            best, pick = d[k], (k, v)
    return pick


def _add_blob(bm, centre, radius, scale, rng, mat, subdiv, share_with=None, lumpy=0.18, turn=None):
    """A leaf mass, bush mass or the like: a lumpy squashed sphere. share_with: BMVerts it is joined
    to (its nearest vertex is replaced by the nearest of them). Returns its BMVerts."""
    V, Fc = icosphere(subdiv)
    jitter = 1.0 + lumpy * (rng.random(len(V)) - 0.5) * 2
    co = V * jitter[:, None] * radius * np.asarray(scale)
    if turn is not None:
        c, s = math.cos(turn), math.sin(turn)
        co = co @ np.array([[c, -s, 0], [s, c, 0], [0, 0, 1]]).T
    co = co + np.asarray(centre)
    verts = [None] * len(co)
    if share_with:
        k, v = _nearest_pair(share_with, co)
        verts[k] = v
    for i in range(len(co)):
        if verts[i] is None:
            verts[i] = bm.verts.new(tuple(co[i]))
    for a, b, c in Fc:
        bm.faces.new((verts[a], verts[b], verts[c])).material_index = mat
    return verts


def tree_height(spec, variant, seed):
    """A variant's height, inside the species' range even after the placing's 0.85 to 1.15 scale."""
    lo, hi = spec["height"]
    lo2, hi2 = lo / 0.85, hi / 1.15
    if hi2 <= lo2:
        lo2 = hi2 = (lo + hi) / 2
    t = (variant + 0.5) / 3 + (_rng(seed, f"h{variant}").random() - 0.5) * 0.2
    return lo2 + (hi2 - lo2) * min(1.0, max(0.0, t))


def build_tree(name, species, spec, variant, seed, style="realistic", detail="full"):
    """One tree of a species as a single connected mesh (trunk, branches, leaf masses), its base at
    the origin. Keeps what its checks need in mg_tree."""
    import bmesh
    from . import terrain
    rng = _rng(seed, f"{species}{variant}")
    H = tree_height(spec, variant, seed)
    low = style == "lowpoly"
    bm = bmesh.new()
    slots = [f"bark_{species}", f"leaves_{species}"]
    if spec["kind"] == "palm":
        info = _palm(bm, spec, H, rng, low, detail)
    elif spec["kind"] == "conifer":
        info = _conifer(bm, spec, H, rng, low, detail)
    else:
        tree = grow_tree(spec, H, int(rng.integers(1 << 30)), detail)
        segs = 60 if detail == "full" else 34
        ch, keep = chains(tree, max_segments=segs, min_radius=0.025 * H / 12)
        own_ring = {}
        r = tree["radius"]
        branches = 0
        for chain in ch:
            pts = tree["nodes"][chain]
            rad = r[chain].copy()
            if chain[0] == 0:
                rad[0] *= 1.45  # the root flare
                pts = pts.copy()
                pts[0][2] = 0.0
            rad = np.minimum(rad, r[chain[0]])
            rad = np.maximum(rad, 0.012)
            start = r[chain[1]] if len(chain) > 1 else r[chain[0]]
            sides = (6 if start > 0.12 else 5 if start > 0.05 else 4) if not low else (5 if start > 0.12 else 4 if start > 0.05 else 3)
            shared = None
            if chain[0] in own_ring and chain[0] != 0 and len(own_ring[chain[0]]) > 1:
                rings_co = _tube_rings(pts, rad, sides)
                k, v = _nearest_pair(own_ring[chain[0]], np.array(rings_co[0]))
                shared = (k, v)
                rad[0] = min(rad[0], r[chain[1]] if len(chain) > 1 else rad[0])
            rings = _add_tube(bm, pts, rad, sides, 0, shared, tip=True)
            for node, ring in zip(chain, rings):
                if node not in own_ring or len(own_ring[node]) < len(ring):
                    if shared is None or node != chain[0]:
                        own_ring[node] = ring
            branches += 1
        cl = clusters(tree, spec, keep, rng, max_count=34 if detail == "full" else 16,
                      min_count=12 if detail == "full" else 8)
        shape = spec["shape"]
        for c, rad, host in cl:
            sc = (1.0, 1.0, 0.72)
            centre = np.array(c)
            if shape == "weeping":
                sc = (0.75, 0.75, 1.9)
                centre = centre - np.array([0.0, 0.0, rad * 0.7])
            elif shape == "cone":
                sc = (1.15, 1.15, 0.55)
            elif shape == "column":
                sc = (0.9, 0.9, 1.35)
            elif shape == "umbrella":
                sc = (1.25, 1.25, 0.45)
            host_ring = own_ring.get(host) or own_ring.get(0)
            _add_blob(bm, centre, rad, sc, rng, 1, 0 if low else 1, share_with=host_ring, lumpy=0.1,
                      turn=float(rng.random() * 6.28))
        info = {"clusters": len(cl), "branches": branches, "crown_base": round(tree["crown_base"], 3)}
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    co = np.array([v.co[:] for v in bm.verts])
    width = float(max(np.ptp(co[:, 0]), np.ptp(co[:, 1])))
    height = float(co[:, 2].max() - co[:, 2].min())
    info.update({"species": species, "shape": spec["shape"], "height": round(height, 3), "crown_width": round(width, 3),
                 "triangles": sum(len(f.verts) - 2 for f in bm.faces), "kind": spec["kind"]})
    return terrain.to_object(bm, name, slots, {"mg_tree": json.dumps(info), "mg_scene_piece": "tree"},
                             smooth=not low)


def _conifer(bm, spec, H, rng, low, detail):
    """A fir, spruce or cypress: a straight tapering trunk to the top and overlapping skirts of
    drooping branches, each a shallow cone with a jagged, drooping rim, wide at the bottom and
    narrowing to the tip, so the outline is the real one: a dark, ragged cone (or column)."""
    W = H * (spec["crown_width"][0] + (spec["crown_width"][1] - spec["crown_width"][0]) * rng.random())
    cb = H * (spec["crown_base"][0] + (spec["crown_base"][1] - spec["crown_base"][0]) * rng.random())
    column = spec["shape"] == "column"
    base_r = spec["trunk"] / 2 * (H / mid(spec["height"])) ** 0.8
    n = 10
    pts = np.array([[0.0, 0.0, H * 0.97 * i / n] for i in range(n + 1)])
    rad = np.array([base_r * (1.3 if i == 0 else 1.0) * (1 - 0.9 * i / n) + 0.01 for i in range(n + 1)])
    rings = _add_tube(bm, pts, rad, 5 if low else 6, 0, None, tip=True)
    tiers = (9 if column else 11) if detail == "full" else 8
    teeth = 9 if low else 14
    depth = H - cb
    for k in range(tiers):
        t0 = k / tiers
        z_rim = cb + depth * t0 * 0.92
        if column:
            r = W / 2 * (1 - t0) ** 0.45 * min(1.0, 0.55 + t0 * 4)
        else:
            r = W / 2 * (1 - t0) ** 0.95
        r = max(0.25, r * (0.92 + 0.16 * rng.random()))
        rise = depth / tiers * (2.3 if not column else 2.8)   # skirts overlap the one below
        apex = np.array([0.0, 0.0, z_rim + rise])
        node = int(round(apex[2] / (H * 0.97) * n))
        node = min(n - 1, max(0, node))
        turn = rng.random() * 2 * math.pi
        rim, under = [], []
        for j in range(teeth):
            a = turn + 2 * math.pi * j / teeth
            rr = r * (1.0 if j % 2 == 0 else 0.72) * (0.9 + 0.2 * rng.random())
            droop = rise * (0.18 if j % 2 == 0 else 0.0) + rng.normal(0, rise * 0.05)
            rim.append(bm.verts.new((rr * math.cos(a), rr * math.sin(a), z_rim - droop)))
            under.append(bm.verts.new((rr * 0.55 * math.cos(a), rr * 0.55 * math.sin(a), z_rim + rise * 0.28)))
        k_near, shared = _nearest_pair(rings[node], np.array([apex]))
        top = shared if np.linalg.norm(np.array(shared.co) - apex) < r else bm.verts.new(tuple(apex))
        low_c = bm.verts.new((0.0, 0.0, z_rim + rise * 0.35))
        for j in range(teeth):
            a, b = rim[j], rim[(j + 1) % teeth]
            ua, ub = under[j], under[(j + 1) % teeth]
            bm.faces.new((a, b, top)).material_index = 1
            bm.faces.new((b, a, ua, ub)).material_index = 1
            bm.faces.new((ub, ua, low_c)).material_index = 1
    return {"clusters": tiers, "branches": tiers, "crown_base": round(cb, 3)}


def _palm(bm, spec, H, rng, low, detail):
    """A palm: a curved, ringed trunk and a head of arching fronds, each frond a V of leaflets."""
    top = H * 0.9
    n = 14
    lean = rng.normal(0, 0.07) * H
    turn = rng.random() * 2 * math.pi
    pts, rad = [], []
    base_r = spec["trunk"] / 2
    for i in range(n + 1):
        t = i / n
        bend = lean * t * t
        pts.append(np.array([math.cos(turn) * bend, math.sin(turn) * bend, top * t]))
        rad.append(base_r * (1.35 - 0.45 * t ** 0.5) * (1.0 + (0.05 if i % 2 else -0.03)))
    rings = _add_tube(bm, np.array(pts), np.array(rad), 5 if low else 7, 0, None, tip=False)
    head = rings[-1]
    fronds = 11 if detail != "full" else 15
    reach = H * spec["crown_width"][0] / 2 * 1.1
    for f in range(fronds):
        az = 2 * math.pi * f / fronds + rng.normal(0, 0.15)
        el = math.radians(rng.uniform(-10, 55))
        length = reach * rng.uniform(0.8, 1.15)
        steps = 10 if not low else 7
        p = pts[-1] + np.array([0.0, 0.0, -0.05])
        d = np.array([math.cos(az) * math.cos(el), math.sin(az) * math.cos(el), math.sin(el)])
        line = [p.copy()]
        for _ in range(steps):
            d = d + np.array([0.0, 0.0, -0.22])
            d = d / np.linalg.norm(d)
            p = p + d * (length / steps)
            line.append(p.copy())
        line = np.array(line)
        side = np.cross(line[-1] - line[0], np.array([0.0, 0.0, 1.0]))
        side = side / max(1e-9, np.linalg.norm(side))
        prof_rings = []
        for i, q in enumerate(line):
            t = i / steps
            w = length * 0.16 * math.sin(math.pi * min(1.0, t * 1.05)) ** 0.7
            if 0.12 < t < 0.95 and not low:
                w *= 1.0 if i % 2 else 0.62  # leaflets: a serrated edge
            w = max(0.015, w)
            up = np.array([0.0, 0.0, 1.0])
            ring = [q - side * w - up * 0.3 * w, q + up * 0.025, q + side * w - up * 0.3 * w, q - up * 0.02]
            prof_rings.append([bm.verts.new(tuple(v)) for v in ring])
        k, v = _nearest_pair(head, np.array([vv.co[:] for vv in prof_rings[0]]))
        old = prof_rings[0][k]
        prof_rings[0][k] = v
        bm.verts.remove(old)
        for a, b in zip(prof_rings, prof_rings[1:]):
            for j in range(4):
                bm.faces.new((a[j], a[(j + 1) % 4], b[(j + 1) % 4], b[j])).material_index = 1
        bm.faces.new(list(reversed(prof_rings[0]))).material_index = 1
        bm.faces.new(prof_rings[-1]).material_index = 1
    return {"clusters": fronds, "branches": 1, "crown_base": round(top - reach * 0.6, 3)}


def build_bush(name, variant, seed, style="realistic"):
    """A bush: three to seven leafy masses heaped on each other, joined, standing on the ground."""
    import bmesh
    from . import terrain
    rng = _rng(seed, f"bush{variant}")
    size = 0.9 + 0.5 * variant + 0.3 * rng.random()
    bm = bmesh.new()
    low = style == "lowpoly"
    verts = _add_blob(bm, (0, 0, size * 0.35), size * 0.5, (1.0, 1.0, 0.75), rng, 0, 0 if low else 1)
    every = list(verts)
    for i in range(int(rng.integers(3, 7))):
        a = rng.random() * 2 * math.pi
        d = size * (0.25 + 0.2 * rng.random())
        c = (math.cos(a) * d, math.sin(a) * d, size * (0.3 + 0.35 * rng.random()))
        every += _add_blob(bm, c, size * (0.3 + 0.12 * rng.random()), (1.0, 1.0, 0.8), rng, 0, 0 if low else 1,
                           share_with=every, lumpy=0.25)
    co = np.array([v.co[:] for v in bm.verts])
    info = {"kind": "bush", "size": [float(np.ptp(co[:, 0])), float(np.ptp(co[:, 1])), float(co[:, 2].max())]}
    return terrain.to_object(bm, name, ["leaves_bush"], {"mg_piece": json.dumps(info), "mg_scene_piece": "bush"},
                             smooth=not low)


def build_rock(name, variant, seed, style="realistic"):
    """A rock: the hull of points on a squashed sphere, chipped into flat facets."""
    import bmesh
    from . import terrain
    rng = _rng(seed, f"rock{variant}")
    size = [0.5, 0.8, 1.2, 1.6][variant % 4] * (0.9 + 0.2 * rng.random())
    n = 36 if style == "lowpoly" else 90
    V = rng.normal(size=(n, 3))
    V /= np.linalg.norm(V, axis=1)[:, None]
    V *= (0.78 + 0.22 * rng.random(n))[:, None]
    V *= np.array([size, size * (0.7 + 0.3 * rng.random()), size * (0.5 + 0.25 * rng.random())]) / 2
    bm = bmesh.new()
    verts = [bm.verts.new(tuple(v)) for v in V]
    res = bmesh.ops.convex_hull(bm, input=verts)
    gone = list({g for g in res.get("geom_interior", []) + res.get("geom_unused", []) if isinstance(g, bmesh.types.BMVert)})
    if gone:
        bmesh.ops.delete(bm, geom=gone, context="VERTS")
    co = np.array([v.co[:] for v in bm.verts])
    info = {"kind": "rock", "size": [float(np.ptp(co[:, 0])), float(np.ptp(co[:, 1])), float(np.ptp(co[:, 2]))]}
    return terrain.to_object(bm, name, ["rock"], {"mg_piece": json.dumps(info), "mg_scene_piece": "rock"}, smooth=False)


def build_grass(name, variant, seed, style="realistic"):
    """A clump of grass: thin blades leaning out from one shared root."""
    import bmesh
    from . import terrain
    rng = _rng(seed, f"grass{variant}")
    bm = bmesh.new()
    root = bm.verts.new((0.0, 0.0, -0.02))
    blades = 9 if style != "lowpoly" else 6
    for i in range(blades):
        a = 2 * math.pi * i / blades + rng.normal(0, 0.3)
        h = 0.28 + 0.25 * rng.random()
        w = 0.025
        b1 = bm.verts.new((math.cos(a) * w * 2, math.sin(a) * w * 2, 0.0))
        b2 = bm.verts.new((math.cos(a + 0.6) * w * 2, math.sin(a + 0.6) * w * 2, 0.0))
        tip = bm.verts.new((math.cos(a) * h * 0.45, math.sin(a) * h * 0.45, h))
        for f in ((root, b2, b1), (root, b1, tip), (b1, b2, tip), (b2, root, tip)):
            bm.faces.new(f).material_index = 0
    info = {"kind": "grass", "size": [0.5, 0.5, 0.5]}
    return terrain.to_object(bm, name, ["grass_blade"], {"mg_piece": json.dumps(info), "mg_scene_piece": "grass"})


def build_flower(name, variant, seed, style="realistic"):
    """A clump of flowers: stems from one root, each with a small coloured head."""
    import bmesh
    from . import terrain
    rng = _rng(seed, f"flower{variant}")
    bm = bmesh.new()
    root = bm.verts.new((0.0, 0.0, -0.02))
    for i in range(7):
        a = 2 * math.pi * i / 7 + rng.normal(0, 0.3)
        h = 0.3 + 0.25 * rng.random()
        b1 = bm.verts.new((math.cos(a) * 0.03, math.sin(a) * 0.03, 0.0))
        b2 = bm.verts.new((math.cos(a + 1.0) * 0.03, math.sin(a + 1.0) * 0.03, 0.0))
        top = (math.cos(a) * h * 0.25, math.sin(a) * h * 0.25, h)
        tip = bm.verts.new(top)
        for f in ((root, b2, b1), (root, b1, tip), (b1, b2, tip), (b2, root, tip)):
            bm.faces.new(f).material_index = 0
        r = 0.045
        ring = [bm.verts.new((top[0] + r * math.cos(k * math.pi / 2), top[1] + r * math.sin(k * math.pi / 2),
                              top[2] + 0.03)) for k in range(4)]
        cap = bm.verts.new((top[0], top[1], top[2] + 0.06))
        for k in range(4):
            bm.faces.new((tip, ring[(k + 1) % 4], ring[k])).material_index = 1
            bm.faces.new((ring[k], ring[(k + 1) % 4], cap)).material_index = 1
    info = {"kind": "flower", "size": [0.4, 0.4, 0.6]}
    return terrain.to_object(bm, name, ["grass_blade", ["flower_a", "flower_b", "flower_c"][variant % 3]],
                             {"mg_piece": json.dumps(info), "mg_scene_piece": "flower"})


def build_log(name, seed, style="realistic"):
    """A fallen log lying on the ground, a little bent."""
    import bmesh
    from . import terrain
    rng = _rng(seed, "log")
    L = 2.4 + 1.2 * rng.random()
    r = 0.2 + 0.08 * rng.random()
    pts = np.array([[-L / 2 + L * t, 0.08 * math.sin(t * 3), r * 0.92] for t in np.linspace(0, 1, 6)])
    bm = bmesh.new()
    _add_tube(bm, pts, np.full(len(pts), r), 8 if style != "lowpoly" else 6, 0, None, tip=False)
    info = {"kind": "log", "size": [L, 2 * r, 2 * r]}
    return terrain.to_object(bm, name, ["bark_bush"], {"mg_piece": json.dumps(info), "mg_scene_piece": "log"},
                             smooth=style != "lowpoly")


def build_stump(name, seed, style="realistic"):
    """A tree stump with a flared foot."""
    import bmesh
    from . import terrain
    rng = _rng(seed, "stump")
    h = 0.4 + 0.2 * rng.random()
    r = 0.3 + 0.1 * rng.random()
    pts = np.array([[0, 0, 0], [0, 0, h * 0.2], [0, 0, h]])
    bm = bmesh.new()
    _add_tube(bm, pts, np.array([r * 1.4, r * 1.05, r]), 9 if style != "lowpoly" else 6, 0, None, tip=False)
    info = {"kind": "stump", "size": [2.8 * r, 2.8 * r, h]}
    return terrain.to_object(bm, name, ["bark_bush"], {"mg_piece": json.dumps(info), "mg_scene_piece": "stump"},
                             smooth=style != "lowpoly")


def build_piece(name, sheet):
    """Build the nature piece a part is named after (tree_<species>_<n>, bush_<n>, rock_<n>,
    grass_<n>, flower_<n>, log, stump)."""
    seed = int(sheet.get("seed") or 1)
    style = sheet.get("style", "realistic")
    detail = sheet.get("detail", "full")
    if name.startswith("tree_"):
        _, rest = name.split("_", 1)
        species, v = rest.rsplit("_", 1)
        return build_tree(name, species, sheet["species"][species], int(v), seed, style, detail)
    kind, _, v = name.partition("_")
    v = int(v or 0)
    fn = {"bush": build_bush, "rock": build_rock, "grass": build_grass, "flower": build_flower}.get(kind)
    if fn:
        return fn(name, v, seed, style)
    if kind == "log":
        return build_log(name, seed, style)
    if kind == "stump":
        return build_stump(name, seed, style)
    raise ValueError(f"no nature piece called {name}")
