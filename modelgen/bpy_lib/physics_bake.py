"""Secondary motion for a character: spring chains for what swings (a ponytail, long hair, a skirt,
a dress's skirt, coat tails), simulated by ModelGen's own engine (modelgen/physics) and baked into
every clip. Runs inside Blender only.

For each swinging piece, chains of extra bones are added to the skeleton (named spring_<piece>_<k>
_<i>), the piece's skin weights move onto them, and each clip is played through twice in the
simulation: the second pass is keyed onto the chain bones, so the clip still loops. Capsule colliders
fitted to the body's bones keep hair and cloth out of it. Each chain's root bone carries its settings
as mg_spring (stiffness, drag, gravity, radius), exported as extras, so an engine (or the viewer) can
run the springs live instead of the baked keys.
"""

import json
import math

import bpy
import numpy as np
from mathutils import Matrix, Quaternion, Vector

from physics import engine as ph

from . import character_body as cb

SPRING = "spring"
# per piece kind: chains, bones per chain, stiffness, drag, gravity (shares of the engine's), parent bone
KINDS = {
    "ponytail": {"chains": 1, "bones": 4, "stiffness": 0.18, "drag": 0.08, "gravity": 1.0, "parent": "head"},
    "hair_strands": {"chains": 6, "bones": 3, "stiffness": 0.25, "drag": 0.1, "gravity": 0.8, "parent": "head"},
    # braids lie on the scalp to the nape (start: the share of their height above it), then swing
    "hair_braids": {"chains": 6, "bones": 3, "stiffness": 0.22, "drag": 0.1, "gravity": 0.9, "parent": "head",
                    "start": 0.4, "keep_top": 0.1},
    "skirt": {"chains": 12, "bones": 5, "stiffness": 0.12, "drag": 0.15, "gravity": 0.8, "parent": "pelvis"},
    "tails": {"chains": 12, "bones": 5, "stiffness": 0.12, "drag": 0.15, "gravity": 0.8, "parent": "pelvis"},
    # a cape: chains down its columns (character_parts.CAPE_U/CAPE_V), from the shoulders; its top over
    # the shoulders keeps the chest bone's weights
    # max_swing: each link of a chain at most this many degrees from where the pose holds it (a cape
    # lies along the back in a fall or a roll instead of flipping over the head)
    "cape": {"chains": 7, "bones": 4, "stiffness": 0.14, "drag": 0.16, "gravity": 0.85, "parent": "spine_03",
             "start": 0.12, "keep_top": 0.1, "max_swing": 60.0},
}
CAPE_U, CAPE_V = "mg_cape_u", "mg_cape_v"  # character_parts.CAPE_U, CAPE_V
LEG_MARGIN = 1.25  # leg colliders a quarter fatter than the leg: a hem clears the knee as it comes up
# a skirt's or coat's chains are one hem: neighbouring joints at the same height may part to this
# much of their rest distance and no further (a leg pushes the hem aside instead of coming through
# between two chains), and each joint is as wide as half the gap to its neighbours (within these)
HEMS = ("skirt", "tails", "cape")
HEM_STRETCH = 1.05
HEM_RADIUS = (0.03, 0.06)
HEM_PASSES = 4  # times per substep the hem, its links and the colliders are settled together
COLLIDER_BONES = ("pelvis", "spine_01", "spine_02", "spine_03", "neck_01", "head", "thigh_l", "thigh_r", "calf_l",
                  "calf_r", "upperarm_l", "upperarm_r", "lowerarm_l", "lowerarm_r")


def _kind(obj):
    name = obj.name.split(".")[0]
    if name == "ponytail":
        return "ponytail"
    if name in ("hair_strands", "hair_braids"):
        return name
    if name.endswith("_tails"):
        return "tails"
    if name == "cape":
        return "cape"
    if name == "skirt" or name.endswith("_skirt"):
        return "skirt"
    return None


def _coords(obj):
    me = obj.data
    co = np.empty(len(me.vertices) * 3)
    me.vertices.foreach_get("co", co)
    return co.reshape(-1, 3)


# --- chains ----------------------------------------------------------------------------------------

