"""The device path (OBJECTS_PLAN.md, Stage 5): cased electronic devices built whole from a sheet.

Types: phone, tablet, laptop, TV, monitor, console, camera, speaker, remote, and a `box` device for
the family's other cased things (router, radio, calculator, clock, keyboard, microwave, toaster,
printer). Each has a size preset from real products, and its pieces come from the device kit
(bpy_lib/kits.py: k.device_shell, k.pocket, k.slots, k.plate, k.round_button, k.port, k.screen,
k.camera_island, k.key_grid, k.hinge, k.speaker_holes), placed by plain Python here and built by
bpy_lib/prop.py in one Blender run.

No brand look-alikes: the cleaner refuses camera layouts that belong to one maker (three lenses in a
square corner island, a camera bar across the whole back, a big round island in the middle) and a
screen notch; a device never carries a logo or lettering.
"""

import math
import random

from . import SheetError, SheetPath
from ..tools import inventory
from ..tools import prop as tp

TRIANGLES = 6000

# Real connector openings (width, height) in metres, the same table as kits.PORTS.
PORTS = {"usb_c": (0.00834, 0.00256), "usb_a": (0.0120, 0.0045), "hdmi": (0.0140, 0.00455),
         "mini_hdmi": (0.0104, 0.0024), "jack": (0.0036, 0.0036), "ethernet": (0.0160, 0.0135),
         "dc_barrel": (0.0062, 0.0062), "micro_sd": (0.0115, 0.0012), "sim_tray": (0.0155, 0.0040)}

# Size presets, metres, (least, usual, most), measured on current products of each kind.
PRESETS = {
    "phone": {"width": (0.0700, 0.0745, 0.0780), "height": (0.1460, 0.1600, 0.1650),
              "depth": (0.0074, 0.0082, 0.0092), "corner": (0.0085, 0.0105, 0.0125), "border": (0.0012, 0.0018, 0.0026)},
    "tablet": {"width": (0.1700, 0.1780, 0.1900), "height": (0.2450, 0.2500, 0.2800),
               "depth": (0.0055, 0.0063, 0.0075), "corner": (0.0110, 0.0150, 0.0180), "border": (0.0060, 0.0085, 0.0110)},
    "laptop": {"width": (0.2980, 0.3130, 0.3560), "height": (0.2080, 0.2210, 0.2480),
               "depth": (0.0110, 0.0150, 0.0190), "corner": (0.0050, 0.0080, 0.0110), "border": (0.0045, 0.0060, 0.0090)},
    "tv": {"width": (0.7300, 1.2280, 1.6500), "height": (0.4300, 0.7070, 0.9500),
           "depth": (0.0250, 0.0450, 0.0650), "corner": (0.0020, 0.0030, 0.0050), "border": (0.0050, 0.0080, 0.0120)},
    "monitor": {"width": (0.5300, 0.6140, 0.7100), "height": (0.3150, 0.3700, 0.4200),
                "depth": (0.0400, 0.0500, 0.0650), "corner": (0.0020, 0.0040, 0.0060), "border": (0.0050, 0.0075, 0.0110)},
    "console": {"width": (0.2600, 0.2900, 0.3300), "height": (0.0500, 0.0650, 0.0850),
                "depth": (0.2100, 0.2600, 0.3100), "corner": (0.0040, 0.0080, 0.0150)},
    "camera": {"width": (0.1150, 0.1270, 0.1380), "height": (0.0680, 0.0780, 0.0920),
               "depth": (0.0330, 0.0400, 0.0480), "corner": (0.0040, 0.0070, 0.0100)},
    "speaker": {"width": (0.1500, 0.1800, 0.2200), "height": (0.2500, 0.3000, 0.3600),
                "depth": (0.1800, 0.2200, 0.2800), "corner": (0.0020, 0.0040, 0.0080)},
    "remote": {"width": (0.0380, 0.0440, 0.0520), "height": (0.1500, 0.1750, 0.2100),
               "depth": (0.0150, 0.0180, 0.0230), "corner": (0.0080, 0.0140, 0.0200)},
    "handheld": {"width": (0.0800, 0.0900, 0.1000), "height": (0.1300, 0.1480, 0.1600),
                 "depth": (0.0220, 0.0280, 0.0340), "corner": (0.0050, 0.0080, 0.0120)},
    "box": {"width": (0.0700, 0.3000, 0.5200), "height": (0.0100, 0.1500, 0.3200),
            "depth": (0.0500, 0.2000, 0.4200), "corner": (0.0020, 0.0080, 0.0350)},
}

# The box devices: their real sizes (width across the front, height, depth front to back).
BOXES = {
    "router": {"width": (0.20, 0.23, 0.26), "height": (0.030, 0.038, 0.045), "depth": (0.12, 0.14, 0.16),
               "corner": (0.004, 0.008, 0.012)},
    "radio": {"width": (0.22, 0.26, 0.30), "height": (0.13, 0.15, 0.18), "depth": (0.07, 0.085, 0.10),
              "corner": (0.008, 0.014, 0.022)},
    "calculator": {"width": (0.075, 0.08, 0.085), "height": (0.010, 0.013, 0.016), "depth": (0.145, 0.155, 0.165),
                   "corner": (0.003, 0.004, 0.005)},
    "clock": {"width": (0.12, 0.145, 0.17), "height": (0.06, 0.075, 0.09), "depth": (0.06, 0.07, 0.08),
              "corner": (0.008, 0.014, 0.02)},
    "keyboard": {"width": (0.35, 0.44, 0.45), "height": (0.022, 0.028, 0.035), "depth": (0.125, 0.135, 0.15),
                 "corner": (0.004, 0.006, 0.008)},
    "microwave": {"width": (0.45, 0.48, 0.52), "height": (0.26, 0.28, 0.31), "depth": (0.35, 0.38, 0.42),
                  "corner": (0.004, 0.008, 0.012)},
    "toaster": {"width": (0.26, 0.29, 0.32), "height": (0.18, 0.195, 0.21), "depth": (0.15, 0.175, 0.20),
                "corner": (0.02, 0.03, 0.04)},
    "printer": {"width": (0.38, 0.42, 0.45), "height": (0.15, 0.19, 0.25), "depth": (0.30, 0.34, 0.40),
                "corner": (0.004, 0.008, 0.012)},
    "generic": {"width": (0.07, 0.2, 0.5), "height": (0.02, 0.1, 0.3), "depth": (0.05, 0.15, 0.4),
                "corner": (0.003, 0.008, 0.02)},
}

TYPES = list(PRESETS)
CAMERA_LAYOUTS = ("corner_pill", "twin_stack", "offset_block")
BRAND_LAYOUTS = {"square_corner_trio": "three lenses in a square corner island is one maker's signature",
                 "full_width_bar": "a camera bar across the whole back is one maker's signature",
                 "round_centre": "a big round camera island in the middle is one maker's signature",
                 "notch": "a notch cut into the top of the screen is one maker's signature"}
FINISHES = {"graphite": "#3a3c40", "silver": "#c8cacd", "black": "#16171a", "white": "#ecebe7", "blue": "#3d5a80",
            "green": "#4f6b58", "pink": "#d9a9b0", "gold": "#cdb48a"}
WORDS = {"phone": r"phones?|smartphones?|mobile phones?|cell ?phones?", "tablet": r"tablets?",
         "laptop": r"laptops?|notebook computers?|netbooks?", "tv": r"tvs?|televisions?",
         "monitor": r"monitors?|computer screens?|displays?", "console": r"(game |games )?consoles?",
         "camera": r"cameras?", "handheld": r"handhelds?|handheld (game )?consoles?|game ?boys?", "speaker": r"speakers?|loudspeakers?|smart speakers?", "remote": r"remotes?|remote controls?",
         "box": r"routers?|radios?|calculators?|clocks?|keyboards?|microwaves?|toasters?|printers?"}
BOX_WORDS = {"router": "router", "radio": "radio", "calculator": "calculator", "clock": "clock", "keyboard": "keyboard",
             "microwave": "microwave", "toaster": "toaster", "printer": "printer"}


def type_of(text):
    import re
    text = str(text or "").lower()
    best, where = None, -1
    for kind, rx in WORDS.items():
        for m in re.finditer(rf"\b({rx})\b", text):
            if m.start() > where:
                best, where = kind, m.start()
    if best == "console" and re.search(r"hand ?held|game ?boy", text):
        return "handheld"
    return best


def _box_kind(raw_type):
    for w, k in BOX_WORDS.items():
        if w in raw_type:
            return k
    return None


