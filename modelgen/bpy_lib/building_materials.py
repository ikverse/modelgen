"""Materials for buildings built by the building path (OBJECTS_PLAN.md, Stage 1). Runs inside Blender.

One material per surface kind (wall, trim, roof, frame, glass, door...), each from the sheet's
{material, color}. Patterns are laid in metres on the part's own coordinates, and the parts are never
scaled, so a brick is the same size on every face: courses of 75 mm (a 65 mm brick and a 10 mm joint).

New kinds here, beside bpy_lib.materials: plaster, slate, clay tiles, metal roof (standing seams),
timber boards, thatch, shingles and ashlar stone. Glass is always dark and opaque; "glass_lit" is the
warm glow of the quarter of windows lit for a night scene.
"""

from . import materials as m

BRICK_HEIGHT = 0.065
BRICK_JOINT = 0.010     # a course is 75 mm
LIT = (1.0, 0.78, 0.45)


def _rgb(hexcol):
    h = str(hexcol).lstrip("#")
    return tuple(int(h[i:i + 2], 16) / 255 for i in (0, 2, 4))


def _darker(c, k=0.55):
    return tuple(v * k for v in c)


def plaster(color=(0.92, 0.89, 0.82), roughness=0.9, name="plaster"):
    """Render or limewash: an even colour with soft patches and a fine trowelled grain."""
    lin = m._linear(color)
    mat, nt, bsdf = m._new(name, lin, 0.0, roughness)
    m._mottled(nt, bsdf, lin, 1.5, 0.05, 45.0, 0.12, 0.0015)
    return mat


def ashlar(color=(0.75, 0.68, 0.55), name="ashlar"):
    """Dressed stone in courses of large blocks (0.6 x 0.3 m) with fine joints."""
    return m._courses(name, color, _darker(color, 0.78), 0.6, 0.3, 0.008, 0.12, 0.8, 0.3)


def slate(color=(0.22, 0.23, 0.27), name="slate"):
    """Slates in rows (0.3 x 0.2 m showing), each row shifted half a slate."""
    return m._courses(name, color, _darker(color, 0.4), 0.3, 0.19, 0.01, 0.18, 0.55, 0.8)


def clay_tiles(color=(0.66, 0.31, 0.18), name="clay_tiles"):
    return m.roof_tiles(color=color, tile_width=0.22, tile_height=0.17, variation=0.25, name=name)


def shingles(color=(0.25, 0.25, 0.26), name="shingles"):
    return m._courses(name, color, _darker(color, 0.45), 0.34, 0.14, 0.008, 0.2, 0.85, 0.6)


def metal_roof(color=(0.36, 0.38, 0.40), name="metal_roof"):
    """Standing-seam sheet: a raised seam every 0.5 m running down the slope."""
    return m._courses(name, color, _darker(color, 0.6), 0.5, 1000.0, 0.03, 0.04, 0.45, 0.5)


def timber_boards(color=(0.85, 0.83, 0.78), name="timber_boards"):
    """Lapped weatherboards, 0.2 m to the course, in long lengths."""
    return m._courses(name, color, _darker(color, 0.7), 4.0, 0.19, 0.012, 0.06, 0.7, 0.5)


def thatch(color=(0.66, 0.55, 0.33), name="thatch"):
    lin = m._linear(color)
    mat, nt, bsdf = m._new(name, lin, 0.0, 0.95)
    m._mottled(nt, bsdf, lin, 6.0, 0.25, 120.0, 0.6, 0.01)
    return mat


def brick(color=(0.52, 0.25, 0.18), name="brick"):
    return m.brick(color=color, mortar=(0.68, 0.66, 0.62), brick_width=0.215, brick_height=BRICK_HEIGHT,
                   mortar_width=BRICK_JOINT, variation=0.28, name=name)


def grid_glass(color, bars, cell_w, cell_h, bar, name="grid_glass"):
    """Dark window glass seen through glazing bars or a lattice that are not in the mesh: a square
    grid of bars (no offset rows) in the frame colour over the glass. A game file keeps only the
    glass colour."""
    lin, bar_lin = m._linear(color), m._linear(bars)
    mat, nt, bsdf = m._new(name, lin, 0.0, 0.08)
    m._set(bsdf, "coat", 1.0)
    m._set(bsdf, "coat_roughness", 0.02)
    tex = nt.nodes.new("ShaderNodeTexBrick")
    tex.offset = 0.0
    tex.offset_frequency = 1
    tex.squash = 1.0
    tex.inputs["Scale"].default_value = 1.0
    tex.inputs["Color1"].default_value = m._rgba(lin)
    tex.inputs["Color2"].default_value = m._rgba(lin)
    tex.inputs["Mortar"].default_value = m._rgba(bar_lin)
    tex.inputs["Mortar Size"].default_value = bar / 2
    tex.inputs["Mortar Smooth"].default_value = 0.0
    tex.inputs["Brick Width"].default_value = cell_w + bar
    tex.inputs["Row Height"].default_value = cell_h + bar
    m._link(nt, m._wall_coords(nt), tex.inputs["Vector"])
    m._link(nt, tex.outputs["Color"], m._socket(bsdf, "base_color"))
    m._link(nt, m._map_range(nt, tex.outputs["Fac"], 0.08, 0.55), m._socket(bsdf, "roughness"))
    return mat


