"""The vehicle path (OBJECTS_PLAN.md, Stage 3): the real-size table, the cleaner keeping numbers to it,
the wheel arrangement read into axles, pivots where parts turn, the words that route a request here,
the scripts it writes, its checks, and (with Blender) a bicycle built for real."""

import ast
import json
import math
from pathlib import Path

import pytest

from modelgen import families
from modelgen import paths as path_registry
from modelgen.paths import SheetError
from modelgen.tools import kit_samples
from modelgen.tools import vehicle as v

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "sheets"


def path():
    found = path_registry.get("vehicle")
    assert found is not None
    return found


def test_the_path_is_found_and_joins_the_vehicle_family():
    p = path()
    assert p.family == "vehicle" and p.sheet_key == "vehicle" and p.source == "vehicle"
    assert not families.studio("vehicle")  # the family keeps its own light
    for text in ("a 4-6-2 steam locomotive with tender", "a 20-tonne excavator", "a yellow school bus",
                 "a dump truck", "a mountain bike", "a motor boat", "a light aircraft"):
        assert path_registry.for_text(text, early=False) is p, text


def test_every_type_has_its_plan_and_usual_numbers_inside_their_ranges():
    assert set(v.PLANS) == {r["plan"] for r in v.types().values()}
    for kind in v.types():
        for key, (lo, mid, hi) in v.numbers(kind).items():
            assert lo <= mid <= hi, (kind, key)


def test_words_name_the_right_type():
    assert v.type_of("a yellow school bus") == "school_bus"
    assert v.type_of("fire truck") == "fire_engine"
    assert v.type_of("a dump truck") == "tipper"
    assert v.type_of("diesel locomotive") == "diesel_locomotive"
    assert v.type_of("mountain bike") == "mountain_bike"
    assert v.type_of("semi truck") == "tractor_unit"
    assert v.type_of("steam_locomotive") == "steam_locomotive"
    assert v.type_of("a teapot") is None


def test_a_number_outside_the_real_range_is_kept_to_it_and_said():
    sheet, assumed = v.clean({"type": "city_bus", "length": 30, "wheel": 0.2})
    assert sheet["length"] == 13.7 and sheet["wheel"] == 0.95
    assert any("length 30 m is outside the real range" in a for a in assumed)


def test_missing_numbers_are_filled_and_listed_and_the_seed_varies_them():
    a, assumed = v.clean({"type": "coach", "seed": 1})
    b, _ = v.clean({"type": "coach", "seed": 2})
    assert any(x.startswith("length") for x in assumed)
    assert a != b
    assert a == v.clean({"type": "coach", "seed": 1})[0]


def test_a_bad_sheet_names_its_field():
    with pytest.raises(SheetError, match="type"):
        v.clean({"type": "spaceship"})
    with pytest.raises(SheetError, match="arrangement"):
        v.clean({"type": "steam_locomotive", "arrangement": "9-9-9"})
    with pytest.raises(SheetError, match="colours.body"):
        v.clean({"type": "van", "colours": {"body": "red"}})
    with pytest.raises(SheetError, match="axles"):
        v.clean({"type": "city_bus", "axles": 5})
    with pytest.raises(SheetError, match="length"):
        v.clean({"type": "van", "length": "long"})


def test_the_rear_overhang_stays_real_and_a_hood_shorter_than_half_the_wheelbase():
    sheet, _ = v.clean({"type": "school_bus", "length": 12.4, "wheelbase": 5.3, "front_overhang": 1.0, "hood": 1.65})
    rear = sheet["length"] - v._box_axles(sheet)[-1]
    assert 0.08 * sheet["length"] - 1e-6 <= rear <= 0.4 * sheet["length"] + 1e-6
    assert sheet["hood"] <= 0.5 * sheet["wheelbase"]