def clean(raw):
    """(sheet, assumed): a device sheet checked against its real sizes and filled in."""
    if not isinstance(raw, dict):
        raise SheetError("the sheet must be an object")
    assumed = []
    given = str(raw.get("type") or "").strip().lower().replace("_", " ")
    typ = given.replace(" ", "_") if given.replace(" ", "_") in PRESETS else type_of(given)
    box_kind = None
    if typ is None and _box_kind(given):
        typ = "box"
    if typ is None:
        raise SheetError("type must be one of: " + ", ".join(TYPES) + " (box: router, radio, calculator, clock, "
                         "keyboard, microwave, toaster, printer)")
    if typ == "box":
        box_kind = str(raw.get("kind") or _box_kind(given) or "generic").strip().lower()
        if box_kind not in BOXES:
            raise SheetError("kind must be one of: " + ", ".join(BOXES) + " for a box device")
    for key in ("camera_layout", "screen_shape"):
        v = str(raw.get(key) or "").strip().lower()
        if v in BRAND_LAYOUTS:
            raise SheetError(f"{key} {v}: {BRAND_LAYOUTS[v]}; use one of: " + ", ".join(CAMERA_LAYOUTS if key ==
                             "camera_layout" else ("rounded", "punch_hole")))
    seed = tp.seed_of(raw)
    rng = random.Random(f"device-{typ}-{box_kind}-{seed}")
    preset = BOXES[box_kind] if box_kind else PRESETS[typ]
    sheet = {"type": typ, "seed": seed}
    if box_kind:
        sheet["kind"] = box_kind
    for key, rg in preset.items():
        sheet[key] = tp.number(raw, key, rg, rng, assumed, unit=" m")
    if typ in ("phone", "tablet"):
        sheet["camera_layout"] = tp.choice(raw, "camera_layout", CAMERA_LAYOUTS, rng.choice(CAMERA_LAYOUTS))
        sheet["lenses"] = tp.number(raw, "lenses", (1, 2 if typ == "phone" else 1, 3 if typ == "phone" else 2), rng,
                                    assumed, unit="", whole=True)
        if sheet["camera_layout"] == "twin_stack":
            sheet["lenses"] = min(2, sheet["lenses"])
        sheet["screen_shape"] = tp.choice(raw, "screen_shape", ("rounded", "punch_hole"), "punch_hole")
        sheet["flat_sides"] = tp.flag(raw, "flat_sides", rng.random() < 0.5)
    if typ == "laptop":
        sheet["open_deg"] = tp.number(raw, "open_deg", (95, 115, 135), rng, assumed, unit="°")
    if typ in ("tv", "monitor"):
        sheet["stand"] = tp.choice(raw, "stand", ("feet", "pedestal"), "feet" if typ == "tv" else "pedestal")
    if typ == "console":
        sheet["form"] = tp.choice(raw, "form", ("flat", "tower"), rng.choice(("flat", "tower")))
        if sheet["form"] == "tower":
            w, h, d = sheet["height"] * 1.6, sheet["width"] * 1.05, sheet["depth"]
            sheet["width"], sheet["height"], sheet["depth"] = round(min(0.12, max(0.085, w)), 4), round(h, 4), d
        sheet["disc"] = tp.flag(raw, "disc", rng.random() < 0.5)
    if typ == "camera":
        sheet["lens_length"] = tp.number(raw, "lens_length", (0.025, 0.06, 0.11), rng, assumed)
    if typ == "speaker":
        sheet["form"] = tp.choice(raw, "form", ("bookshelf", "smart"), "bookshelf")
        if sheet["form"] == "smart":
            sheet["width"] = sheet["depth"] = round(min(0.13, max(0.09, sheet["width"] * 0.6)), 4)
            sheet["height"] = round(min(0.2, max(0.14, sheet["height"] * 0.55)), 4)
    finish = tp.choice(raw, "finish", tuple(FINISHES), rng.choice(("graphite", "silver", "black", "blue", "green")))
    sheet["finish"] = finish
    defaults = {"case": FINISHES[finish], "accent": FINISHES[finish], "screen": "#3d6fd8"}
    if typ in ("tv", "monitor", "console", "camera", "remote", "box", "speaker", "handheld"):
        defaults["case"] = {"silver": "#c8cacd", "white": "#ecebe7"}.get(finish, "#1d1e21")
        defaults["accent"] = "#2a2b2f" if defaults["case"] != "#1d1e21" else "#3a3c40"
    if typ == "speaker":
        defaults.update({"case": "#3b2a1e" if sheet["form"] == "bookshelf" else "#55585e", "accent": "#18181a"})
    sheet["colours"] = tp.colours(raw, defaults, assumed)
    return sheet, assumed


# --- the layout ------------------------------------------------------------------------------------

def _rect(cu, cv, w, h, r):
    return [tp._r(cu), tp._r(cv), tp._r(w), tp._r(h), tp._r(max(1e-5, min(r, w / 2 - 1e-5, h / 2 - 1e-5)))]


PORT_NAMES = {"usb_c": "USB-C port", "sim_tray": "SIM tray", "hdmi": "HDMI port", "usb_a": "USB-A port",
              "jack": "headphone jack", "power": "power socket", "sd": "SD card slot"}
PLATE_NAMES = {"button": "keys in wells", "glass": "front glass", "back": "back glass", "cam": "front camera",
               "flash_base": "flash", "flash": "flash", "lens": "lens", "keycap": "keys", "trackpad": "trackpad"}
KIT_NAMES = {"camera_island": "camera island with lenses", "screen": "screen", "round_button": "round buttons",
             "dpad": "direction pad", "key_grid": "keyboard keys", "hinge": "hinge", "port": "port"}


def _feature_of(part, fn, args):
    """What a kit piece of a device is, in plain words, from its kit function and its own name."""
    if fn == "plate":
        name = str((args or {}).get("name") or "")
        return PLATE_NAMES.get(name) or (name.replace("_", " ") if name else f"{part} plate")
    return KIT_NAMES.get(fn) or fn.replace("_", " ")


class Device:
    """One device's parts: a case (a k.device_shell with its cuts) and the pieces set into it."""

    def __init__(self, sheet):
        self.s = sheet
        self.m = tp.Model()
        self.facts = self.m.facts
        self.facts.update({"ports": [], "screens": [], "buttons": []})
        self.lift = 0.0  # feet are laid out below z = 0; finish() raises the whole model onto them

    def finish(self):
        if self.lift:
            for pieces in self.m.parts.values():
                for pc in pieces:
                    pc.setdefault("place", []).append({"move": [0.0, 0.0, tp._r(self.lift)]})

    def shell(self, part, w, h, d, corner, edge=0.0015, ops=(), move=(0, 0, 0), place=None, role="foot", corners=None):
        args = {"width": tp._r(w), "height": tp._r(h), "depth": tp._r(d), "corner_radius": tp._r(corner),
                "edge_radius": tp._r(edge)}
        if corners:
            args["corners"] = corners
        piece = tp.kit("device_shell", args, ops, move)
        if place:
            piece["place"] = place
        self.m.add(part, piece, role=role, feature=self.m.tag or ("case" if part == "case" else f"{part} shell"))
        return piece

    def piece(self, part, fn, args, move=(0, 0, 0), place=None, ops=()):
        piece = tp.kit(fn, args, ops, move)
        if place:
            piece["place"] = place
        self.m.add(part, piece, feature=self.m.tag or _feature_of(part, fn, args))
        return piece

    def port(self, ops, kind, center, face, along="u", depth=None):
        op = {"op": "port", "kind": kind, "center": [tp._r(v) for v in center], "face": face, "along": along}
        if depth is not None:
            op["depth"] = tp._r(depth)
        ops.append(op)
        self.facts["ports"].append({"kind": kind, "face": face})
        self.m.note(PORT_NAMES.get(kind, f"{kind.replace('_', ' ')} port"), part="case", surface="case", face=face,
                    centre=[tp._r(v) for v in center], depth=tp._r(depth) if depth is not None else None)

    def button(self, ops, part, face, plane, well, proud=0.0005, gap=0.0003, slot="button", sink=0.0006):
        """A rectangular button in its well: the well cut in the case, the key a plate `gap` smaller all
        round, standing `proud` out of the face."""
        cu, cv, w, h, r = well
        ops.append({"op": "pocket", "rect": _rect(cu, cv, w, h, r), "depth": tp._r(sink), "face": face, "slot": "pocket"})
        key = _rect(cu, cv, w - 2 * gap, h - 2 * gap, max(1e-5, r - gap))
        self.piece(part, "plate", {"rect": key, "thickness": tp._r(sink + proud), "face": face, "plane": tp._r(plane),
                                   "sink": tp._r(sink), "slot": slot, "name": "button"})
        self.facts["buttons"].append({"well": _rect(cu, cv, w, h, r), "key": key, "gap": gap})