def _plan_chains(obj, kind, rig):
    """Where a piece's chains run: [[joint positions, root first], ...] in the rig's space, and for
    every vertex (chain position around, position along) to weight it."""
    co = _coords(obj)
    spec = KINDS[kind]
    if kind == "ponytail":  # one chain down the tube's middle, from its root ring to its tip
        order = np.argsort(-co[:, 2])
        top, bottom = co[order[: max(4, len(co) // 12)]].mean(axis=0), co[order[-max(4, len(co) // 12):]].mean(axis=0)
        n = spec["bones"]
        joints = [tuple(top + (bottom - top) * i / n) for i in range(n + 1)]
        along = np.clip((top[2] - co[:, 2]) / max(top[2] - bottom[2], 1e-6), 0, 1)
        return [joints], np.zeros(len(co)), along
    if kind == "cape":
        return _plan_cape(obj, co, spec)
    # hanging pieces: chains spread round the piece's axis, from its top ring to its bottom
    centre = np.array([co[:, 0].mean(), co[:, 1].mean()])
    top_z, low_z = float(co[:, 2].max()), float(co[:, 2].min())
    top_z -= float(spec.get("start", 0.0)) * (top_z - low_z)
    ang = np.arctan2(co[:, 1] - centre[1], co[:, 0] - centre[0])
    n_chain, n_bone = spec["chains"], spec["bones"]
    if kind in ("hair_strands", "hair_braids"):  # only behind and beside the head
        span = (-math.pi * 0.05, math.pi * 1.05)
    elif kind == "tails" and co[:, 1].mean() > centre[1]:
        span = (0.0, math.pi)
    else:
        span = (-math.pi, math.pi)
    full = span == (-math.pi, math.pi)
    chains = []
    for k in range(n_chain):
        a = span[0] + (span[1] - span[0]) * (k + (0.5 if full else 0.0)) / (n_chain if full else max(n_chain - 1, 1))
        sel = np.abs(np.angle(np.exp(1j * (ang - a)))) < math.pi / n_chain * 1.2
        pts = co[sel] if sel.sum() >= 3 else co
        joints = []
        for i in range(n_bone + 1):
            z = top_z - (top_z - low_z) * i / n_bone
            ring = pts[np.abs(pts[:, 2] - z) < (top_z - low_z) / (n_bone * 1.5)]
            if len(ring):
                r = float(np.median(np.hypot(ring[:, 0] - centre[0], ring[:, 1] - centre[1])))
            else:
                r = float(np.median(np.hypot(pts[:, 0] - centre[0], pts[:, 1] - centre[1])))
            joints.append((centre[0] + r * math.cos(a), centre[1] + r * math.sin(a), z))
        chains.append((a, joints))
    along = np.clip((top_z - co[:, 2]) / max(top_z - low_z, 1e-6), 0, 1)
    return [j for _, j in chains], (ang, [a for a, _ in chains], span, full), along


def _attr(obj, name):
    attr = obj.data.attributes.get(name)
    if attr is None:
        return None
    out = np.empty(len(obj.data.vertices), dtype=np.float32)
    attr.data.foreach_get("value", out)
    return out.astype(np.float64)


def _plan_cape(obj, co, spec):
    """A cape's chains run down its columns: chain k at a share across it, its joints at even shares
    down (below `start`, the part over the shoulders), each at the cape's middle surface there. The
    layout's 'angles' are shares across times pi, so _reweight blends between the two nearest chains."""
    u, v = _attr(obj, CAPE_U), _attr(obj, CAPE_V)
    if u is None or v is None:  # made without its marks: hang it as one sheet from its top
        u = (co[:, 0] - co[:, 0].min()) / max(np.ptp(co[:, 0]), 1e-6)
        v = (co[:, 2].max() - co[:, 2]) / max(np.ptp(co[:, 2]), 1e-6)
    n_chain, n_bone, start = spec["chains"], spec["bones"], float(spec.get("start", 0.0))
    shares = [(k + 0.5) / n_chain for k in range(n_chain)]
    chains = []
    for s in shares:
        near = np.abs(u - s) < 0.75 / n_chain
        joints = []
        for i in range(n_bone + 1):
            t = start + (1.0 - start) * i / n_bone
            ring = near & (np.abs(v - t) < 0.6 / n_bone)
            pts = co[ring] if ring.sum() else co[near] if near.sum() else co
            joints.append(tuple(pts.mean(axis=0)))
        chains.append(joints)
    along = np.clip((v - start) / max(1.0 - start, 1e-6), 0.0, 1.0)
    return chains, (u * math.pi, [s * math.pi for s in shares], (0.0, math.pi), False), along


def _add_bones(rig, parent, piece, chains):
    """Edit-mode bones for the chains, each under the one before, the first under `parent`."""
    bpy.context.view_layer.objects.active = rig
    for o in bpy.context.scene.objects:
        o.select_set(o is rig)
    bpy.ops.object.mode_set(mode="EDIT")
    arm = rig.data
    names = []
    for k, joints in enumerate(chains):
        prev = arm.edit_bones.get(parent)
        row = []
        for i in range(len(joints) - 1):
            eb = arm.edit_bones.new(f"{SPRING}_{piece}_{k}_{i}")
            eb.head, eb.tail = Vector(joints[i]), Vector(joints[i + 1])
            if (eb.tail - eb.head).length < 1e-4:
                eb.tail = eb.head + Vector((0, 0, -0.01))
            eb.parent = prev
            eb.use_connect = i > 0
            eb.use_deform = True
            prev = eb
            row.append(eb.name)
        names.append(row)
    bpy.ops.object.mode_set(mode="OBJECT")
    return names


def _reweight(obj, kind, names, layout, along, keep_top=0.15):
    """Move the piece's weights onto its chain bones by where each vertex sits round the chains and
    along them; the top keeps its own weights, blending into the chains below it."""
    groups = {g.name: g for g in obj.vertex_groups}
    for row in names:
        for n in row:
            groups[n] = obj.vertex_groups.new(name=n)
    n_bone = len(names[0])
    for v in obj.data.vertices:
        s = float(along[v.index])
        if kind == "ponytail":
            chain_w = [(0, 1.0)]
        else:
            ang, angles, span, full = layout
            a = float(ang[v.index])
            dists = [abs(math.atan2(math.sin(a - c), math.cos(a - c))) for c in angles]
            order = np.argsort(dists)[:2]
            d0, d1 = dists[order[0]], dists[order[1]]
            w0 = 1.0 if d0 + d1 < 1e-9 else d1 / (d0 + d1)
            chain_w = [(int(order[0]), w0), (int(order[1]), 1 - w0)]
        b = min(s * n_bone, n_bone - 1e-6)
        b0 = int(b)
        f = b - b0
        # the last bone takes the end of the chain whole (its weight would fade to nothing otherwise)
        bone_w = [(b0, 1 - f), (b0 + 1, f)] if b0 + 1 < n_bone else [(b0, 1.0)]
        blend = 1.0 if kind == "ponytail" else min(1.0, max(0.0, (s - keep_top * 0.5) / keep_top))
        old = [(obj.vertex_groups[g.group].name, g.weight) for g in v.groups]
        new = {}
        for name, w in old:
            new[name] = new.get(name, 0.0) + w * (1 - blend)
        for ci, cw in chain_w:
            for bi, bw in bone_w:
                name = names[ci][bi]
                new[name] = new.get(name, 0.0) + blend * cw * bw
        top = sorted(new.items(), key=lambda kv: -kv[1])[: cb.MAX_INFLUENCES]
        total = sum(w for _, w in top) or 1.0
        for name, _ in old:
            groups[name].remove([v.index])
        for name, w in top:
            if w > 1e-4:
                groups[name].add([v.index], w / total, "REPLACE")


OUTLINE_KEY = "mg_outline"  # character_parts.OUTLINE_KEY: on a drawn style's ink copy, the name of its piece


def _outlines_follow(obj):
    """A drawn style's ink outline of a piece (character_parts.toonify: an inside-out copy, made
    before the chains) takes the piece's new weights, vertex for vertex, so it swings with it
    instead of standing where the piece was (the piece's inside showed black)."""
    for shell in bpy.context.scene.objects:
        if shell.type != "MESH" or shell.get(OUTLINE_KEY) != obj.name or len(shell.data.vertices) != len(obj.data.vertices):
            continue
        shell.vertex_groups.clear()
        groups = {g.index: shell.vertex_groups.new(name=g.name) for g in obj.vertex_groups}
        for v in obj.data.vertices:
            for g in v.groups:
                if g.weight > 0:
                    groups[g.group].add([v.index], g.weight, "REPLACE")


def _hem(names, chains, closed):
    """How a hanging piece's chains hold together as one hem: for each chain, each joint's
    collision radius (half the gap to its neighbours at that height, so the cloth between two
    joints clears a leg too) and its neighbours (the chain before and after; round the ring when
    the piece goes all the way round)."""
    n = len(names)
    radii = []
    for k in range(n):
        row = []
        for i in range(len(chains[k])):
            gaps = [math.dist(chains[k][i], chains[j % n][i]) for j in (k - 1, k + 1) if (0 <= j < n or closed) and n > 1]
            half = 0.5 * min(gaps) if gaps else HEM_RADIUS[0]
            row.append(round(min(HEM_RADIUS[1], max(HEM_RADIUS[0], half)), 4))
        radii.append(row)
    return {"closed": bool(closed), "radii": radii}


def add_springs(rig, pieces):
    """Chains for every swinging piece: bones added, weights moved. Returns the chains as
    [{"piece", "kind", "bones": [[names root first], ...], "settings"}]."""
    made = []
    # a coat's tails first: a skirt under them hangs from the same chains, so the two never cross
    pieces = sorted(pieces, key=lambda o: 0 if _kind(o) == "tails" else 1)
    outer = None
    for obj in pieces:
        kind = _kind(obj)
        if kind is None:
            continue
        if kind == "ponytail" and not obj.vertex_groups.get("head"):
            continue
        chains, layout, along = _plan_chains(obj, kind, rig)
        spec = KINDS[kind]
        piece = obj.name.split(".")[0]
        if kind == "skirt" and outer is not None:
            _, (o_angles, o_span, o_full) = outer["names"], outer["layout"][1:]
            _reweight(obj, kind, outer["names"], (layout[0], o_angles, o_span, o_full), along)
            _outlines_follow(obj)
            continue
        names = _add_bones(rig, spec["parent"], piece, chains)
        _reweight(obj, kind, names, layout, along, keep_top=spec.get("keep_top", 0.15))
        _outlines_follow(obj)
        if kind == "tails":
            outer = {"names": names, "layout": layout}
        settings = {k: spec[k] for k in ("stiffness", "drag", "gravity", "max_swing") if k in spec}
        # a joint's collision radius: the cloth's own distance from the skin, so the hem between joints clears it
        settings["radius"] = 0.02 if kind == "ponytail" else 0.03
        hem = _hem(names, chains, layout[3]) if kind in HEMS and len(names) > 1 else None
        for k, row in enumerate(names):
            extra = {"hem": {"piece": piece, "index": k, "count": len(names), "closed": hem["closed"],
                             "radii": hem["radii"][k], "stretch": HEM_STRETCH}} if hem else {}
            rig.data.bones[row[0]]["mg_spring"] = json.dumps({**settings, "chain": row, **extra})
        made.append({"piece": piece, "kind": kind, "bones": names, "settings": settings, "hem": hem})
    return made


# --- colliders ---------------------------------------------------------------------------------------

def _owned(obj):
    """(coordinates, vertex group names, each vertex's strongest group or -1) of a mesh."""
    co = _coords(obj)
    names = [g.name for g in obj.vertex_groups]
    main = np.full(len(co), -1)
    best = np.zeros(len(co))
    for v in obj.data.vertices:
        for g in v.groups:
            if g.weight > best[v.index]:
                best[v.index], main[v.index] = g.weight, g.group
    return co, names, main


def fit_colliders(rig, body, covers=()):
    """A capsule per main body bone, its radius the typical distance of the bone's own skin from it.
    Skin under clothes is removed from the body (trousers over the legs), so a bone with no skin
    left takes its radius from the clothes over it (`covers`: the pieces that do not swing), the
    cloth's own distance less its ease; without that a coat over trousers had no legs to meet."""
    out = {}
    meshes = [(_owned(body), True)] + [(_owned(o), False) for o in covers if o is not None and o.type == "MESH"]
    for bone in COLLIDER_BONES:
        if bone not in rig.data.bones:
            continue
        b = rig.data.bones[bone]
        a, t = np.array(b.head_local), np.array(b.tail_local)
        ab = t - a
        found = []  # (skin first, then the piece covering the bone most; its points)
        for (co, names, main), skin in meshes:
            if bone in names:
                idx = np.where(main == names.index(bone))[0]
                if len(idx) >= 8:
                    found.append((skin, len(idx), co[idx]))
        if not found:
            continue
        skin, _, pts = max(found, key=lambda f: (f[0], f[1]))
        s = np.clip(((pts - a) @ ab) / max(ab @ ab, 1e-9), 0, 1)
        d = float(np.percentile(np.linalg.norm(pts - (a + s[:, None] * ab), axis=1), 60))
        leg = bone.startswith(("thigh", "calf"))
        out[bone] = d * (LEG_MARGIN if leg else 0.95) if skin else d * (1.05 if leg else 0.9)
    return out


def _capsules(rig, radii):
    caps = []
    for bone, r in radii.items():
        pb = rig.pose.bones[bone]
        caps.append(ph.Capsule(tuple(rig.matrix_world @ pb.head), tuple(rig.matrix_world @ pb.tail), r))
    return caps


# --- baking --------------------------------------------------------------------------------------------

def _targets(rig, row):
    """Where the animation puts a chain's joints this frame: its bones at rest under their posed
    parents, joint by joint."""
    pts = []
    for name in row:
        pb = rig.pose.bones[name]
        pts.append(tuple(rig.matrix_world @ pb.head))
    pts.append(tuple(rig.matrix_world @ rig.pose.bones[row[-1]].tail))
    return pts


def _aim(rig, row, positions):
    """Turn each chain bone so it points at the next simulated joint (the bones before it already
    turned), and key it."""
    inv = rig.matrix_world.inverted()
    for i, name in enumerate(row):
        pb = rig.pose.bones[name]
        pb.rotation_mode = "QUATERNION"
        pb.rotation_quaternion = Quaternion()
        bpy.context.view_layer.update()
        head, tail = pb.head, pb.tail
        want = (inv @ Vector(positions[i + 1])) - (inv @ Vector(positions[i]))
        have = tail - head
        if want.length < 1e-9 or have.length < 1e-9:
            continue
        turn = have.rotation_difference(want)  # in armature space
        m = pb.matrix.copy()
        r = (turn.to_matrix().to_4x4() @ Matrix.Translation(-head))
        m = Matrix.Translation(head) @ r @ m
        pb.matrix = m
        # a spring bone only turns: keep its rotation clean (assigning a whole matrix lets rounding
        # creep into its position and scale, and over many clips that runs away)
        q = pb.rotation_quaternion.copy()
        if any(math.isnan(v) or math.isinf(v) for v in q) or q.magnitude < 1e-6:
            q = Quaternion()
        q.normalize()
        pb.rotation_quaternion = q
        pb.location = (0.0, 0.0, 0.0)
        pb.scale = (1.0, 1.0, 1.0)
        bpy.context.view_layer.update()


class HemWorld(ph.World):
    """The engine's world, and after every substep the hems held together: two neighbouring joints
    of a hem at the same height pulled back to `stretch` times their rest distance when they part
    further (they may come closer: the hem bunches), then the chains' lengths and the colliders again."""

    def __init__(self, **kw):
        super().__init__(**kw)
        self.hems = []  # (particle, particle, longest distance)
        self.hem_chains = []  # the hems' chains: their links, not only their joints, are kept out of the body

    def add_hem(self, sims, closed, stretch=HEM_STRETCH):
        """Tie a hem's chains (ph.Chain, in order round the piece) joint to joint, roots left out."""
        n = len(sims)
        self.hem_chains += list(sims)
        for k in range(n):
            j = k + 1
            if j == n:
                if not closed or n < 3:
                    break
                j = 0
            for pa, pb in list(zip(sims[k].particles, sims[j].particles))[1:]:
                self.hems.append((pa, pb, ph.length(ph.sub(pa.pos, pb.pos)) * stretch))

    def _substep(self, h):
        super()._substep(h)
        for ch in self.chains:
            if getattr(ch, "max_swing", None):
                limit_swing(ch, ch.max_swing)
        if not self.hems:
            return
        for _ in range(HEM_PASSES):
            for pa, pb, most in self.hems:
                d = ph.sub(pb.pos, pa.pos)
                dist = ph.length(d)
                if dist > most and dist > 1e-9:
                    fix = ph.mul(d, 0.5 * (dist - most) / dist)
                    pa.pos, pb.pos = ph.add(pa.pos, fix), ph.sub(pb.pos, fix)
                for col in self.colliders:  # the cloth across, between two chains, out of a leg too
                    push_link_out(pa, pb, col)
            for ch in self.hem_chains:
                for pa, pb in zip(ch.particles, ch.particles[1:]):
                    for col in self.colliders:
                        push_link_out(pa, pb, col)
            for ch in self.chains:
                for c in ch.links:
                    c.solve(ch.particles, h)
                for p in ch.particles[1:]:
                    for col in self.colliders:
                        col.push_out(p)
                if getattr(ch, "max_swing", None):
                    limit_swing(ch, ch.max_swing)


def limit_swing(chain, most):
    """Keep each link of a chain within `most` radians of the way the animation holds it (the link
    between its joints' targets), turning a link that swung further back to that cone; its length
    stays. Root first, so a joint moved carries the joints after it."""
    ps = chain.particles
    for i in range(1, len(ps)):
        a, b = ps[i - 1], ps[i]
        if b.inv_mass == 0.0 or a.target is None or b.target is None:
            continue
        d, t = ph.sub(b.pos, a.pos), ph.sub(b.target, a.target)
        dl, tl = ph.length(d), ph.length(t)
        if dl < 1e-9 or tl < 1e-9:
            continue
        dn, tn = ph.mul(d, 1.0 / dl), ph.mul(t, 1.0 / tl)
        cos = max(-1.0, min(1.0, ph.dot(dn, tn)))
        if cos >= math.cos(most):
            continue
        side = ph.sub(dn, ph.mul(tn, cos))  # the way d leans off t, across t
        sl = ph.length(side)
        if sl < 1e-9:  # straight back the other way: lean any way across
            o = (1.0, 0.0, 0.0) if abs(tn[0]) < 0.9 else (0.0, 1.0, 0.0)
            side = (tn[1] * o[2] - tn[2] * o[1], tn[2] * o[0] - tn[0] * o[2], tn[0] * o[1] - tn[1] * o[0])
            sl = ph.length(side)
        side = ph.mul(side, 1.0 / sl)
        want = ph.add(ph.mul(tn, math.cos(most)), ph.mul(side, math.sin(most)))
        new = ph.add(a.pos, ph.mul(want, dl))
        shift = ph.sub(new, b.pos)
        b.pos = new
        b.prev = ph.add(b.prev, shift)  # no speed from the turn itself
        for c in ps[i + 1:]:  # the rest of the chain comes along
            if c.inv_mass:
                c.pos, c.prev = ph.add(c.pos, shift), ph.add(c.prev, shift)


def _closest_between(p, q, a, b):
    """The closest points of segments p-q and a-b, as (s on p-q, t on a-b), each 0..1."""
    d1, d2, r = ph.sub(q, p), ph.sub(b, a), ph.sub(p, a)
    aa, ee, f = ph.dot(d1, d1), ph.dot(d2, d2), ph.dot(d2, r)
    if aa < 1e-12 and ee < 1e-12:
        return 0.0, 0.0
    if aa < 1e-12:
        return 0.0, min(1.0, max(0.0, f / ee))
    c = ph.dot(d1, r)
    if ee < 1e-12:
        return min(1.0, max(0.0, -c / aa)), 0.0
    bb = ph.dot(d1, d2)
    den = aa * ee - bb * bb
    s = min(1.0, max(0.0, (bb * f - c * ee) / den)) if den > 1e-12 else 0.0
    t = (bb * s + f) / ee
    if t < 0.0:
        t, s = 0.0, min(1.0, max(0.0, -c / aa))
    elif t > 1.0:
        t, s = 1.0, min(1.0, max(0.0, (bb - c) / aa))
    return s, t


def push_link_out(pa, pb, col):
    """Move a chain link (two joints) out of a capsule when the link between its joints passes
    through it (joints either side of a thigh, the cloth between them through it): both ends
    moved along the way out in proportion to how near each is (a fixed root stays)."""
    s, t = _closest_between(pa.pos, pb.pos, col.a, col.b)
    on = ph.lerp(pa.pos, pb.pos, s)
    axis = ph.lerp(col.a, col.b, t)
    d = ph.sub(on, axis)
    dist = ph.length(d)
    need = col.radius + (pa.radius * (1 - s) + pb.radius * s)
    if dist >= need:
        return False
    n = ph.norm(d) if dist > 1e-9 else (0.0, 0.0, -1.0)
    wa, wb = (1 - s) * pa.inv_mass, s * pb.inv_mass
    total = wa * wa + wb * wb
    if total < 1e-12:
        return False
    k = (need - dist) / total
    pa.pos = ph.add(pa.pos, ph.mul(n, k * wa))
    pb.pos = ph.add(pb.pos, ph.mul(n, k * wb))
    return True


def bake(rig, chains, radii, fps=24):
    """Simulate every chain through every clip (each clip twice; the second pass is keyed) and key
    the chain bones into the clip. Returns {clip: frames}."""
    if not chains:
        return {}
    scene = bpy.context.scene
    actions = [a for a in bpy.data.actions if rig.animation_data and a.name and not a.name.startswith("_")]
    done = {}
    for action in actions:
        rig.animation_data.action = action
        start, end = int(action.frame_range[0]), int(action.frame_range[1])
        scene.frame_set(start)
        world = HemWorld(substeps=4, iterations=4)
        sims = []
        for c in chains:
            mine = []
            for k, row in enumerate(c["bones"]):
                for name in row:
                    rig.pose.bones[name].rotation_mode = "QUATERNION"
                    rig.pose.bones[name].rotation_quaternion = Quaternion()
                bpy.context.view_layer.update()
                s = c["settings"]
                chain = ph.Chain(row[0], _targets(rig, row), s["stiffness"], s["drag"], s["gravity"], s["radius"])
                if s.get("max_swing"):
                    chain.max_swing = math.radians(float(s["max_swing"]))
                if c.get("hem"):
                    for p, r in zip(chain.particles, c["hem"]["radii"][k]):
                        p.radius = r
                world.add_chain(chain)
                sims.append((row, chain))
                mine.append(chain)
            if c.get("hem"):
                world.add_hem(mine, c["hem"]["closed"])
        for pass_no in range(2):
            for f in range(start, end + 1):
                scene.frame_set(f)
                world.colliders = _capsules(rig, radii)
                for row, chain in sims:
                    for name in row:
                        pb = rig.pose.bones[name]
                        pb.rotation_quaternion = Quaternion()
                        pb.location = (0.0, 0.0, 0.0)
                        pb.scale = (1.0, 1.0, 1.0)
                bpy.context.view_layer.update()
                for row, chain in sims:
                    chain.set_targets(_targets(rig, row))
                world.step(1.0 / fps)
                if pass_no == 1:
                    for row, chain in sims:
                        _aim(rig, row, chain.positions())
                        for name in row:
                            rig.pose.bones[name].keyframe_insert("rotation_quaternion", frame=f)
        done[action.name] = end - start + 1
    return done


def run(rig, pieces, body, fps=24):
    """Springs for a dressed character: chains added, colliders fitted, every clip baked."""
    chains = add_springs(rig, pieces)
    swinging = {c["piece"] for c in chains}
    radii = fit_colliders(rig, body, [o for o in pieces if o.name.split(".")[0] not in swinging and _kind(o) is None])
    for bone, r in radii.items():  # exported as extras: an engine (or the viewer) runs the springs live
        rig.data.bones[bone]["mg_collider"] = round(r, 4)
    baked = bake(rig, chains, radii, fps) if chains else {}
    return {"chains": [{"piece": c["piece"], "kind": c["kind"], "count": len(c["bones"]),
                        "bones": sum(len(r) for r in c["bones"])} for c in chains],
            "colliders": {k: round(v, 4) for k, v in radii.items()}, "baked": baked,
            "cover": clip_cover(rig) if chains else {}}


def clip_cover(rig, moments=4):
    """How much skin shows through the clothes as every clip plays (character_body.poke_through on
    `moments` frames spread over each clip, the springs baked in): {clip: {"worst", "frame"}}. The
    skeleton is left on the clip it was on."""
    from . import helpers
    scene = bpy.context.scene
    objs = [o for o in scene.objects if o.type == "MESH" and o.get(helpers.PART_KEY) and not o.get(OUTLINE_KEY)
            and o.visible_get()]
    if rig.animation_data is None:
        return {}
    was, out = rig.animation_data.action, {}
    for action in cb.clip_actions(rig):
        rig.animation_data.action = action
        a, b = (int(v) for v in action.frame_range)
        worst = (0.0, a)
        for k in range(moments):
            f = a + (b - a) * k // max(1, moments - 1)
            scene.frame_set(f)
            share = cb.poke_through(objs, skip_hands=True)["share"]
            worst = max(worst, (share, f))
        out[action.name] = {"worst": worst[0], "frame": worst[1]}
    rig.animation_data.action = was
    return out