def test_a_pacific_has_a_bogie_three_coupled_axles_a_trailing_axle_and_a_tender():
    sheet, _ = v.clean(json.loads((FIXTURES / "vehicle_steam_pacific.json").read_text()))
    lay = v.layout(sheet)
    names = set(lay["parts"])
    assert {"bogie", "trailing_truck", "tender", "boiler", "cab", "track"} <= names
    assert len([n for n in names if n.startswith("driving_wheelset_")]) == 3
    assert len([n for n in names if n.startswith("bogie_wheelset_")]) == 2
    assert len([n for n in names if n.startswith("trailing_truck_wheelset_")]) == 1
    # the coupled wheels are their real spacing apart and turn on their own axles
    drivers = sorted(lay["parts"][f"driving_wheelset_{k}"]["at"][1] for k in (1, 2, 3))
    assert drivers[1] - drivers[0] == pytest.approx(sheet["coupled_spacing"], abs=1e-3)
    assert lay["parts"]["driving_wheelset_1"]["at"][2] == pytest.approx(lay["facts"]["rail_top"] + sheet["driver"] / 2, abs=1e-3)
    # nose: the smokebox stands over the bogie, not ahead of the buffers
    assert 0.0 <= lay["facts"]["smokebox_ahead"] <= 1.0
    lo, hi = lay["facts"]["nose_range"]
    assert lo <= lay["facts"]["front_overhang"] <= hi
    # British loading gauge: no higher than 3.96 m above the rail
    assert lay["size"][2] - lay["facts"]["rail_top"] <= 3.97


def test_other_arrangements_give_their_axles():
    for arr, counts in (("0-6-0", (0, 3, 0)), ("2-8-0", (1, 4, 0)), ("4-8-4", (2, 4, 2))):
        sheet, _ = v.clean({"type": "steam_locomotive", "arrangement": arr})
        names = v.layout(sheet, "background")["parts"]
        lead = len([n for n in names if n.startswith(("bogie_wheelset", "pony_truck_wheelset"))])
        drv = len([n for n in names if n.startswith("driving_wheelset")])
        trail = len([n for n in names if n.startswith("trailing_truck_wheelset")])
        assert (lead, drv, trail) == counts, arr


def test_an_excavators_arm_hangs_from_pins_in_a_chain():
    sheet, _ = v.clean(json.loads((FIXTURES / "vehicle_excavator_20t.json").read_text()))
    lay = v.layout(sheet)
    parts = lay["parts"]
    assert parts["house"]["parent"] == "undercarriage"
    assert parts["boom"]["parent"] == "house" and parts["stick"]["parent"] == "boom" and parts["bucket"]["parent"] == "stick"
    # each pin is the next part's pivot, the boom and stick their real lengths apart
    boom, stick, bucket = (parts[n]["at"] for n in ("boom", "stick", "bucket"))
    assert math.dist(boom, stick) == pytest.approx(sheet["boom"], abs=0.01)
    assert math.dist(stick, bucket) == pytest.approx(sheet["stick"], abs=0.01)
    assert parts["house"]["at"][2] == pytest.approx(sheet["counterweight_clearance"])
    assert lay["lo"][2] >= -1e-6  # nothing below the ground


def test_an_excavators_boom_is_a_curve_deepest_at_its_bend_and_its_stick_tapers():
    sheet, _ = v.clean(json.loads((FIXTURES / "vehicle_excavator_20t.json").read_text()))
    sc = (sheet["operating_tonnes"] / 20.0) ** (1 / 3)
    pts = v._arm_points((0.0, 2.0), 20.0, -64.0, sheet["boom"], sheet["stick"], sc)
    path, depths = pts["boom_path"], pts["boom_depths"]
    assert len(path) == len(depths) == 13
    turns = []
    for a, b, c in zip(path, path[1:], path[2:]):
        turn = math.degrees(math.atan2(c[1] - b[1], c[0] - b[0]) - math.atan2(b[1] - a[1], b[0] - a[0]))
        turns.append((turn + 180) % 360 - 180)
    assert max(abs(t) for t in turns) < 12  # no hard bend: it was one of 48 degrees
    assert len({t > 0 for t in turns[2:] if abs(t) > 0.01}) == 1  # and past its foot it curves one way only
    assert depths.index(max(depths)) in (5, 6, 7) and max(depths) > 1.6 * depths[1] and depths[-2] < depths[1]
    assert v.STICK_DEPTHS[1] == max(v.STICK_DEPTHS) and v.STICK_DEPTHS[-1] == min(v.STICK_DEPTHS)
    # a point given as so far along the boom lies on that curve
    assert v._along((0.0, 2.0), pts, 0.5 * sheet["boom"], 0.0, 20.0) == pytest.approx(path[6])