def _phone(dv, s):
    W, H, T, cr, border = s["width"], s["height"], s["depth"], s["corner"], s["border"]
    tablet = s["type"] == "tablet"
    edge = 0.0012 if s["flat_sides"] else min(T * 0.42, 0.0032)
    rim = 0.0005 if not tablet else 0.0007
    ops = []
    glass = _rect(0, H / 2, W - 2 * rim, H - 2 * rim, cr - rim)
    ops.append({"op": "pocket", "rect": glass, "depth": 0.0008, "face": "front", "slot": "pocket"})
    ops.append({"op": "pocket", "rect": glass, "depth": 0.0006, "face": "back", "slot": "pocket"})
    # bottom: USB-C in the middle, the speaker's row of holes on one side, a microphone on the other
    dv.port(ops, "usb_c", (0.0, 0.0), "bottom")
    hole = 0.0011 if not tablet else 0.0012
    n = 6 if not tablet else 8
    dv.m.note("speaker holes", part="case", surface="case", count=n, hole=hole, depth=0.0015, face="bottom")
    ops.append({"op": "slots", "center": [tp._r(W * 0.2 + (0.002 if tablet else 0)), 0.0], "count": n,
                "slot_size": [hole, hole], "pitch": tp._r(hole * 1.9), "angle_deg": 90.0, "depth": 0.0015,
                "face": "bottom", "slot": "slot"})
    ops.append({"op": "slots", "center": [tp._r(-W * 0.2), 0.0], "count": 1 if not tablet else n,
                "slot_size": [0.0008, 0.0008] if not tablet else [hole, hole], "pitch": tp._r(hole * 1.9),
                "angle_deg": 90.0, "depth": 0.0015, "face": "bottom", "slot": "slot"})
    ops.append({"op": "slots", "center": [tp._r(-W * 0.18), 0.0], "count": 1, "slot_size": [0.0008, 0.0008],
                "pitch": 0.002, "angle_deg": 90.0, "depth": 0.0015, "face": "top", "slot": "slot"})
    if not tablet:
        dv.port(ops, "sim_tray", (0.0, H * 0.7), "left", along="v")
    # antenna lines across the frame, two near each end of both long sides
    if not tablet:
        for face in ("left", "right"):
            for z in (H * 0.08, H * 0.92):
                ops.append({"op": "slots", "center": [0.0, tp._r(z)], "count": 1, "slot_size": [0.0008, tp._r(T + 0.004)],
                            "pitch": 0.001, "angle_deg": 0.0, "depth": 0.0004, "face": face, "slot": "seam"})
    # the side keys on the right: the volume rocker above the power key
    bw = min(0.0022, T * 0.3)
    vol = (H * 0.67, 0.022 if not tablet else 0.03)
    pwr = (H * 0.53, 0.011) if not tablet else (H * 0.9, 0.012)
    face_k, plane_k = ("right", W / 2) if not tablet else ("top", H)
    if tablet:
        dv.button(ops, "keys", "right", W / 2, (0.0, vol[0], bw, vol[1], bw / 2))
        dv.button(ops, "keys", "top", H, (W * 0.3, 0.0, pwr[1], bw, bw / 2))
    else:
        dv.button(ops, "keys", face_k, plane_k, (0.0, vol[0], bw, vol[1], bw / 2))
        dv.button(ops, "keys", face_k, plane_k, (0.0, pwr[0], bw, pwr[1], bw / 2))
    dv.shell("case", W, H, T, cr, edge, ops)
    # the front glass: black where it covers the border, the lit screen inside it
    dv.piece("screen", "plate", {"rect": _rect(0, H / 2, W - 2 * rim - 0.0003, H - 2 * rim - 0.0003, cr - rim - 0.00015),
                                 "thickness": 0.0008, "face": "front", "shell_depth": tp._r(T), "sink": 0.0008,
                                 "slot": "bezel", "name": "glass"})
    sw, sh = W - 2 * rim - 2 * border, H - 2 * rim - 2 * border - (0.0008 if not tablet else 0.0)
    sr = max(0.002, cr - rim - border * 0.6)
    screen = _rect(0, H / 2, sw, sh, sr)
    hole = None
    if s["screen_shape"] == "punch_hole" and not tablet:
        hole = [0.0, tp._r(H / 2 + sh / 2 - 0.0055), 0.0017]
    args = {"rect": screen, "thickness": 0.00008, "face": "front", "plane": tp._r(-T / 2), "sink": 0.0, "slot": "screen"}
    if hole:
        args["hole"] = hole
    dv.piece("screen", "screen", args)
    if tablet:  # the front camera sits in the border
        dv.piece("screen", "plate", {"rect": _rect(0, H - rim - border / 2, 0.0024, 0.0024, 0.0012), "thickness": 0.00008,
                                     "face": "front", "plane": tp._r(-T / 2), "sink": 0.0, "slot": "lens", "name": "cam"})
    dv.facts["screens"].append({"bezel": _rect(0, H / 2, W - 2 * rim, H - 2 * rim, cr - rim), "screen": screen})
    # the back glass and the camera, at the top left as seen from behind (+x)
    dv.piece("case", "plate", {"rect": _rect(0, H / 2, W - 2 * rim - 0.0003, H - 2 * rim - 0.0003, cr - rim - 0.00015),
                               "thickness": 0.0006, "face": "back", "shell_depth": tp._r(T), "sink": 0.0006, "slot": "back",
                               "name": "back"})
    lay = s["camera_layout"]
    n = s["lenses"]
    lens_r = 0.0042 if not tablet else 0.0038
    m = 0.008 if not tablet else 0.012
    top = H - m
    x0 = W / 2 - m
    if lay == "corner_pill":
        iw = 2 * lens_r + 0.0055
        ih = n * (2 * lens_r + 0.003) + 0.003
        cu = x0 - iw / 2
        lenses = [[tp._r(cu), tp._r(top - 0.0015 - (2 * lens_r + 0.003) * (i + 0.5)), lens_r] for i in range(n)]
        dv.piece("camera", "camera_island", {"rect": _rect(cu, top - ih / 2, iw, ih, iw / 2), "height": 0.0011,
                                             "lenses": lenses, "flash": [tp._r(cu - iw / 2 - 0.0045), tp._r(top - 0.004),
                                                                         0.0018],
                                             "face": "back", "shell_depth": tp._r(T), "slot": "island"})
        dv.piece("camera", "plate", {"rect": _rect(cu - iw / 2 - 0.0045, top - 0.004, 0.0045, 0.0045, 0.00225),
                                     "thickness": 0.0003, "face": "back", "shell_depth": tp._r(T), "sink": 0.0001,
                                     "slot": "island", "name": "flash_base"})
    elif lay == "twin_stack":
        for i in range(n):
            cv = top - lens_r - 0.0015 - i * (2 * lens_r + 0.0045)
            side = 2 * lens_r + 0.0028
            dv.piece("camera", "camera_island", {"rect": _rect(x0 - side / 2, cv, side, side, side / 2), "height": 0.0009,
                                                 "lenses": [[tp._r(x0 - side / 2), tp._r(cv), lens_r]], "face": "back",
                                                 "shell_depth": tp._r(T), "slot": "lens_ring"})
        dv.piece("camera", "plate", {"rect": _rect(x0 - lens_r - 0.0014, top - n * (2 * lens_r + 0.0045) - 0.002, 0.0036,
                                                   0.0036, 0.0018), "thickness": 0.0002, "face": "back",
                                     "shell_depth": tp._r(T), "sink": 0.0, "slot": "flash", "name": "flash"})
    else:  # offset_block: a wide rounded block across part of the top, lenses side by side
        ih = 2 * lens_r + 0.007
        iw = n * (2 * lens_r + 0.0035) + 0.009
        cu = x0 - iw / 2
        lenses = [[tp._r(x0 - 0.0035 - lens_r - i * (2 * lens_r + 0.0035)), tp._r(top - ih / 2), lens_r] for i in range(n)]
        dv.piece("camera", "camera_island", {"rect": _rect(cu, top - ih / 2, iw, ih, 0.004), "height": 0.0012,
                                             "lenses": lenses, "flash": [tp._r(cu - iw / 2 + 0.0035), tp._r(top - ih / 2), 0.0016],
                                             "face": "back", "shell_depth": tp._r(T), "slot": "island"})
    dv.facts.update({"case": [W, T, H], "camera_layout": lay})
    for p in ("screen", "keys", "camera"):
        dv.m.join("case", p)


def _laptop(dv, s):
    W, D, T, cr, border = s["width"], s["height"], s["depth"], s["corner"], s["border"]
    lid_t = 0.0055
    lid_h = D - 0.006
    ops = []
    unit = min(0.0185, (W - 0.034) / 15)
    rows = [[1] * 14 + [1], [1] * 13 + [2], [1.5] + [1] * 12 + [1.5], [1.75] + [1] * 11 + [2.25],
            [2.25] + [1] * 10 + [2.75], [1.25, 1, 1.25, 1.25, 5, 1.25, 1, 1, 1, 1]]
    kw, kh = 15 * unit + 0.003, 6 * unit + 0.003
    ky1 = D / 2 - 0.018  # the far edge of the keyboard well (toward the hinge)
    ops.append({"op": "pocket", "rect": _rect(0, ky1 - kh / 2, kw, kh, 0.002), "depth": 0.0012, "face": "top",
                "slot": "pocket"})
    pad_w, pad_h = min(0.13, W * 0.4), min(0.08, D - kh - 0.05)
    py = -D / 2 + 0.012 + pad_h / 2
    ops.append({"op": "pocket", "rect": _rect(0, py, pad_w, pad_h, 0.004), "depth": 0.0005, "face": "top",
                "slot": "pocket"})
    if W > 0.32:  # speaker grilles beside the keyboard
        for sx in (-1, 1):
            gx = sx * (kw / 2 + (W / 2 - kw / 2) / 2)
            ops.append({"op": "pocket", "rect": _rect(gx, ky1 - kh / 2, (W / 2 - kw / 2) - 0.008, kh, 0.002),
                        "depth": 0.0003, "face": "top", "slot": "pocket"})
            dv.piece("keys", "plate", {"rect": _rect(gx, ky1 - kh / 2, (W / 2 - kw / 2) - 0.0084, kh - 0.0004, 0.0018),
                                       "thickness": 0.0003, "face": "top", "plane": tp._r(T), "sink": 0.0003,
                                       "slot": "grille", "name": "grille"})
    for yc in (0.03, 0.018):
        dv.port(ops, "usb_c", (tp._r(yc), tp._r(T / 2)), "left", along="u")
    dv.port(ops, "jack", (0.03, tp._r(T / 2)), "right")
    feet = [(-(W / 2 - 0.03), -(D / 2 - 0.025), 0.012), (W / 2 - 0.03, -(D / 2 - 0.025), 0.012), (0.0, D / 2 - 0.025, W * 0.6)]
    for fx, fy, fw in feet:
        dv.piece("case", "plate", {"rect": _rect(fx, fy, fw, 0.006, 0.003), "thickness": 0.0015, "face": "bottom",
                                   "plane": 0.0, "sink": 0.0, "slot": "rubber", "name": "foot"})
    dv.m.roles["foot"] = ["case"]
    dv.lift = 0.0015
    dv.shell("case", W, T, D, min(T * 0.45, 0.005), 0.004, ops)
    dv.piece("keys", "key_grid", {"rows": rows, "origin": [tp._r(-kw / 2 + 0.0015), tp._r(ky1 - 0.0015)], "unit": tp._r(unit),
                                  "gap": 0.0035, "height": 0.0014, "face": "top", "plane": tp._r(T - 0.0012),
                                  "slot": "key"})
    dv.piece("keys", "plate", {"rect": _rect(0, py, pad_w - 0.0006, pad_h - 0.0006, 0.0037), "thickness": 0.0005,
                               "face": "top", "plane": tp._r(T), "sink": 0.0005, "slot": "pad", "name": "pad"})
    # the lid, hinged along the back edge and opened to the sheet's angle
    yh, zh = D / 2 - 0.004, T
    tilt = -(s["open_deg"] - 90.0)
    place = [{"move": [0.0, tp._r(yh + lid_t / 2), tp._r(zh)]},
             {"turn": tp._r(tilt), "axis": "x", "about": [0.0, tp._r(yh), tp._r(zh)]}]
    lid_ops = [{"op": "pocket", "rect": _rect(0, lid_h / 2, W - 0.002, lid_h - 0.002, cr - 0.001), "depth": 0.0006,
                "face": "front", "slot": "pocket"}]
    dv.shell("lid", W, lid_h, lid_t, cr, 0.0012, lid_ops, place=place, role=None)
    dv.piece("lid", "plate", {"rect": _rect(0, lid_h / 2, W - 0.0024, lid_h - 0.0024, cr - 0.0012), "thickness": 0.0006,
                              "face": "front", "shell_depth": tp._r(lid_t), "sink": 0.0006, "slot": "bezel",
                              "name": "glass"}, place=place)
    sw = W - 2 * border - 0.002
    sh = min(sw / 1.6, lid_h - 2 * border - 0.012)
    screen = _rect(0, lid_h / 2 + 0.004, sw, sh, 0.001)
    dv.piece("lid", "screen", {"rect": screen, "thickness": 0.00008, "face": "front", "plane": tp._r(-lid_t / 2),
                               "sink": 0.0, "slot": "screen"}, place=place)
    dv.piece("lid", "plate", {"rect": _rect(0, lid_h / 2 + 0.004 + sh / 2 + border / 2 + 0.0005, 0.0025, 0.0025, 0.00125),
                              "thickness": 0.00008, "face": "front", "plane": tp._r(-lid_t / 2), "sink": 0.0,
                              "slot": "lens", "name": "webcam"}, place=place)
    dv.piece("lid", "hinge", {"length": tp._r(W * 0.62), "radius": 0.0045, "center": [0.0, tp._r(yh), tp._r(zh)],
                              "axis": "x", "knuckles": 1, "slot": "hinge"})
    dv.facts["screens"].append({"bezel": _rect(0, lid_h / 2, W - 0.002, lid_h - 0.002, cr), "screen": screen})
    dv.facts.update({"case": [W, D, T]})
    dv.m.join("case", "keys")
    dv.m.join("case", "lid")