MADE_KEY = "mg_building_surface"  # on a material: what it was made for, so a second building reuses it


def of(kind, hexcol, surface):
    """The material for one surface: kind is the sheet's material word, hexcol its colour. Asked for
    again with the same three (a second house of a scene's village), the same material is given: one
    material, one set of baked pictures."""
    import bpy
    key = f"{surface}|{kind}|{str(hexcol).lower()}"
    for mat in bpy.data.materials:
        if mat.get(MADE_KEY) == key:
            return mat
    mat = _make(kind, hexcol, surface)
    mat[MADE_KEY] = key
    return mat


def _make(kind, hexcol, surface):
    c = _rgb(hexcol)
    name = f"{surface}_{kind}"
    if surface == "glass":
        return m.window_glass(color=c, name="window_glass")
    if surface == "glass_lit":
        return m.lamp(color=LIT, glow=2.5, name="window_lit")
    if kind == "brick":
        return brick(c, name)
    if kind == "plaster":
        return plaster(c, name=name)
    if kind == "stone":
        return ashlar(c, name) if surface == "wall" else m.stone(color=c, mottle=0.12, scale=3.0, name=name)
    if kind == "concrete":
        return m.concrete(color=c, name=name)
    if kind == "timber":
        if surface == "wall":
            return timber_boards(c, name)
        return m.painted(color=c, roughness=0.65, wear=0.0, name=name)
    if kind == "metal":
        return m.painted(color=c, roughness=0.4, wear=0.0, name=name) if surface != "dome" else \
            m.brushed_metal(color=c, roughness=0.45, name=name)
    if kind == "slate":
        return slate(c, name)
    if kind == "clay_tiles":
        return clay_tiles(c, name)
    if kind == "metal_roof":
        return metal_roof(c, name)
    if kind == "thatch":
        return thatch(c, name)
    if kind == "shingles":
        return shingles(c, name)
    if kind == "glass":
        return m.window_glass(color=c, name=name)
    return m.painted(color=c, roughness=0.45, wear=0.0, name=name)


# which sheet surface fills each slot the building's pieces carry
SLOT_SURFACE = {"wall": "wall", "plinth": "plinth", "trim": "trim", "frame": "frame", "glass": "glass",
                "glass_lit": "glass_lit", "glass_lattice": "glass", "glass_bars": "glass", "door": "door", "roof": "roof", "metal": "metal", "timber": "timber",
                "dome": "dome", "sign": "sign", "awning": "awning", "shutter": "shutter", "spandrel": "spandrel",
                "stone": "trim", "deck": "roof"}
TRIM_REVEALS = ("georgian", "victorian", "dutch_canal", "art_deco", "islamic")


def apply(parts, surfaces):
    """Fill every slot of every part from the sheet's surfaces ({surface: {material, color}})."""
    style = surfaces.get("_style")
    made = {}

    def get(slot):
        if slot not in made:
            surf = SLOT_SURFACE.get(slot, "wall")
            if slot == "reveal":
                surf = "trim" if style in TRIM_REVEALS and surfaces["wall"]["material"] == "brick" else "wall"
            if slot == "glass_lit":
                made[slot] = of("glass", "#000000", "glass_lit")
            elif slot in ("glass_lattice", "glass_bars"):
                lattice = slot == "glass_lattice"
                made[slot] = grid_glass(_rgb(surfaces["glass"]["color"]), _rgb(surfaces["frame"]["color"]),
                                        0.16 if lattice else 0.3, 0.16 if lattice else 0.4, 0.028, slot)
            else:
                spec = surfaces.get(surf) or surfaces["wall"]
                made[slot] = of(spec["material"], spec["color"], surf)
        return made[slot]

    for objs in parts.values():
        for obj in objs:
            slots = [mat.get("mg_slot") for mat in obj.data.materials if mat is not None and mat.get("mg_slot")]
            for slot in slots:
                m.assign_slot(obj, slot, get(slot))
