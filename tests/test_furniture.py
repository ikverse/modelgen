"""The furniture path (OBJECTS_PLAN.md, Stage 5): real sizes kept by the cleaner, the six styles, the
words that route a request here (after the ready-made catalogue), the scripts it writes, its checks,
and (with Blender) the buttoned Victorian sofa built for real."""

import json
from pathlib import Path

import pytest

from modelgen import families
from modelgen import paths as path_registry
from modelgen.paths import SheetError
from modelgen.tools import furniture as tf
from modelgen.tools import kit_samples
from modelgen.tools import prop as tp

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "sheets"


def path():
    found = path_registry.get("furniture")
    assert found is not None
    return found


def test_the_path_joins_the_furniture_family_and_comes_after_the_catalogue():
    p = path()
    assert p.family == "furniture" and p.sheet_key == "furniture" and not p.before_library
    assert families.budget("furniture") == tf.TRIANGLES == 12000
    for text in ("a wooden chair", "a buttoned Victorian sofa", "a garden chair", "an oak dining table", "a wardrobe",
                 "a chest of drawers", "a kitchen cabinet", "a bookcase", "a king bed"):
        assert path_registry.for_text(text, early=False) is p, text
        assert path_registry.for_text(text, early=True) is None, text  # the ready-made catalogue is tried first
    assert families.guess("a park bench") == "general" and families.guess("a street lamp") == "general"
    # a lamp is not a table: the path hands it on (the pipeline then gives it to the forms path); a desk
    # with a lamp on it is still a desk
    for text in ("a table lamp", "a desk lamp", "a bedside lamp"):
        got = path_registry.for_text(text, early=False)
        assert got is None or got.name == "forms", text
    assert path_registry.for_text("a desk with a lamp on it", early=False) is p


def test_words_name_the_type_and_its_kind():
    assert tf.type_of("a buttoned Victorian sofa") == ("sofa", None)
    assert tf.type_of("a couch") == ("sofa", None)
    assert tf.type_of("an oak coffee table") == ("table", "coffee")
    assert tf.type_of("a chest of drawers") == ("cabinet", "dresser")
    assert tf.type_of("a bookcase") == ("shelf", None)
    assert tf.type_of("a throne") == ("armchair", None)
    assert tf.type_of("a teapot") == (None, None)


def test_real_sizes_are_the_ranges():
    assert tf.TYPES["chair"]["seat"][0] == 0.43 and tf.TYPES["chair"]["seat"][2] == 0.48
    dining = tf.TYPES["table"]["kinds"]["dining"]["height"]
    assert dining[0] == 0.72 and dining[2] == 0.78
    for typ, row in tf.TYPES.items():
        rows = list(row["kinds"].values()) + [{k: v for k, v in row.items() if k != "kinds"}] if "kinds" in row else [row]
        for nums in rows:
            for key, (lo, mid, hi) in nums.items():
                assert lo <= mid <= hi, (typ, key)


def test_a_seat_or_a_table_outside_the_real_range_is_kept_to_it_and_said():
    sheet, assumed = tf.clean({"type": "chair", "seat": 0.7})
    assert sheet["seat"] == 0.48 and any("seat 0.7 m is outside the real range" in a for a in assumed)
    sheet, _ = tf.clean({"type": "table", "kind": "dining", "height": 1.0})
    assert sheet["height"] == 0.78
    sheet, _ = tf.clean({"type": "desk", "board": 0.1})
    assert sheet["board"] == 0.028


def test_kitchen_units_come_in_whole_modules():
    sheet, assumed = tf.clean({"type": "kitchen_unit", "width": 1.7})
    assert sheet["width"] == 1.8 and sheet["modules"] == 3
    assert any("0.6 m steps" in a for a in assumed)
    lay = tf.layout(sheet)
    assert lay["facts"]["top_z"] == sheet["height"] and 0.88 <= sheet["height"] <= 0.92


def test_the_style_sets_legs_upholstery_and_colours_and_the_seed_varies_the_piece():
    vic, _ = tf.clean({"type": "sofa", "style": "victorian"})
    assert vic["legs"] == "turned" and vic["upholstery"] == "buttoned" and vic["castors"]
    mod, _ = tf.clean({"type": "sofa", "style": "modern"})
    assert mod["upholstery"] == "cushions" and not mod["castors"] and mod["colours"] != vic["colours"]
    a, _ = tf.clean({"type": "chair", "style": "rustic", "seed": 1})
    b, _ = tf.clean({"type": "chair", "style": "rustic", "seed": 2})
    assert a != b and a == tf.clean({"type": "chair", "style": "rustic", "seed": 1})[0]