def _panel(dv, s, lift, back_box=True):
    """A TV or monitor panel standing on `lift`: the case with a thicker box on the back for the
    electronics, the black glass and the screen in it."""
    W, H, T, cr, border = s["width"], s["height"], s["depth"], s["corner"], s["border"]
    thin = min(T, 0.012)
    ops = [{"op": "pocket", "rect": _rect(0, H / 2, W - 0.003, H - 0.003, max(0.0005, cr - 0.0015)), "depth": 0.0012,
            "face": "front", "slot": "pocket"}]
    dv.shell("case", W, H, thin, cr, 0.0012, ops, move=(0, 0, lift), role=None)
    if back_box:
        bw, bh, bd = W * 0.62, H * 0.62, T - thin
        bops = []
        rear = thin / 2 + bd
        for i, kind in enumerate(("hdmi", "hdmi", "usb_a")):
            dv.port(bops, kind, (tp._r(bw * 0.2 + i * 0.022), tp._r(bh * 0.3)), "back", along="v")
        bops.append({"op": "slots", "center": [0.0, tp._r(bh * 0.65)], "count": 12, "slot_size": [0.004, tp._r(bw * 0.5)],
                     "pitch": 0.01, "angle_deg": 0.0, "depth": 0.002, "face": "back", "slot": "slot"})
        dv.shell("case", bw, bh, bd + 0.004, 0.01, 0.006, bops, move=(0, tp._r(thin / 2 + bd / 2 - 0.002), tp._r(lift + H * 0.12)),
                 role=None)
        _ = rear
    dv.piece("screen", "plate", {"rect": _rect(0, H / 2 + lift, W - 0.0034, H - 0.0034, max(0.0004, cr - 0.0017)),
                                 "thickness": 0.0012, "face": "front", "shell_depth": tp._r(thin), "sink": 0.0012,
                                 "slot": "bezel", "name": "glass"})
    screen = _rect(0, H / 2 + lift + border * 0.3, W - 2 * border, H - 2 * border - border * 0.6, 0.0005)
    dv.piece("screen", "screen", {"rect": screen, "thickness": 0.0001, "face": "front", "plane": tp._r(-thin / 2),
                                  "sink": 0.0, "slot": "screen"})
    dv.facts["screens"].append({"bezel": _rect(0, H / 2 + lift, W - 0.003, H - 0.003, cr), "screen": screen})
    dv.m.join("case", "screen")
    return thin


def _tv(dv, s):
    W, H, T = s["width"], s["height"], s["depth"]
    lift = 0.07 if s["stand"] == "feet" else 0.11
    thin = _panel(dv, s, lift)
    if s["stand"] == "feet":
        for sx in (-1, 1):
            x = sx * W * 0.38
            foot = [(-0.12, 0.0), (0.16, 0.0), (0.16, 0.012), (0.02, lift + 0.06), (-0.01, lift + 0.06), (-0.10, 0.012)]
            dv.m.add("stand", tp.prism("yz", foot, x - 0.012, x + 0.012, "stand", r=0.003), role="foot")
    else:
        dv.m.add("stand", tp.prism("xy", tp.rounded_rect(W * 0.32, 0.22, 0.03, c=(0, 0.03)), 0.0, 0.012, "stand", r=0.004),
                 tp.box((0.12, 0.05, lift + H * 0.2), (0, tp._r(thin / 2 + 0.022), (lift + H * 0.2) / 2), "stand", r=0.006),
                 role="foot")
    dv.facts.update({"case": [W, T, H]})
    dv.m.join("case", "stand")


def _monitor(dv, s):
    W, H, T = s["width"], s["height"], s["depth"]
    lift = 0.105
    thin = _panel(dv, s, lift)
    neck_y = thin / 2 + (T - thin) + 0.01
    dv.m.add("stand", tp.prism("xy", tp.rounded_rect(0.24, 0.2, 0.02, c=(0, tp._r(neck_y - 0.02))), 0.0, 0.014, "stand",
                               r=0.004), role="foot")
    dv.m.add("stand", tp.box((0.07, 0.025, lift + H * 0.55), (0, tp._r(neck_y), (lift + H * 0.55) / 2), "stand", r=0.005),
             tp.box((0.1, 0.03, 0.08), (0, tp._r(neck_y - 0.02), lift + H * 0.5), "stand", r=0.006))
    dv.facts.update({"case": [W, T, H]})
    dv.m.join("case", "stand")


def _feet(dv, part, W, D, inset=0.02, r=0.006, lift=0.002):
    """Four rubber feet under a case standing on z = 0; the model is raised onto them by `lift`."""
    dv.lift = lift
    for sx in (-1, 1):
        for sy in (-1, 1):
            dv.m.add(part, tp.cyl((sx * (W / 2 - inset), sy * (D / 2 - inset), -lift),
                                  (sx * (W / 2 - inset), sy * (D / 2 - inset), 0.0006), r, "rubber", seg=12),
                     role="foot")


def _console(dv, s):
    W, H, D, cr = s["width"], s["height"], s["depth"], s["corner"]
    ops = []
    if s["form"] == "flat":
        if s["disc"]:
            ops.append({"op": "slots", "center": [tp._r(-W * 0.12), tp._r(H * 0.55)], "count": 1,
                        "slot_size": [0.0022, 0.13], "pitch": 0.01, "angle_deg": 0.0, "depth": 0.01, "face": "front", "slot": "slot"})
        dv.port(ops, "usb_a", (tp._r(W * 0.3), tp._r(H * 0.4)), "front")
        dv.port(ops, "usb_c", (tp._r(W * 0.36), tp._r(H * 0.4)), "front")
        ops.append({"op": "slots", "center": [0.0, tp._r(D * 0.18)], "count": 14, "slot_size": [0.003, tp._r(W * 0.55)],
                    "pitch": 0.008, "angle_deg": 0.0, "depth": 0.002, "face": "top", "slot": "slot"})
        for i, kind in enumerate(("hdmi", "ethernet", "usb_a", "dc_barrel")):
            dv.port(ops, kind, (tp._r(-W * 0.3 + i * 0.04), tp._r(H * 0.45)), "back")
        dv.shell("case", W, H, D, min(cr, H * 0.4), 0.003, ops)
        dv.piece("keys", "round_button", {"radius": 0.0045, "height": 0.0012, "dome": 0.15, "face": "front", "slot": "button"},
                 move=[tp._r(W * 0.42), tp._r(-D / 2 + 0.0003), tp._r(H * 0.4)])
        _feet(dv, "case", W, D, 0.03, 0.008, 0.003)
    else:
        if s["disc"]:
            ops.append({"op": "slots", "center": [0.0, tp._r(H * 0.6)], "count": 1, "slot_size": [0.0022, 0.13],
                        "pitch": 0.01, "angle_deg": 90.0, "depth": 0.01, "face": "front", "slot": "slot"})
        dv.port(ops, "usb_a", (0.0, tp._r(H * 0.12)), "front")
        dv.port(ops, "usb_c", (0.0, tp._r(H * 0.17)), "front")
        ops.append({"op": "slots", "center": [0.0, 0.0], "count": 8, "slot_size": [0.004, tp._r(D * 0.7)],
                    "pitch": 0.009, "angle_deg": 90.0, "depth": 0.002, "face": "top", "slot": "slot"})
        for i, kind in enumerate(("hdmi", "ethernet", "usb_a", "dc_barrel")):
            dv.port(ops, kind, (0.0, tp._r(H * 0.3 + i * 0.035)), "back")
        dv.shell("case", W, H, D, min(cr, W * 0.2), 0.003, ops)
        dv.piece("keys", "round_button", {"radius": 0.0045, "height": 0.0012, "dome": 0.15, "face": "front", "slot": "button"},
                 move=[0.0, tp._r(-D / 2 + 0.0003), tp._r(H * 0.9)])
        dv.m.add("stand", tp.box((W + 0.03, D * 0.6, 0.0125), (0, 0, -0.00575), "stand", r=0.004), role="foot")
        dv.m.roles["foot"] = ["stand"]
        dv.lift = 0.012
    dv.facts.update({"case": [W, D, H]})
    dv.m.join("case", "keys")


