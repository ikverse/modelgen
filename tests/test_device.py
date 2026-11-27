"""The device path (OBJECTS_PLAN.md, Stage 5): size presets from real products, ports at their real
size, no maker's signature layout, the words that route a request here, the scripts it writes from
the device kit, its checks, and (with Blender) a current phone built for real."""

import ast
import json
import re
from pathlib import Path

import pytest

from modelgen import config, families
from modelgen import paths as path_registry
from modelgen.paths import SheetError
from modelgen.paths import device as dv
from modelgen.tools import kit_samples

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "sheets"


def path():
    found = path_registry.get("device")
    assert found is not None
    return found


def test_the_path_joins_the_device_family_and_its_words_route_to_it():
    p = path()
    assert p.family == "device" and p.sheet_key == "device" and families.budget("device") == dv.TRIANGLES == 6000
    for text in ("a smartphone", "a laptop", "a 55 inch tv", "a games console", "a retro handheld console",
                 "a mirrorless camera", "a bookshelf speaker", "a tv remote", "a wifi router", "a toaster"):
        assert path_registry.for_text(text, early=False) is p, text


def test_things_that_are_not_slabs_go_to_the_forms_path():
    for text in ("wireless headphones", "earbuds", "a game controller", "a gamepad", "a wrist watch"):
        assert families.guess(text) == "general", text
        assert path_registry.for_text(text, early=False).name == "forms"


def test_the_port_table_is_the_kits_and_usb_c_is_its_real_size():
    assert dv.PORTS["usb_c"] == (0.00834, 0.00256)
    tree = ast.parse((config.BPY_LIB / "kits.py").read_text(encoding="utf-8"))
    kit_ports = next(ast.literal_eval(n.value) for n in tree.body if isinstance(n, ast.Assign)
                     and getattr(n.targets[0], "id", "") == "PORTS")
    assert {k: v[:2] for k, v in kit_ports.items()} == dv.PORTS


def test_the_family_names_only_kit_functions_that_exist_and_its_new_ones():
    kits = (config.BPY_LIB / "kits.py").read_text(encoding="utf-8")
    for fn in ("port", "screen", "camera_island", "key_grid", "hinge", "speaker_holes"):
        assert f"\ndef {fn}(" in kits and fn in families.kit("device")
    assert "k.port" in families.rules("device", "plan") and "notch" in families.rules("device", "plan")


def test_a_phone_is_a_current_phones_size():
    sheet, _ = dv.clean({"type": "phone"})
    assert 0.146 <= sheet["height"] <= 0.165 and 0.070 <= sheet["width"] <= 0.078 and 0.0074 <= sheet["depth"] <= 0.0092
    sheet, assumed = dv.clean({"type": "phone", "depth": 0.03})
    assert sheet["depth"] == 0.0092 and any("outside the real range" in a for a in assumed)


def test_a_makers_signature_layout_is_refused():
    for key, value in (("camera_layout", "square_corner_trio"), ("camera_layout", "full_width_bar"),
                       ("camera_layout", "round_centre"), ("screen_shape", "notch")):
        with pytest.raises(SheetError, match="signature"):
            dv.clean({"type": "phone", key: value})
    sheet, _ = dv.clean({"type": "phone", "camera_layout": "twin_stack", "lenses": 3})
    assert sheet["lenses"] == 2


def test_a_bad_sheet_names_its_field():
    with pytest.raises(SheetError, match="type"):
        dv.clean({"type": "hoverboard"})
    with pytest.raises(SheetError, match="kind"):
        dv.clean({"type": "box", "kind": "fridge"})
    with pytest.raises(SheetError, match="finish"):
        dv.clean({"type": "phone", "finish": "rainbow"})
    with pytest.raises(SheetError, match="colours.case"):
        dv.clean({"type": "laptop", "colours": {"case": "grey"}})
    with pytest.raises(SheetError, match="width"):
        dv.clean({"type": "tv", "width": "big"})


CASES = ([{"type": t} for t in dv.PRESETS if t != "box"] + [{"type": "box", "kind": k} for k in dv.BOXES]
         + [{"type": "console", "form": "tower"}, {"type": "console", "form": "flat", "disc": True},
            {"type": "speaker", "form": "smart"}, {"type": "tv", "stand": "pedestal"}]
         + [{"type": "phone", "camera_layout": c} for c in dv.CAMERA_LAYOUTS])