def test_a_bad_sheet_names_its_field():
    with pytest.raises(SheetError, match="type"):
        tf.clean({"type": "hammock"})
    with pytest.raises(SheetError, match="style"):
        tf.clean({"type": "chair", "style": "gothic"})
    with pytest.raises(SheetError, match="legs"):
        tf.clean({"type": "chair", "legs": "wheels"})
    with pytest.raises(SheetError, match="colours.wood"):
        tf.clean({"type": "chair", "colours": {"wood": "oak"}})
    with pytest.raises(SheetError, match="seat"):
        tf.clean({"type": "chair", "seat": "low"})


def _all_sheets():
    for typ in tf.TYPES:
        for kind in tf.KINDS.get(typ, [None]):
            for style in tf.STYLES:
                raw = {"type": typ, "style": style}
                if kind:
                    raw["kind"] = kind
                yield tf.clean(raw)[0]


def test_every_type_in_every_style_lays_out_and_writes_scripts_that_compile():
    count = 0
    for sheet in _all_sheets():
        lay = tf.layout(sheet)
        assert lay["roles"].get("foot"), sheet
        code = tf.scripts(sheet)
        for rel, text in code.items():
            compile(text, rel, "exec")
        assert all("from bpy_lib import furniture as kit" in t for r, t in code.items())
        used = {pc["slot"] for p in lay["parts"].values() for pc in p["pieces"] if pc.get("slot")}
        assert used <= set(lay["paint"]), (sheet["type"], sheet["style"], used - set(lay["paint"]))
        lo, hi = tp.extent(lay)
        assert lo[2] > -0.003, (sheet["type"], sheet["style"], lo)
        count += 1
    assert count == 114


def test_every_board_edge_is_rounded_two_to_three_millimetres():
    for sheet in _all_sheets():
        for part in tf.layout(sheet)["parts"].values():
            for pc in part["pieces"]:
                if pc["kind"] == "box" and pc["slot"].startswith("wood") and min(pc["size"]) >= 0.012:
                    assert 0.001 <= pc["r"] <= 0.008, (sheet["type"], sheet["style"], pc)


def test_a_table_has_a_top_four_legs_and_aprons_set_in_from_the_legs():
    sheet, _ = tf.clean({"type": "table", "kind": "dining", "style": "scandinavian", "width": 1.6, "depth": 0.9})
    lay = tf.layout(sheet)
    assert {"top", "legs", "frame"} <= set(lay["parts"])
    assert len(lay["parts"]["legs"]["pieces"]) == 4
    aprons = [p for p in lay["parts"]["frame"]["pieces"] if p["kind"] == "box"]
    front = min(aprons, key=lambda p: p["centre"][1])
    leg_face = -0.9 / 2 + 0.03  # the legs' outer faces
    set_in = (front["centre"][1] - front["size"][1] / 2) - leg_face
    assert 0.010 <= set_in <= 0.020


def test_a_victorian_sofa_is_buttoned_piped_and_on_castors():
    raw = json.loads((FIXTURES / "furniture_victorian_sofa.json").read_text())
    sheet, _ = tf.clean(raw)
    lay = tf.layout(sheet)
    back = lay["parts"]["back"]["pieces"][0]
    assert back["kind"] == "soft" and len(back["tufts"]["points"]) >= 20 and back["tufts"]["button"]
    assert back["top"]["rise"] > 0.05 and back["ridge"]["slot"] == "wood_x"  # a camel back under a show-wood rail
    assert lay["parts"]["seat"]["pieces"][0]["piping"]
    arms = [a for a in lay["parts"]["arms"]["pieces"] if a["kind"] == "soft"]
    assert len(arms) == 2 and all(a["roll"]["radius"] == tf.SCROLL for a in arms)
    # a scroll arm: the roll stands out from the arm's side by its radius, to exactly the sheet's width,
    # with grid lines close together round it and a wooden boss in its eye, front and back
    for a in arms:
        assert abs(a["centre"][0]) + a["size"][0] / 2 + tf.SCROLL == pytest.approx(sheet["width"] / 2, abs=1e-4)
        assert len(a["lines"]["z"]) >= 5 and a["face_rail"]["side_count"] >= 10
    assert len(lay["parts"]["arms"]["pieces"]) == 6
    # each button in its own dimple (the folds run half as deep), and the back's rear an even grid
    assert back["tufts"]["fold"] == 0.5 and back["tufts"]["rear"] == "grid" and back["tufts"]["button"] >= 0.012
    assert sum(1 for p in lay["parts"]["legs"]["pieces"] if p["slot"] == "brass") == 8  # four castors, cup and wheel
    assert tf.describe(sheet) == "a Victorian sofa, buttoned, 2 m wide"