def _camera(dv, s):
    W, H, T, cr = s["width"], s["height"], s["depth"], s["corner"]
    ops = [{"op": "pocket", "rect": _rect(-W * 0.12, H * 0.5, W * 0.52, H * 0.62, 0.002), "depth": 0.0008, "face": "back",
            "slot": "pocket"}]
    ops.append({"op": "pocket", "rect": _rect(0.0, H * 0.55, 0.018, 0.03, 0.002), "depth": 0.0005, "face": "left",
                "slot": "pocket"})
    dv.port(ops, "usb_c", (0.0, tp._r(H * 0.52)), "left", along="v")
    dv.port(ops, "mini_hdmi", (0.0, tp._r(H * 0.7)), "left", along="v")
    dv.shell("case", W, H, T, cr, 0.004, ops)
    # the grip on the front, at -x (the left as seen from the front)
    gw, gd, gh = W * 0.24, T * 0.55, H * 0.9
    dv.m.add("grip", tp.box((gw, gd + 0.01, gh), (-W / 2 + gw / 2 + 0.002, -T / 2 - gd / 2 + 0.005, gh / 2 + 0.001), "rubber",
                            r=0.012))
    # the lens on its mount, along -y
    lx, lz = W * 0.08, H * 0.46
    L = s["lens_length"]
    R = min(0.033, H * 0.43)
    prof = [(0.0, 0.0), (R * 0.95, 0.0), (R * 0.95, 0.006), (R * 0.9, 0.007), (R * 0.9, 0.012), (R, 0.013),
            (R, L - 0.004), (R * 0.97, L), (R * 0.82, L), (R * 0.8, L - 0.006), (0.0, L - 0.006)]
    dv.m.add("lens", tp.lathe(prof, "lens_body", base=(lx, -T / 2 + 0.001, lz), axis="-y", seg=36))
    ring0 = 0.013 + (L - 0.017) * 0.45
    dv.m.add("lens", tp.lathe([(0.0, ring0), (R + 0.0012, ring0 + 0.002), (R + 0.0012, ring0 + (L - 0.017) * 0.45),
                               (0.0, ring0 + (L - 0.017) * 0.45 + 0.002)], "rubber", base=(lx, -T / 2 + 0.001, lz),
                              axis="-y", seg=36))
    dv.m.add("lens", tp.cyl((lx, -T / 2 + 0.001 - (L - 0.0065), lz), (lx, -T / 2 + 0.001 - (L - 0.0045), lz), R * 0.78,
                            "lens", seg=32))
    dv.m.add("lens", tp.lathe([(0.0, 0.0), (R + 0.0015, 0.0), (R + 0.0015, 0.004), (0.0, 0.004)], "metal",
                              base=(lx, -T / 2 + 0.001, lz), axis="-y", seg=36))
    # the viewfinder hump over the lens's axis, a hot shoe, the dials and the shutter button
    hump_w, hump_d, hump_h = 0.05, T * 0.85, 0.02
    dv.m.add("top", tp.loft([[(lx - hump_w / 2, -hump_d / 2, H - 0.004), (lx + hump_w / 2, -hump_d / 2, H - 0.004),
                              (lx + hump_w / 2, hump_d / 2 + 0.008, H - 0.004), (lx - hump_w / 2, hump_d / 2 + 0.008, H - 0.004)],
                             [(lx - hump_w * 0.32, -hump_d * 0.3, H + hump_h), (lx + hump_w * 0.32, -hump_d * 0.3, H + hump_h),
                              (lx + hump_w * 0.32, hump_d / 2 + 0.008, H + hump_h),
                              (lx - hump_w * 0.32, hump_d / 2 + 0.008, H + hump_h)]], "case", r=0.003))
    dv.m.add("top", tp.box((0.02, 0.018, 0.0015), (lx, 0.001, H + hump_h + 0.0006), "metal"))
    dv.m.add("top", tp.box((0.026, 0.008, 0.018), (lx, hump_d / 2 + 0.008 + 0.003, H + 0.004), "rubber", r=0.003))
    dial_x = W / 2 - 0.016
    dv.m.add("top", tp.cyl((dial_x, 0.0, H - 0.001), (dial_x, 0.0, H + 0.008), 0.0125, "metal", seg=28, r_edge=0.001))
    gx = -W / 2 + gw / 2 + 0.002
    dv.m.add("top", tp.cyl((gx, -T / 2 - gd * 0.45, gh - 0.002), (gx, -T / 2 - gd * 0.45, gh + 0.004), 0.0062, "metal", seg=20),
             tp.cyl((gx, -T / 2 - gd * 0.45, gh + 0.003), (gx, -T / 2 - gd * 0.45, gh + 0.006), 0.0042, "button", seg=16))
    for sx in (-1, 1):
        dv.m.add("top", tp.box((0.004, 0.006, 0.012), (sx * (W / 2 + 0.0015), 0.0, H * 0.82), "metal", r=0.0015))
    dv.piece("screen", "screen", {"rect": _rect(-W * 0.12, H * 0.5, W * 0.52 - 0.0012, H * 0.62 - 0.0012, 0.0015),
                                  "thickness": 0.0008, "face": "back", "shell_depth": tp._r(T), "sink": 0.0008,
                                  "slot": "screen"})
    dv.facts["screens"].append({"bezel": _rect(-W * 0.12, H * 0.5, W * 0.52, H * 0.62, 0.002),
                                "screen": _rect(-W * 0.12, H * 0.5, W * 0.52 - 0.0012, H * 0.62 - 0.0012, 0.0015)})
    for p in ("grip", "lens", "top", "screen"):
        dv.m.join("case", p)
    dv.facts.update({"case": [W, T, H]})


def _speaker(dv, s):
    W, H, D, cr = s["width"], s["height"], s["depth"], s["corner"]
    if s["form"] == "smart":
        r = W / 2
        prof = [(0.0, 0.0), (r - 0.006, 0.0), (r, 0.006), (r, H - 0.012), (r - 0.004, H - 0.002), (r - 0.012, H),
                (0.0, H)]
        dv.m.add("case", tp.lathe(prof, "grille", seg=40), role="foot")
        dv.m.add("case", tp.lathe([(0.0, H - 0.003), (r - 0.008, H - 0.003), (r - 0.0095, H + 0.0012), (0.0, H + 0.0012)],
                                  "accent", seg=40))
        for i in range(4):
            a = math.pi / 4 + i * math.pi / 2
            dv.piece("keys", "round_button", {"radius": 0.0045, "height": 0.0009, "dome": 0.1, "face": "top", "slot": "button"},
                     move=[tp._r(r * 0.45 * math.cos(a)), tp._r(r * 0.45 * math.sin(a)), tp._r(H + 0.0008)])
        dv.m.join("case", "keys")
        dv.facts.update({"case": [W, D, H]})
        return
    ops = []
    wr = min(W * 0.4, 0.085)
    wz = H * 0.36
    tz = H * 0.78
    ops.append({"op": "pocket", "rect": _rect(0, wz, 2 * wr + 0.006, 2 * wr + 0.006, wr + 0.003), "depth": 0.004,
                "face": "front", "slot": "pocket"})
    ops.append({"op": "pocket", "rect": _rect(0, tz, 0.05, 0.05, 0.025), "depth": 0.002, "face": "front", "slot": "pocket"})
    ops.append({"op": "pocket", "rect": _rect(0, 0.035, 0.036, 0.036, 0.018), "depth": 0.06, "face": "front",
                "slot": "slot"})
    dv.shell("case", W, H, D, cr, 0.003, ops)
    y0 = -D / 2 + 0.004
    # the woofer: surround, cone and dust cap, turned about its axis toward -y
    cone = [(0.0, 0.0), (wr, 0.0), (wr, 0.003), (wr - 0.004, 0.0075), (wr - 0.011, 0.0045), (wr * 0.32, -0.004),
            (wr * 0.3, 0.0), (0.0, 0.006)]
    dv.m.add("drivers", tp.lathe([(0.0, 0.0), (wr + 0.002, 0.0), (wr + 0.002, 0.0015), (0.0, 0.0015)], "accent",
                                 base=(0, y0, wz), axis="-y", seg=40))
    dv.m.add("drivers", tp.lathe(cone, "cone", base=(0, y0 - 0.0014, wz), axis="-y", seg=40))
    dv.m.add("drivers", tp.lathe([(0.0, 0.0), (0.024, 0.0), (0.024, 0.002), (0.016, 0.003), (0.0, 0.003)], "accent",
                                 base=(0, -D / 2 + 0.0015, tz), axis="-y", seg=32))
    dome = [(0.013 * math.cos(a), 0.007 * math.sin(a)) for a in (0.0, 0.4, 0.8, 1.2, math.pi / 2)]
    dv.m.add("drivers", tp.lathe(dome, "cone", base=(0, -D / 2 - 0.0012, tz), axis="-y", seg=24))
    for sx in (-1, 1):
        dv.m.add("drivers", tp.cyl((sx * 0.015, D / 2 - 0.001, H * 0.2), (sx * 0.015, D / 2 + 0.014, H * 0.2),
                                   0.005, "metal", seg=12))
    _feet(dv, "case", W, D, 0.02, 0.008, 0.006)
    dv.m.join("case", "drivers")
    dv.facts.update({"case": [W, D, H]})


def _remote(dv, s):
    W, H, T, cr = s["width"], s["height"], s["depth"], s["corner"]
    ops = []
    pw = (0.0, H * 0.9)
    ops.append({"op": "pocket", "rect": _rect(pw[0], pw[1], 0.011, 0.011, 0.0055), "depth": 0.0006, "face": "front",
                "slot": "pocket"})
    ring_c = H * 0.68
    ops.append({"op": "pocket", "rect": _rect(0, ring_c, 0.034, 0.034, 0.017), "depth": 0.0008, "face": "front",
                "slot": "pocket"})
    unit = min(0.0115, (W - 0.008) / 3)
    kh = 4 * unit
    ops.append({"op": "pocket", "rect": _rect(0, H * 0.32, 3 * unit + 0.002, kh + 0.002, 0.002), "depth": 0.0008,
                "face": "front", "slot": "pocket"})
    for sx in (-1, 1):
        dv.button(ops, "keys", "front", -T / 2, (sx * W * 0.28, H * 0.52, 0.009, 0.022, 0.0045), proud=0.0012, sink=0.0006)
    dv.shell("case", W, H, T, cr, min(T * 0.35, 0.005), ops)
    dv.piece("keys", "round_button", {"radius": 0.0052, "height": 0.0016, "dome": 0.2, "face": "front", "slot": "power"},
             move=[pw[0], tp._r(-T / 2 + 0.0006), tp._r(pw[1])])
    dv.piece("keys", "round_button", {"radius": 0.0165, "height": 0.0018, "dome": 0.05, "face": "front", "slot": "button"},
             move=[0.0, tp._r(-T / 2 + 0.0008), tp._r(ring_c)])
    dv.piece("keys", "round_button", {"radius": 0.0075, "height": 0.0024, "dome": 0.15, "face": "front", "slot": "key"},
             move=[0.0, tp._r(-T / 2 + 0.0008), tp._r(ring_c)])
    dv.piece("keys", "key_grid", {"rows": [[1, 1, 1]] * 4, "origin": [tp._r(-1.5 * unit), tp._r(H * 0.32 + kh / 2)],
                                  "unit": tp._r(unit), "gap": 0.003, "height": 0.0018, "face": "front",
                                  "plane": tp._r(-T / 2 + 0.0008), "slot": "key", "dish": 0.4})
    dv.piece("case", "plate", {"rect": _rect(0, T * 0.0, 0.018, T * 0.5, 0.002), "thickness": 0.0006, "face": "top",
                               "plane": tp._r(H), "sink": 0.0003, "slot": "lens", "name": "ir"})
    dv.m.join("case", "keys")
    dv.facts.update({"case": [W, T, H]})