def test_an_excavators_cylinders_stand_on_brackets_and_its_bucket_has_its_links():
    sheet, _ = v.clean(json.loads((FIXTURES / "vehicle_excavator_20t.json").read_text()))
    parts = v.layout(sheet)["parts"]
    assert parts["boom_cylinders"]["attach"] == ["house", "boom"]
    assert parts["stick_cylinder"]["attach"] == ["boom", "stick"]
    assert parts["bucket_cylinder"]["attach"] == ["stick", "bucket"]
    # no cross-bar through the boom: a cylinder part is cylinders, and the bucket's is cylinders and links
    assert {p["kind"] for p in parts["boom_cylinders"]["pieces"]} == {"cyl"}
    links = [p for p in parts["bucket_cylinder"]["pieces"] if p["kind"] != "cyl"]
    assert len(links) == 4  # two back to the stick, two on to the bucket
    for name, plates in (("boom", 2), ("stick", 4), ("bucket", 2)):  # the bracket plates each cylinder end stands on
        made = [p for p in parts[name]["pieces"] if p["kind"] == "prism" and p["plane"] == "yz" and
                abs(p["a1"] - p["a0"]) < 0.06 and len(p["outline"]) == 4]
        assert len(made) >= plates, name


def test_an_excavators_house_has_a_counterweight_doors_and_a_grille():
    sheet, _ = v.clean(json.loads((FIXTURES / "vehicle_excavator_20t.json").read_text()))
    house = v.layout(sheet)["parts"]["house"]["pieces"]
    tops = sorted({p["a1"] for p in house if p["kind"] == "prism" and p["plane"] == "xy" and p["slot"] == "body"})
    assert len(tops) >= 3  # the deck, the counterweight and the taller engine house
    assert any(p["kind"] == "prism" and p["slot"] == "trim" for p in house)  # the joint between them
    thin = [p for p in house if p["kind"] == "box" and p["size"][0] < 0.03]
    right = [p for p in thin if p["centre"][0] > 0]
    left = [p for p in thin if p["centre"][0] < 0]
    assert len([p for p in right if p["slot"] == "body"]) == 2 and len([p for p in right if p["slot"] == "metal"]) == 2
    assert len([p for p in left if p["slot"] == "trim"]) == 1 and len([p for p in left if p["slot"] == "body"]) == 5


def test_an_excavator_scales_with_its_weight():
    small, _ = v.clean({"type": "excavator", "operating_tonnes": 13, "seed": 3})
    big, _ = v.clean({"type": "excavator", "operating_tonnes": 36, "seed": 3})
    assert small["boom"] < big["boom"] and small["track_length"] < big["track_length"]


def test_wheels_steer_and_tip_about_their_own_pivots():
    sheet, _ = v.clean({"type": "tipper"})
    parts = v.layout(sheet)["parts"]
    assert parts["tipping_bed"]["parent"] == "chassis"
    hinge = parts["tipping_bed"]["at"]
    assert hinge[1] > 0 and hinge[2] == pytest.approx(sheet["floor"] + 0.1)  # at the back, on the frame
    front = parts["wheel_1_right"]
    assert front["at"][2] == pytest.approx(sheet["wheel"] / 2) and front["at"][0] > 0
    bike, _ = v.clean({"type": "bicycle"})
    bp = v.layout(bike)["parts"]
    assert bp["front_wheel"]["parent"] == "fork" and bp["fork"]["at"][2] > bike["wheel"] / 2