def test_buttons_sit_on_a_true_diamond_grid():
    du, dz = 0.16, 0.1
    pts = tf._diamond(-0.75, 0.75, 0.0, 0.4, du, dz)
    rows = sorted({round(z, 4) for _, z in pts})
    assert len(rows) == 5
    for r, z in enumerate(rows):  # every other row is shifted by exactly half a button
        xs = sorted(x for x, zz in pts if abs(zz - z) < 1e-6)
        assert all(abs((b - a) - du) < 1e-9 for a, b in zip(xs, xs[1:]))
        assert abs((xs[0] / (du / 2)) % 2 - (r % 2)) < 1e-6
    # an inner button's four neighbours lie on its diagonals: the folds make diamonds, not zigzags
    inner = next(p for p in pts if abs(p[0]) < 1e-9 and abs(p[1] - 0.2) < 1e-9)
    near = [q for q in pts if q != inner and abs(q[0] - inner[0]) <= du / 2 + 1e-9 and abs(q[1] - inner[1]) <= dz + 1e-9]
    assert sorted((round(q[0] - inner[0], 3), round(q[1] - inner[1], 3)) for q in near) ==         [(-0.08, -0.1), (-0.08, 0.1), (0.08, -0.1), (0.08, 0.1)]


def test_a_buttoned_back_has_folds_pillows_and_a_crease_angle():
    sheet, _ = tf.clean(json.loads((FIXTURES / "furniture_victorian_sofa.json").read_text()))
    lay = tf.layout(sheet)
    tufts = lay["parts"]["back"]["pieces"][0]["tufts"]
    assert tufts["depth"] >= 0.03 and tufts["puff"] >= 0.015 and tufts["pitch"] == [0.16, 0.1]
    assert lay["smooth"] == {"back": 75.0}  # pillows shade smooth; the folds are marked sharp on the mesh
    assert '"smooth":{"back":75.0}' in tf.scripts(sheet)["assembly.py"]


def test_a_buttoned_headboard_is_buttoned_to_the_top_and_the_bed_is_made():
    small, _ = tf.clean({"type": "bed", "kind": "single", "style": "victorian", "height": 1.0})
    big, _ = tf.clean({"type": "bed", "kind": "king", "style": "victorian", "height": 1.35})
    pitches = []
    for sheet in (small, big):
        lay = tf.layout(sheet)
        head = lay["parts"]["head"]["pieces"][0]
        rows = sorted({v for _, v in head["tufts"]["points"]})
        assert head["size"][2] / 2 - rows[-1] <= 0.09  # the top row is within 9 cm of the top edge
        pitches.append(head["tufts"]["pitch"][0])
        soft = [pc for pc in lay["parts"]["bedding"]["pieces"] if pc["kind"] == "soft"]
        duvet = next(pc for pc in soft if pc.get("drape"))
        assert duvet["wrinkle"]["height"] > 0 and duvet["size"][0] > sheet["width"] + 0.3  # it hangs over both sides
        pillows = [pc for pc in soft if pc.get("pillow")]
        assert all(pc["pillow"]["seam"] < 0.01 and pc["pillow"]["pinch"] > 0.02 for pc in pillows)
        assert len(pillows) == (4 if sheet["width"] >= 1.35 else 1)
        assert abs(sum(pc["centre"][0] for pc in pillows)) < 0.05  # set about the middle, none quite alike
    assert 0.22 <= pitches[0] < pitches[1] <= 0.34  # bigger diamonds on the bigger headboard


def test_each_style_has_its_own_wood_and_cloth():
    kinds = {}
    for style in tf.STYLES:
        paint = tf.paint(tf.clean({"type": "sofa", "style": style})[0])
        assert paint["wood_x"]["kind"] == "board_wood" and paint["wood_x"]["axis"] == "X" and paint["wood_z"]["axis"] == "Z"
        kinds[style] = paint["fabric"].get("weave") or paint["fabric"]["kind"]
    assert kinds == {"scandinavian": "wool", "industrial": "aged_leather", "victorian": "velvet", "rustic": "linen",
                     "modern": "plain", "japanese": "linen"}
    assert tf.FINISH["rustic"]["pores"] > tf.FINISH["modern"]["pores"]