def _handheld(dv, s):
    """An upright handheld games console: the screen in its bezel above, a direction pad on the left,
    two round buttons on the right, two small keys between and below, speaker slots at the bottom."""
    W, H, T, cr = s["width"], s["height"], s["depth"], s["corner"]
    ops = []
    bez = _rect(0, H * 0.7, W * 0.84, H * 0.42, 0.004)
    ops.append({"op": "pocket", "rect": bez, "depth": 0.0012, "face": "front", "slot": "pocket"})
    dpad_c = (-W * 0.24, H * 0.32)
    ops.append({"op": "pocket", "rect": _rect(dpad_c[0], dpad_c[1], 0.03, 0.03, 0.015), "depth": 0.001, "face": "front",
                "slot": "pocket"})
    btn = [(W * 0.14, H * 0.32), (W * 0.32, H * 0.32)]
    for bx, bz in btn:
        ops.append({"op": "pocket", "rect": _rect(bx, bz, 0.0136, 0.0136, 0.0068), "depth": 0.001, "face": "front",
                    "slot": "pocket"})
    for i in (-1, 1):
        dv.button(ops, "keys", "front", -T / 2, (i * 0.011, H * 0.17, 0.014, 0.0046, 0.0023), proud=0.0008)
    ops.append({"op": "slots", "center": [tp._r(W * 0.26), tp._r(H * 0.09)], "count": 5, "slot_size": [0.0016, 0.016],
                "pitch": 0.0042, "angle_deg": 90.0, "depth": 0.0012, "face": "front", "slot": "slot"})
    dv.port(ops, "usb_c", (0.0, 0.0), "bottom")
    dv.port(ops, "jack", (tp._r(W * 0.3), 0.0), "bottom")
    ops.append({"op": "pocket", "rect": _rect(0, H * 0.3, W * 0.7, H * 0.4, 0.004), "depth": 0.0006, "face": "back",
                "slot": "pocket"})
    dv.shell("case", W, H, T, cr, 0.003, ops)
    dv.piece("screen", "plate", {"rect": _rect(0, H * 0.7, W * 0.84 - 0.0006, H * 0.42 - 0.0006, 0.0037), "thickness": 0.0012,
                                 "face": "front", "shell_depth": tp._r(T), "sink": 0.0012, "slot": "bezel", "name": "glass"})
    screen = _rect(0, H * 0.71, W * 0.66, H * 0.32, 0.001)
    dv.piece("screen", "screen", {"rect": screen, "thickness": 0.0001, "face": "front", "plane": tp._r(-T / 2), "sink": 0.0,
                                  "slot": "screen"})
    dv.facts["screens"].append({"bezel": bez, "screen": screen})
    dv.piece("keys", "dpad", {"size": 0.027, "arm": 0.009, "height": 0.0024, "face": "front", "slot": "key"},
             move=[tp._r(dpad_c[0]), tp._r(-T / 2 + 0.001), tp._r(dpad_c[1])])
    for bx, bz in btn:
        dv.piece("keys", "round_button", {"radius": 0.0065, "height": 0.0024, "dome": 0.25, "face": "front", "slot": "button"},
                 move=[tp._r(bx), tp._r(-T / 2 + 0.001), tp._r(bz)])
    for p in ("screen", "keys"):
        dv.m.join("case", p)
    dv.facts.update({"case": [W, T, H]})