def test_every_type_lays_out_and_writes_scripts_that_compile():
    for kind in v.types():
        sheet, _ = v.clean({"type": kind})
        code = path().scripts(sheet, "full")
        assert "assembly.py" in code and "materials.py" in code
        assert any(k.startswith("parts/") for k in code)
        for rel, text in code.items():
            ast.parse(text, filename=rel)
        w, d, h = path().size(sheet)
        assert 0.3 < w < 12 and 1.5 < d < 30 and 0.9 < h < 6, kind
        assert path().describe(sheet)


def test_the_box_bodies_use_the_kits_body_hood_and_wheel():
    for kind, want in (("city_bus", {"body", "wheel"}), ("school_bus", {"body", "hood", "wheel"}),
                       ("rigid_truck", {"body", "wheel"})):
        sheet, _ = v.clean({"type": kind})
        found = {p["kind"] for part in v.layout(sheet)["parts"].values() for p in part["pieces"]}
        assert want <= found, kind


def _report(lay, shift=0.0):
    """A report as the assembly would write it, from the layout's own numbers."""
    parts = {}
    for axle in lay["axles"]:
        for name in axle["parts"]:
            x = lay["parts"][name]["at"][0]
            r = axle["radius"]
            parts[name] = {"lo": [x - 0.1, axle["y"] - r, axle["ground"] + shift], "hi": [x + 0.1, axle["y"] + r, axle["ground"] + 2 * r],
                           "slots": ["tyre"]}
    for name in lay["glass"]:
        parts.setdefault(name, {"lo": lay["lo"], "hi": lay["hi"]})["slots"] = ["body", "glass"]
    parts["body_front"] = {"lo": lay["lo"], "hi": lay["hi"], "slots": []}
    return {"parts": parts}


def test_the_checks_pass_a_true_build_and_name_a_floating_wheel():
    sheet, _ = v.clean({"type": "city_bus"})
    lay = v.layout(sheet, "background")
    measure = {"bbox": {"min": lay["lo"], "max": lay["hi"]}}
    good = v.checks(sheet, measure, _report(lay))
    assert all(g["pass"] for k, g in good.items() if k != "warnings"), good
    bad = v.checks(sheet, measure, _report(lay, shift=0.08))
    assert not bad["wheels_on_ground"]["pass"] and "lowest point" in bad["wheels_on_ground"]["detail"]


def test_a_long_nose_fails_the_nose_check():
    sheet, _ = v.clean({"type": "city_bus"})
    sheet["front_overhang"] = 3.6  # past the cleaner: a metre more in front of the first axle than a real bus
    lay = v.layout(sheet, "background")
    out = v.checks(sheet, {"bbox": {"min": lay["lo"], "max": lay["hi"]}}, _report(lay))
    assert not out["nose"]["pass"] and "3.6" in out["nose"]["detail"]


def test_the_fixture_sheets_clean():
    files = sorted(FIXTURES.glob("vehicle_*.json"))
    assert {f.stem for f in files} >= {"vehicle_steam_pacific", "vehicle_excavator_20t"}
    for f in files:
        v.clean(json.loads(f.read_text()))


@pytest.mark.blender
def test_a_bicycle_is_built_closed_grounded_and_checked(tmp_path):
    raw = json.loads((FIXTURES / "vehicle_bicycle.json").read_text())
    out = kit_samples.run_sheet(path(), raw, tmp_path / "bicycle", "bicycle")
    assert out["ok"], out.get("error") or {k: g["detail"] for k, g in out["checks"]["gates"].items() if not g["pass"]}