def test_every_type_lays_out_from_kit_functions_that_exist_and_writes_scripts_that_compile():
    kits = (config.BPY_LIB / "kits.py").read_text(encoding="utf-8")
    for raw in CASES:
        sheet, _ = dv.clean(raw)
        lay = dv.layout(sheet)
        assert "case" in lay["parts"] and lay["roles"].get("foot"), raw
        for part in lay["parts"].values():
            for pc in part["pieces"]:
                if pc["kind"] == "kit":
                    assert f"\ndef {pc['fn']}(" in kits, pc["fn"]
                    for op in pc["ops"]:
                        assert f"\ndef {op['op']}(" in kits, op["op"]
                        if op["op"] == "port":
                            assert op["kind"] in dv.PORTS
                else:
                    assert pc["slot"] in lay["paint"], (raw, pc["slot"])
        for rel, text in dv.scripts(sheet).items():
            compile(text, rel, "exec")
        assert re.match(r"^an? ", dv.describe(sheet))


def test_a_phone_has_its_glass_screen_keys_port_and_camera():
    raw = json.loads((FIXTURES / "device_phone.json").read_text())
    sheet, _ = dv.clean(raw)
    lay = dv.layout(sheet)
    assert {"case", "screen", "keys", "camera"} <= set(lay["parts"])
    shell = lay["parts"]["case"]["pieces"][0]
    assert shell["fn"] == "device_shell" and shell["args"]["depth"] == 0.0082
    ports = [op for op in shell["ops"] if op["op"] == "port"]
    assert {p["kind"] for p in ports} == {"usb_c", "sim_tray"}
    island = lay["parts"]["camera"]["pieces"][0]
    assert island["fn"] == "camera_island" and len(island["args"]["lenses"]) == 3
    screen = next(p for p in lay["parts"]["screen"]["pieces"] if p["fn"] == "screen")
    assert screen["args"]["hole"]  # a punch hole, never a notch
    assert len(lay["facts"]["buttons"]) == 2 and all(b["gap"] == 0.0003 for b in lay["facts"]["buttons"])


def test_a_laptop_opens_its_lid_about_its_hinge_and_has_a_keyboard():
    sheet, _ = dv.clean({"type": "laptop", "open_deg": 110})
    lay = dv.layout(sheet)
    lid = lay["parts"]["lid"]["pieces"][0]
    turn = next(st for st in lid["place"] if "turn" in st)
    assert turn["turn"] == -20.0 and turn["axis"] == "x"
    keys = next(p for p in lay["parts"]["keys"]["pieces"] if p["fn"] == "key_grid")
    assert len(keys["args"]["rows"]) == 6 and all(abs(sum(r) - 15) < 1e-9 for r in keys["args"]["rows"])
    assert any(p["fn"] == "hinge" for p in lay["parts"]["lid"]["pieces"])


def _report(lay, sheet):
    w, d, h = lay["facts"]["case"] if sheet["type"] not in ("phone", "tablet", "remote", "camera", "handheld") else \
        (lay["facts"]["case"][0], lay["facts"]["case"][1], lay["facts"]["case"][2])
    parts = {n: {"lo": [-w / 2, -d / 2, 0.0], "hi": [w / 2, d / 2, h], "slots": [], "volume": 1e-5, "triangles": 300,
                 "centroid": [0, 0, h / 2]} for n in lay["parts"]}
    return {"parts": parts}


def test_the_checks_pass_a_true_phone_and_name_a_thick_case_and_too_many_triangles():
    sheet, _ = dv.clean(json.loads((FIXTURES / "device_phone.json").read_text()))
    lay = dv.layout(sheet)
    report = _report(lay, sheet)
    found = dv.checks(sheet, {}, report)
    assert all(g["pass"] for k, g in found.items() if k != "warnings"), found
    assert "usb-c 8.34 x 2.56 mm" in found["ports"]["detail"]
    report["parts"]["case"]["hi"][1] = 0.02
    assert not dv.checks(sheet, {}, report)["case_size"]["pass"]
    report["parts"]["case"]["triangles"] = 7000
    assert not dv.checks(sheet, {}, report)["triangles"]["pass"]


@pytest.mark.blender
def test_a_phone_is_built_closed_with_its_ports_and_checked(tmp_path):
    raw = json.loads((FIXTURES / "device_phone.json").read_text())
    out = kit_samples.run_sheet(path(), raw, tmp_path / "phone", "phone")
    assert out["ok"], out.get("error") or {k: g["detail"] for k, g in out["checks"]["gates"].items() if not g["pass"]}