def _report(lay):
    parts = {}
    for name in lay["parts"]:
        lo, hi = tp.extent({"parts": {name: lay["parts"][name]}})
        parts[name] = {"lo": lo, "hi": hi, "slots": [], "volume": 1e-3, "triangles": 200,
                       "centroid": [(a + b) / 2 for a, b in zip(lo, hi)]}
    lo, hi = tp.extent(lay)
    return {"parts": parts}, {"bbox": {"size": [h - l for l, h in zip(lo, hi)]}}


def test_the_checks_pass_a_true_table_and_name_a_wrong_height_and_a_short_leg():
    sheet, _ = tf.clean({"type": "table", "kind": "dining", "style": "modern"})
    lay = tf.layout(sheet)
    report, measure = _report(lay)
    found = tf.checks(sheet, measure, report)
    assert all(g["pass"] for k, g in found.items() if k != "warnings"), found
    assert "top height" in found["top_height"]["detail"]
    report["parts"]["top"]["hi"][2] = 0.95
    assert not tf.checks(sheet, measure, report)["top_height"]["pass"]
    report["parts"]["legs"]["lo"][2] = 0.03
    assert not tf.checks(sheet, measure, report)["on_floor"]["pass"]


def test_a_piece_whose_weight_hangs_past_its_feet_is_not_stable():
    sheet, _ = tf.clean({"type": "chair", "style": "rustic"})
    lay = tf.layout(sheet)
    report, measure = _report(lay)
    assert tf.checks(sheet, measure, report)["stable"]["pass"]
    for p in report["parts"].values():
        p["centroid"][1] = 2.0
    assert not tf.checks(sheet, measure, report)["stable"]["pass"]


@pytest.mark.blender
def test_the_buttoned_victorian_sofa_is_built_closed_and_within_its_limit(tmp_path):
    raw = json.loads((FIXTURES / "furniture_victorian_sofa.json").read_text())
    out = kit_samples.run_sheet(path(), raw, tmp_path / "sofa", "sofa")
    assert out["ok"], out.get("error") or {k: g["detail"] for k, g in out["checks"]["gates"].items() if not g["pass"]}


def test_a_victorian_sofa_has_a_cushion_to_each_seat():
    for n in (2, 3, 4):
        sheet, _ = tf.clean({"type": "sofa", "style": "victorian", "width": 2.2, "seats": n})
        seat = tf.layout(sheet)["parts"]["seat"]["pieces"]
        assert len(seat) == n and all(c["piping"] for c in seat)
        xs = sorted(c["centre"][0] for c in seat)
        assert xs[0] == pytest.approx(-xs[-1]) and all(c["size"][0] == seat[0]["size"][0] for c in seat)
    one, _ = tf.clean({"type": "armchair", "style": "victorian"})
    assert len(tf.layout(one)["parts"]["seat"]["pieces"]) == 1


def test_a_long_sofas_diamonds_widen_so_it_keeps_within_its_limit():
    def pitch(width):
        sheet, _ = tf.clean({"type": "sofa", "style": "victorian", "width": width})
        return tf.layout(sheet)["parts"]["back"]["pieces"][0]["tufts"]["pitch"][0]
    assert pitch(1.8) == pitch(2.0) == 0.16 and pitch(2.4) == pytest.approx(0.216)


@pytest.mark.blender
def test_the_largest_victorian_sofa_is_its_sheets_width_and_within_its_limit(tmp_path):
    """The hardest sofa: 2.4 m wide, the tallest back, four seats. Its scroll arms reach the sheet's
    width (they stopped 15 mm short each side) and it stays within the furniture limit."""
    raw = {"type": "sofa", "style": "victorian", "upholstery": "buttoned", "seed": 7, "width": 2.4, "depth": 0.9,
           "height": 1.0, "seat": 0.39, "arm": 0.66, "seats": 4, "castors": True}
    out = kit_samples.run_sheet(path(), raw, tmp_path / "sofa", "sofa")
    assert out["ok"], out.get("error") or {k: g["detail"] for k, g in out["checks"]["gates"].items() if not g["pass"]}
    built = out["checks"]["gates"]["correct_size"]["detail"]  # "model 2.399 x 0.901 x 0.998 m, spec ..."
    assert float(built.split()[1]) == pytest.approx(2.4, abs=0.004), built