def _box(dv, s):
    kind = s["kind"]
    W, H, D, cr = s["width"], s["height"], s["depth"], s["corner"]
    ops = []
    fy = -D / 2  # the front face
    up = lambda z: tp._r(z)  # noqa: E731
    if kind == "router":
        for i in range(5):
            dv.piece("keys", "plate", {"rect": _rect(-W * 0.3 + i * 0.022, H * 0.5, 0.004, 0.0025, 0.0012),
                                       "thickness": 0.0003, "face": "front", "shell_depth": tp._r(D), "sink": 0.0,
                                       "slot": "led", "name": "led"}, move=[0, 0, 0])
        for i in range(4):
            dv.port(ops, "ethernet", (tp._r(-W * 0.3 + i * 0.019), up(H * 0.5)), "back")
        dv.port(ops, "dc_barrel", (tp._r(W * 0.35), up(H * 0.5)), "back")
        ops.append({"op": "slots", "center": [0.0, 0.0], "count": 16, "slot_size": [0.003, tp._r(D * 0.5)], "pitch": 0.008,
                    "angle_deg": 90.0, "depth": 0.0015, "face": "top", "slot": "slot"})
        for sx in (-1, 1):
            x = sx * W * 0.4
            dv.m.add("keys", tp.cyl((x, D / 2 - 0.006, H - 0.004), (x, D / 2 - 0.006, H + 0.16), 0.0055,
                                    "case", seg=12, r1=0.0045))
    elif kind == "radio":
        gw = W * 0.55
        ops.append({"op": "pocket", "rect": _rect(-W / 2 + 0.012 + gw / 2, up(H * 0.47), gw, H * 0.7, 0.004),
                    "depth": 0.0012, "face": "front", "slot": "pocket"})
        dv.piece("keys", "plate", {"rect": _rect(-W / 2 + 0.012 + gw / 2, up(H * 0.47), gw - 0.0006, H * 0.7 - 0.0006, 0.0037),
                                   "thickness": 0.0012, "face": "front", "shell_depth": tp._r(D), "sink": 0.0012,
                                   "slot": "grille", "name": "grille"})
        rx = W / 2 - 0.012 - (W - gw - 0.036) / 2
        ops.append({"op": "pocket", "rect": _rect(rx, up(H * 0.68), W - gw - 0.04, H * 0.18, 0.003), "depth": 0.001,
                    "face": "front", "slot": "pocket"})
        dv.piece("keys", "plate", {"rect": _rect(rx, up(H * 0.68), W - gw - 0.0406, H * 0.18 - 0.0006, 0.0027),
                                   "thickness": 0.001, "face": "front", "shell_depth": tp._r(D), "sink": 0.001,
                                   "slot": "dial", "name": "dial"})
        for i, dx in enumerate((-0.022, 0.022)):
            dv.piece("keys", "round_button", {"radius": 0.013, "height": 0.014, "dome": 0.12, "face": "front",
                                              "slot": "button"}, move=[tp._r(rx + dx), tp._r(fy + 0.0003), up(H * 0.32)])
        dv.m.add("keys", tp.tube([(-W * 0.32, 0.0, H - 0.004), (-W * 0.3, 0.0, H + 0.05),
                                  (W * 0.3, 0.0, H + 0.05), (W * 0.32, 0.0, H - 0.004)], 0.007, "accent",
                                 sides=10))
        dv.port(ops, "jack", (tp._r(W * 0.3), up(H * 0.3)), "back")
    elif kind == "calculator":
        lcd = _rect(0, D * 0.3, W * 0.8, D * 0.18, 0.002)
        ops.append({"op": "pocket", "rect": [lcd[0], lcd[1], lcd[2] + 0.002, lcd[3] + 0.002, 0.003], "depth": 0.0008,
                    "face": "top", "slot": "pocket"})
        dv.piece("screen", "screen", {"rect": lcd, "thickness": 0.0008, "face": "top", "plane": up(H), "sink": 0.0008,
                                      "slot": "lcd"})
        dv.facts["screens"].append({"bezel": [lcd[0], lcd[1], lcd[2] + 0.002, lcd[3] + 0.002, 0.003], "screen": lcd})
        unit = min(0.016, (W - 0.012) / 5)
        dv.piece("keys", "key_grid", {"rows": [[1] * 5] * 5 + [[1, 1, 1, 2]], "origin": [tp._r(-2.5 * unit), tp._r(D * 0.16)],
                                      "unit": tp._r(unit), "gap": 0.004, "height": 0.0022, "face": "top", "plane": up(H - 0.0004),
                                      "slot": "key", "dish": 0.35})
        dv.piece("keys", "plate", {"rect": _rect(0, D * 0.43, W * 0.4, 0.008, 0.001), "thickness": 0.0004, "face": "top",
                                   "plane": up(H), "sink": 0.0002, "slot": "lcd", "name": "solar"})
    elif kind == "clock":
        scr = _rect(0, up(H * 0.5), W * 0.8, H * 0.55, 0.004)
        ops.append({"op": "pocket", "rect": [scr[0], scr[1], scr[2] + 0.004, scr[3] + 0.004, 0.006], "depth": 0.002,
                    "face": "front", "slot": "pocket"})
        dv.piece("screen", "screen", {"rect": scr, "thickness": 0.002, "face": "front", "shell_depth": tp._r(D), "sink": 0.0021,
                                      "slot": "screen"})
        dv.facts["screens"].append({"bezel": [scr[0], scr[1], scr[2] + 0.004, scr[3] + 0.004, 0.006], "screen": scr})
        dv.button(ops, "keys", "top", H, (0.0, -D * 0.05, W * 0.55, D * 0.3, 0.006), proud=0.003)
    elif kind == "keyboard":
        unit = min(0.019, (W - 0.03) / 22.5)
        full = W > 0.4
        main = [[1] + [-0.5] + [1] * 12 + [-0.5],
                [1] * 13 + [2], [1.5] + [1] * 12 + [1.5], [1.75] + [1] * 11 + [2.25], [2.25] + [1] * 10 + [2.75],
                [1.25, 1.25, 1.25, 6.25, 1.25, 1.25, 1.25, 1.25]]
        rows = []
        for i, r in enumerate(main):
            nav = [-0.5, 1, 1, 1] if i < 3 else ([-0.5, -1, 1, -1] if i == 4 else ([-0.5, 1, 1, 1] if i == 5 else [-0.5, -3]))
            pad = ([-0.5, 1, 1, 1, 1] if i else [-0.5, -4]) if full else []
            rows.append(r + nav + pad)
        width_units = sum(abs(v) for v in rows[1])
        kw = width_units * unit
        ops.append({"op": "pocket", "rect": _rect(0, -0.002, kw + 0.006, 6 * unit + 0.006, 0.003), "depth": 0.003,
                    "face": "top", "slot": "pocket"})
        dv.piece("keys", "key_grid", {"rows": rows, "origin": [tp._r(-kw / 2), tp._r(-0.002 + 3 * unit)], "unit": tp._r(unit),
                                      "gap": 0.0035, "height": 0.009, "face": "top", "plane": up(H - 0.003), "slot": "key",
                                      "dish": 0.2})
    elif kind == "microwave":
        dw = W * 0.72
        door = _rect(-W / 2 + dw / 2 + 0.006, up(H / 2), dw - 0.008, H - 0.016, 0.004)
        dv.piece("keys", "plate", {"rect": door, "thickness": 0.022, "face": "front", "shell_depth": tp._r(D), "sink": 0.0,
                                   "slot": "accent", "name": "door"})
        dv.piece("keys", "plate", {"rect": _rect(door[0] - 0.02, door[1], dw * 0.7, H * 0.6, 0.006), "thickness": 0.0008,
                                   "face": "front", "plane": tp._r(fy - 0.022), "sink": 0.0004, "slot": "window",
                                   "name": "window"})
        dv.m.add("keys", tp.box((0.022, 0.03, H * 0.7), (door[0] + door[2] / 2 - 0.02, fy - 0.022 - 0.012, H / 2),
                                "metal", r=0.006))
        px = W / 2 - (W - dw) / 2 + 0.002
        scr = _rect(px, up(H * 0.84), (W - dw) * 0.7, 0.022, 0.002)
        dv.piece("screen", "screen", {"rect": scr, "thickness": 0.0006, "face": "front", "shell_depth": tp._r(D), "sink": 0.0,
                                      "slot": "lcd"})
        unit = min(0.018, (W - dw) * 0.75 / 3)
        dv.piece("keys", "key_grid", {"rows": [[1, 1, 1]] * 4, "origin": [tp._r(px - 1.5 * unit), up(H * 0.76)],
                                      "unit": tp._r(unit), "gap": 0.004, "height": 0.0015, "face": "front",
                                      "plane": tp._r(fy), "slot": "key", "dish": 0.3})
        dv.piece("keys", "round_button", {"radius": 0.02, "height": 0.018, "dome": 0.1, "face": "front", "slot": "button"},
                 move=[tp._r(px), tp._r(fy + 0.0005), up(H * 0.2)])
        ops.append({"op": "slots", "center": [0.0, up(H * 0.7)], "count": 10, "slot_size": [0.004, 0.06], "pitch": 0.01,
                    "angle_deg": 90.0, "depth": 0.002, "face": "right", "slot": "slot"})
        dv.facts["screens"].append({"bezel": scr, "screen": scr})
    elif kind == "toaster":
        for sy in (-1, 1):
            ops.append({"op": "pocket", "rect": _rect(0, sy * D * 0.16, W * 0.5, 0.034, 0.008), "depth": tp._r(H * 0.6),
                        "face": "top", "slot": "slot"})
        ops.append({"op": "slots", "center": [tp._r(W * 0.36), up(H * 0.5)], "count": 1, "slot_size": [0.006, tp._r(H * 0.6)],
                    "pitch": 0.01, "angle_deg": 90.0, "depth": 0.01, "face": "front", "slot": "slot"})
        dv.m.add("keys", tp.box((0.04, 0.03, 0.014), (W * 0.36, fy - 0.012, H * 0.62), "accent", r=0.005))
        dv.piece("keys", "round_button", {"radius": 0.013, "height": 0.012, "dome": 0.15, "face": "front", "slot": "button"},
                 move=[tp._r(W * 0.36), tp._r(fy + 0.0005), up(H * 0.22)])
        dv.piece("case", "plate", {"rect": _rect(-W * 0.1, up(0.012), W * 0.5, 0.012, 0.002), "thickness": 0.002,
                                   "face": "front", "shell_depth": tp._r(D), "sink": 0.0, "slot": "accent", "name": "tray"})
    elif kind == "printer":
        ops.append({"op": "pocket", "rect": _rect(0, up(H * 0.55), W * 0.72, 0.012, 0.003), "depth": 0.08, "face": "front",
                    "slot": "slot"})
        dv.piece("keys", "plate", {"rect": _rect(0, up(H * 0.22), W * 0.78, H * 0.25, 0.004), "thickness": 0.004,
                                   "face": "front", "shell_depth": tp._r(D), "sink": 0.002, "slot": "accent", "name": "tray"})
        ops.append({"op": "slots", "center": [0.0, tp._r(-D * 0.1)], "count": 1, "slot_size": [0.0015, tp._r(W * 0.9)],
                    "pitch": 0.01, "angle_deg": 0.0, "depth": 0.003, "face": "top", "slot": "seam"})
        scr = _rect(W * 0.3, -D / 2 + 0.03, 0.06, 0.035, 0.003)
        ops.append({"op": "pocket", "rect": [scr[0], scr[1], scr[2] + 0.002, scr[3] + 0.002, 0.004], "depth": 0.001,
                    "face": "top", "slot": "pocket"})
        dv.piece("screen", "screen", {"rect": scr, "thickness": 0.001, "face": "top", "plane": up(H), "sink": 0.001,
                                      "slot": "screen"})
        dv.facts["screens"].append({"bezel": [scr[0], scr[1], scr[2] + 0.002, scr[3] + 0.002, 0.004], "screen": scr})
        for i in range(3):
            dv.button(ops, "keys", "top", H, (W * 0.17 - i * 0.02, -D / 2 + 0.03, 0.012, 0.012, 0.006))
    else:
        scr = _rect(0, up(H * 0.6), W * 0.5, H * 0.3, 0.003)
        dv.piece("screen", "screen", {"rect": scr, "thickness": 0.001, "face": "front", "shell_depth": tp._r(D),
                                      "sink": 0.001, "slot": "screen"})
        ops.append({"op": "pocket", "rect": [scr[0], scr[1], scr[2] + 0.002, scr[3] + 0.002, 0.004], "depth": 0.001,
                    "face": "front", "slot": "pocket"})
        dv.facts["screens"].append({"bezel": [scr[0], scr[1], scr[2] + 0.002, scr[3] + 0.002, 0.004], "screen": scr})
        for i in range(3):
            dv.button(ops, "keys", "front", fy, (-W * 0.15 + i * W * 0.15, H * 0.25, W * 0.1, H * 0.12, 0.003))
    dv.shell("case", W, H, D, min(cr, H * 0.45, W * 0.45), 0.003 if kind != "toaster" else 0.008, ops)
    _feet(dv, "case", W, D, min(0.02, W * 0.15), min(0.008, W * 0.06), 0.003)
    for p in ("keys", "screen"):
        if p in dv.m.parts:
            dv.m.join("case", p)
    dv.facts.update({"case": [W, D, H]})


PLANNERS = {"phone": _phone, "tablet": _phone, "laptop": _laptop, "tv": _tv, "monitor": _monitor, "console": _console,
            "camera": _camera, "handheld": _handheld, "speaker": _speaker, "remote": _remote, "box": _box}


def paint(sheet):
    c = {k: tp.rgb(v) for k, v in sheet["colours"].items()}
    metal_case = sheet["type"] in ("phone", "tablet", "laptop") and sheet["finish"] in ("silver", "graphite", "gold", "blue")
    case = {"kind": "metal", "color": c["case"], "roughness": 0.32} if metal_case else \
        {"kind": "plastic", "color": c["case"], "roughness": 0.45}
    if sheet["type"] == "speaker" and sheet.get("form") == "bookshelf":
        case = {"kind": "wood", "color": c["case"], "axis": "X", "grain_scale": 12.0}
    dark = [0.02, 0.02, 0.022]
    return {"shell": case, "case": case, "body": case,
            "seam": {"kind": "plastic", "color": [0.12, 0.12, 0.13], "roughness": 0.5},
            "pocket": {"kind": "plastic", "color": [v * 0.7 for v in c["case"]], "roughness": 0.5},
            "port": {"kind": "matte", "color": [0.01, 0.01, 0.012]}, "slot": {"kind": "matte", "color": [0.012, 0.012, 0.014]},
            "button": {**case, "color": c["accent"]} if case["kind"] != "wood" else {"kind": "metal", "color": [0.6, 0.6, 0.62]},
            "power": {"kind": "plastic", "color": [0.75, 0.1, 0.1], "roughness": 0.4},
            "accent": {"kind": "plastic", "color": c["accent"], "roughness": 0.4},
            "key": {"kind": "plastic", "color": [0.06, 0.06, 0.065] if sum(c["case"]) < 1.5 else [0.9, 0.9, 0.9],
                    "roughness": 0.55},
            "bezel": {"kind": "glass", "color": [0.012, 0.012, 0.014]},
            "screen": {"kind": "screen", "color": c["screen"], "glow": 0.9},
            "lcd": {"kind": "screen", "color": [0.56, 0.62, 0.30], "glow": 0.3},
            "lens": {"kind": "glass", "color": [0.01, 0.012, 0.02]},
            "lens_ring": {"kind": "metal", "color": [v * 0.8 for v in c["accent"]], "roughness": 0.25},
            "island": {"kind": "glass", "color": [v * 0.85 for v in c["case"]]},
            "back": {"kind": "glass", "color": c["case"]} if sheet["type"] in ("phone", "tablet") else case,
            "flash": {"kind": "lamp", "color": [0.95, 0.9, 0.75]}, "led": {"kind": "lamp", "color": [0.3, 0.95, 0.5], "glow": 2.0},
            "hinge": {"kind": "metal", "color": [0.2, 0.2, 0.22], "roughness": 0.4},
            "pad": {"kind": "glass", "color": [v * 0.9 for v in c["case"]]},
            "grille": {"kind": "holes", "base": {"kind": "fabric", "color": [v * 0.6 for v in c["case"]]} if sheet["type"] ==
                       "speaker" else {"kind": "metal", "color": [v * 0.85 for v in c["case"]], "roughness": 0.4},
                       "pitch": 0.0016 if sheet["type"] in ("laptop", "phone") else 0.004,
                       "hole": 0.0009 if sheet["type"] in ("laptop", "phone") else 0.0022,
                       "plane": "xy" if sheet["type"] == "laptop" else "xz"},
            "window": {"kind": "holes", "base": {"kind": "glass", "color": [0.03, 0.03, 0.035]}, "pitch": 0.003, "hole": 0.0018},
            "dial": {"kind": "lamp", "color": [0.85, 0.75, 0.5], "glow": 0.4},
            "rubber": {"kind": "rubber"}, "stand": {"kind": "metal", "color": [0.18, 0.18, 0.2], "roughness": 0.4},
            "metal": {"kind": "metal", "color": [0.55, 0.56, 0.58], "roughness": 0.3},
            "lens_body": {"kind": "plastic", "color": [0.05, 0.05, 0.055], "roughness": 0.5},
            "cone": {"kind": "matte", "color": [0.08, 0.08, 0.085], "roughness": 0.8}}


def layout(sheet, detail="full"):
    dv = Device(sheet)
    PLANNERS[sheet["type"]](dv, sheet)
    dv.finish()
    dv.facts["type"] = sheet["type"]
    return dv.m.layout(paint(sheet))


def describe(sheet):
    kind = sheet.get("kind") if sheet["type"] == "box" else sheet["type"]
    kind = {"tv": "TV", "console": f"{sheet.get('form', '')} games console".strip(),
            "handheld": "handheld games console", "generic": "cased device"}.get(kind, kind)
    finish = tp.colour_name(sheet["colours"]["case"])
    if sheet["type"] in ("phone", "tablet"):
        return (f"a{'n' if finish[0] in 'aeiou' else ''} {finish} {kind}, {sheet['height'] * 1000:.0f} x {sheet['width'] * 1000:.0f} x "
                f"{sheet['depth'] * 1000:.1f} mm, {sheet['lenses']} rear camera{'s' if sheet['lenses'] > 1 else ''}")
    if sheet["type"] in ("tv", "monitor"):
        diag = math.hypot(sheet["width"], sheet["height"]) / 0.0254
        return f"a {diag:.0f}-inch {finish} {kind} on {'its feet' if sheet['stand'] == 'feet' else 'a pedestal stand'}"
    if sheet["type"] == "laptop":
        return f"a {finish} laptop, {sheet['width'] * 1000:.0f} mm wide, open at {sheet['open_deg']:.0f}°"
    return f"a{'n' if finish[0] in 'aeiou' else ''} {finish} {kind}"


def schema():
    return {"type": "one of: " + ", ".join(TYPES),
            "kind": "box devices only: " + ", ".join(BOXES),
            "width, height, depth": "metres, the case's size: width across the front, height, depth front to back "
                                    "(a phone's depth is its thickness)",
            "corner": "metres, the corner radius seen from the front", "border": "metres, the black border round a screen",
            "finish": "one of: " + ", ".join(FINISHES),
            "colours": "{case, accent, screen}: #rrggbb (screen is the lit picture's colour)",
            "camera_layout": "phone or tablet: " + ", ".join(CAMERA_LAYOUTS) + " (never a maker's signature layout)",
            "lenses": "phone: 1 to 3 rear lenses", "screen_shape": "phone: rounded or punch_hole",
            "flat_sides": "phone: true (flat frame) or false (rounded sides)",
            "open_deg": "laptop: how far the lid is open, 95 to 135°", "stand": "tv or monitor: feet or pedestal",
            "form": "console: flat or tower; speaker: bookshelf or smart", "disc": "console: true or false (a disc slot)",
            "lens_length": "camera: metres, 0.025 (a pancake) to 0.11",
            "seed": "a whole number: another device of the same type",
            "sizes": {t: {k: list(v) for k, v in p.items()} for t, p in PRESETS.items() if t != "box"},
            "box_sizes": {k: {n: list(v) for n, v in p.items()} for k, p in BOXES.items()}}


def kinds():
    return {"types": TYPES, "box": list(BOXES), "camera_layouts": list(CAMERA_LAYOUTS), "finishes": list(FINISHES)}


def scripts(sheet, detail="full"):
    return tp.write_scripts(layout(sheet, detail), describe(sheet), "device", "prop")


def plan_entries(sheet):
    return tp.entries(layout(sheet), "device")


def _inside(inner, outer, margin=0.0):
    cu, cv, w, h = inner[:4]
    ou, ov, ow, oh = outer[:4]
    return (abs(cu - ou) + w / 2 <= ow / 2 - margin + 1e-6) and (abs(cv - ov) + h / 2 <= oh / 2 - margin + 1e-6)


def checks(sheet, measure, report):
    """The device judged: the case at its sheet size and inside the type's real range, every port at its
    real size and fitting its face, each screen inside its bezel, each key in its well with a 0.2 to
    0.4 mm gap, feet on the floor, an original camera layout, and the triangle limit."""
    lay = layout(sheet)
    facts = lay["facts"]
    parts, missing = tp.built_parts(lay, report)
    gates = {}
    if missing:
        gates["parts_built"] = tp.gate(False, "not built: " + ", ".join(missing))
    case = parts.get("case")
    preset = BOXES[sheet["kind"]] if sheet["type"] == "box" else PRESETS[sheet["type"]]
    if case:
        got = [case["hi"][i] - case["lo"][i] for i in range(3)]
        want = facts["case"]
        bad = [f"{a} {g * 1000:.1f} mm (sheet {w * 1000:.1f} mm)" for a, g, w in zip(("width", "depth", "height"), got, want)
               if abs(g - w) > max(0.0015, 0.04 * w) and not (sheet["type"] in ("tv", "monitor", "console", "speaker",
                                                                                 "box", "laptop", "camera") and a != "width")]
        gates["case_size"] = tp.gate(not bad, "the case is the sheet's size" if not bad else "; ".join(bad))
    if sheet.get("form") not in ("tower", "smart"):  # those two stand on end: their width is not the preset's
        lo_w, _, hi_w = preset["width"]
        gates["real_size"] = tp.range_gate("width", sheet["width"], lo_w, hi_w, "mm", 1000.0)
    thin = min(sheet["depth"], sheet["height"]) if sheet["type"] in ("laptop", "console", "box") else sheet["depth"]
    port_bad = [p["kind"] for p in facts["ports"] if p["kind"] not in PORTS or min(PORTS[p["kind"]]) > thin - 0.001]
    gates["ports"] = tp.gate(not port_bad, ("ports at their real size: " + ", ".join(
        f"{p['kind'].replace('_', '-')} {PORTS[p['kind']][0] * 1000:.2f} x {PORTS[p['kind']][1] * 1000:.2f} mm"
        for p in facts["ports"])) if facts["ports"] and not port_bad else
        ("no ports" if not port_bad else "a port does not fit its face: " + ", ".join(port_bad)))
    scr_bad = [i for i, sc in enumerate(facts["screens"]) if not _inside(sc["screen"], sc["bezel"])]
    if facts["screens"]:
        gates["screen_in_bezel"] = tp.gate(not scr_bad, "every screen lies inside its bezel" if not scr_bad else
                                           f"screen {scr_bad} runs past its bezel")
    key_bad = [b for b in facts["buttons"] if not (0.0002 <= b["gap"] <= 0.0004 and _inside(b["key"], b["well"], 0.00019))]
    if facts["buttons"]:
        gates["keys_in_wells"] = tp.gate(not key_bad, f"{len(facts['buttons'])} keys each in a well, 0.3 mm gap all round"
                                         if not key_bad else f"{len(key_bad)} keys do not sit in their wells")
    gates["on_floor"] = tp.on_floor_gate(lay, report)
    if sheet["type"] in ("phone", "tablet"):
        gates["original_layout"] = tp.gate(sheet["camera_layout"] in CAMERA_LAYOUTS,
                                           f"camera layout {sheet['camera_layout'].replace('_', ' ')} (no maker's signature)")
    gates["triangles"] = tp.triangles_gate(report, TRIANGLES)
    return {**gates, "warnings": []}


GUIDE = """\
- Pick `type` (a box device names its `kind`: router, radio, calculator, clock, keyboard, microwave,
  toaster, printer). Give only the sizes the request or the research gives; the rest comes from the
  type's real products, and a size outside the real range is brought back inside it.
- Phones and tablets: `camera_layout` is corner_pill, twin_stack or offset_block, with 1 to 3
  `lenses`. Never copy a maker's look: no three-lens square corner island, no camera bar across the
  back, no big round island in the middle, no notch, no logo or lettering anywhere.
- `finish` sets the case colour; `colours.screen` the lit picture.
- A piece the sheet cannot make (a strap, a case cover, a stylus) is a custom part.
"""


PATH = SheetPath(
    name="device",
    family="device",
    clean=clean,
    scripts=scripts,
    describe=describe,
    schema=schema,
    guide=GUIDE,
    plan_entries=plan_entries,
    checks=checks,
    kinds=kinds,
    inventory=lambda sheet: inventory.of_layout(layout(sheet)),
    can_make=lambda: inventory.vocabulary("device", [{"type": t} for t in kinds()["types"]]),
    family_entry={"words": r"mobile phones?|cell ?phones?|notebook computers?|loudspeakers?|smart speakers?|"
                           r"remote controls?|games? consoles?"},
)
