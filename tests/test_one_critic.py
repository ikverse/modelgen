"""The one critic (OBJECTS_PLAN.md, "One critic"): what a build made by feature (tools/inventory.py),
the acceptance list fixed before the build (tools/acceptance.py), and the three reviews made one
(tools/review.py). No agent and no Blender runs here."""

import json
from pathlib import Path

import pytest

from modelgen import paths
from modelgen.tools import acceptance as acc
from modelgen.tools import agent_tools as at
from modelgen.tools import furniture as tf
from modelgen.tools import inventory as inv
from modelgen.tools import prop as tp
from modelgen.tools import review, sheet_paths
from modelgen.tools import vehicle as tv

SHEETS = Path(__file__).parent / "fixtures" / "sheets"


def _sheet(path_name, fixture):
    path = paths.get(path_name)
    return path, path.clean(json.loads((SHEETS / f"{fixture}.json").read_text(encoding="utf-8")))[0]


# --- what was built, by feature ------------------------------------------------------------------

def test_the_sofas_code_names_what_it_builds_with_sizes_and_colours():
    _, sheet = _sheet("furniture", "furniture_victorian_sofa")
    rows = {r["name"]: r for r in inv.merged(inv.of_layout(tf.layout(sheet)))}
    for name in ("castors", "turned legs", "buttoned back", "scroll arms", "seat cushions", "serpentine front rail (show wood)"):
        assert name in rows, name
    assert rows["castors"]["pieces"] == 8 and rows["castors"]["colours"] == ["#C7994C"]
    assert abs(rows["scroll arms"]["size"][0] - sheet["width"]) < 0.2  # the arms span the sofa's width


def test_the_excavators_linkage_eyes_and_rollers_are_in_its_inventory():
    _, sheet = _sheet("vehicle", "vehicle_excavator_20t")
    names = inv.names(inv.of_layout(tv.layout(sheet)))
    for name in ("bucket linkage (links and pins)", "counterweight lifting eyes", "carrier rollers", "bottom rollers",
                 "tracks (shoes with grousers)", "boom (gooseneck, deepest at its bend)", "boom taper", "pose"):
        assert name in names, name
    taper = next(r for r in inv.of_layout(tv.layout(sheet)) if r["name"] == "boom taper")["numbers"]
    assert taper["depth_at_bend"] > taper["depth_at_foot"] > 0 and taper["depth_at_bend"] > taper["depth_at_tip"]


def test_a_shallow_fuller_is_built_but_said_not_to_read():
    _, sheet = _sheet("prop", "prop_arming_sword")
    rows = {r["name"]: r for r in inv.of_layout(tp.layout(sheet))}
    assert rows["fuller"]["numbers"]["faces"] == 2 and rows["fuller"]["reads"] is False
    assert "deep" in rows["fuller"]["why"] and rows["wheel pommel"]["reads"]


def test_every_sheet_path_says_what_its_code_builds_and_can_make():
    for path in paths.all_paths():
        assert path.inventory is not None and path.can_make is not None, path.name
        assert len(path.can_make()) >= 5, path.name


def test_a_measured_box_wins_over_the_box_from_the_numbers():
    rows = [{"name": "keys", "part": "keys", "surface": "button", "pieces": 2, "named": True, "colour": "#333333"}]
    out = inv.with_measured(rows, [{"name": "keys", "part": "keys", "lo": [0, 0, 0], "hi": [0.002, 0.02, 0.003]}])
    assert out[0]["size"] == [0.002, 0.02, 0.003] and out[0]["measured"]


# --- the acceptance list -------------------------------------------------------------------------

def _list(n=8, **over):
    raw = {"object": "a sofa",
           "features": [{"name": f"feature {i}", "what": f"what feature {i} looks like"} for i in range(1, n + 1)],
           "sizes": [{"feature": "whole", "axis": "width", "min": 1.9, "max": 2.1, "source": "request"},
                     {"feature": 2, "axis": "height", "min": 0.1, "max": 0.2, "source": "typical"}],
           "colours": [{"feature": 1, "hex": "#1F4D33", "source": "request"}]}
    raw.update(over)
    return acc.clean(raw)


def test_an_acceptance_list_names_what_is_wrong():
    assert len(_list()["features"]) == 8
    with pytest.raises(acc.AcceptanceError, match="8 to 15"):
        _list(3)
    with pytest.raises(acc.AcceptanceError, match="source"):
        _list(sizes=[{"feature": "whole", "axis": "width", "min": 1, "max": 2, "source": "guess"}])
    with pytest.raises(acc.AcceptanceError, match="whole object"):
        _list(sizes=[{"feature": 1, "axis": "width", "min": 1, "max": 2, "source": "typical"}])
    with pytest.raises(acc.AcceptanceError, match="no feature 99"):
        _list(colours=[{"feature": 99, "hex": "#000000", "source": "x"}])


def test_only_the_persons_words_add_to_the_list():
    listing = _list()
    more = acc.add_items(listing, {"features": [{"name": "a crest rail", "what": "carved wood along the top"}]})
    assert len(more["features"]) == 9 and more["features"][-1]["added"] and len(listing["features"]) == 8


ROWS = [{"name": "arms", "part": "arms", "surface": "fabric", "pieces": 2, "named": True, "colour": "#1F4D33",
         "lo": [-1.0, -0.4, 0.3], "hi": [1.0, 0.4, 0.6]},
        {"name": "legs", "part": "legs", "surface": "wood", "pieces": 4, "named": True, "colour": "#4A2216",
         "lo": [-0.9, -0.3, 0.0], "hi": [0.9, 0.3, 0.15]}]


def _mapping(listing):
    return acc.clean_mapping([{"feature": 1, "how": "built", "makes": ["arms"]},
                              {"feature": 2, "how": "built", "makes": ["legs"]}]
                             + [{"feature": i, "how": "cannot", "note": "no field"} for i in range(3, 9)], listing, ROWS)


def test_a_mapping_must_name_rows_the_sheet_builds():
    listing = _list()
    with pytest.raises(acc.AcceptanceError, match="not built by this sheet"):
        acc.clean_mapping([{"feature": 1, "how": "built", "makes": ["a crest"]}], listing, ROWS)
    with pytest.raises(acc.AcceptanceError, match="answer every feature"):
        acc.clean_mapping([{"feature": 1, "how": "built", "makes": ["arms"]}], listing, ROWS)
    mapping = _mapping(listing)
    assert [g["feature"] for g in acc.gaps(listing, mapping)] == [3, 4, 5, 6, 7, 8]


def test_sizes_colours_and_presence_are_computed_from_what_was_built():
    listing = _list()
    tab = acc.table(listing, _mapping(listing), inv.finish([dict(r) for r in ROWS]), [2.0, 0.85, 0.95])
    whole, legs = tab["sizes"]
    assert whole["built"] == 2.0 and whole["credit"] == 1.0
    assert legs["built"] == 0.15 and legs["credit"] == 1.0
    assert tab["colours"][0]["credit"] == 1.0 and tab["colours"][0]["built"] == "#1F4D33"
    assert [p["built"] for p in tab["presence"]] == [True, True] + [False] * 6
    short = acc.table(listing, _mapping(listing), inv.finish([dict(r) for r in ROWS]), [1.6, 0.85, 0.95])
    assert 0 < short["sizes"][0]["credit"] < 1 and "short by" in short["sizes"][0]["off"]
    assert acc.measured_score(short) < acc.measured_score(tab)
    assert any(line.startswith("size 1: the whole model width is 1.600 m") for line in acc.off_list(short))


# --- the three reviews made one -------------------------------------------------------------------

def _presence(built=(1, 2)):
    return [{"feature": i, "name": f"feature {i}", "built": i in built, "reads": i in built, "rows": ["arms"] if i in built else []}
            for i in range(1, 9)]


def _raw(marks, silhouette=7.0, surface=6.0, changes=(), gaps=()):
    return {"scores": {"silhouette": silhouette, "surface": surface}, "summary": f"silhouette {silhouette}",
            "features": [{"feature": i, "mark": m, "seen": "turntable"} for i, m in marks.items()],
            "changes": list(changes), "kit_gaps": list(gaps)}


def test_a_review_that_calls_a_built_feature_missing_is_refused_then_corrected():
    listing, refused = _list(), set()
    marks = {i: "present" if i == 2 else "missing" for i in range(1, 9)}
    got, error = review.clean_review(_raw(marks), "object", listing, _presence(), refused)
    assert got is None and "feature 1 (feature 1) is built" in error
    got, error = review.clean_review(_raw(marks), "object", listing, _presence(), refused)
    assert error is None and got["marks"][1]["mark"] == "faint" and "taken as faint" in got["corrected"][0]


def test_a_review_that_calls_an_unbuilt_feature_present_is_refused_then_corrected():
    listing, refused = _list(), set()
    marks = {i: "present" for i in range(1, 9)}
    _, error = review.clean_review(_raw(marks), "object", listing, _presence(), refused)
    assert "feature 3 (feature 3) is not built" in error
    got, _ = review.clean_review(_raw(marks), "object", listing, _presence(), refused)
    assert got["marks"][3]["mark"] == "missing" and "although nothing builds it" in got["corrected"][0]


def test_a_review_never_gives_a_size_of_its_own():
    listing = _list()
    marks = {i: "present" if i <= 2 else "missing" for i in range(1, 9)}
    raw = _raw(marks, changes=[{"item": "F1", "change": "make the arms 120 mm taller"}])
    _, error = review.clean_review(raw, "object", listing, _presence(), set())
    assert "a size is never your word" in error
    raw = _raw(marks, changes=[{"item": "S2", "change": "taller legs, about 20 cm"}])
    got, error = review.clean_review(raw, "object", listing, _presence(), set())
    assert error is None and got["changes"][0]["item"] == "S2"


def test_every_feature_must_be_marked_with_the_picture_it_was_seen_on():
    listing = _list()
    _, error = review.clean_review(_raw({1: "present"}), "object", listing, _presence(), set())
    assert "missing [2, 3, 4, 5, 6, 7, 8]" in error
    raw = _raw({i: "missing" for i in range(1, 9)})
    raw["features"][0]["seen"] = ""
    _, error = review.clean_review(raw, "object", listing, None, set())
    assert "say in `seen`" in error


def _three(listing, silhouettes=(6.0, 7.0, 9.0), changes=None):
    presence = _presence()
    out = []
    for i, s in enumerate(silhouettes):
        marks = {j: ("present" if j == 1 else "faint" if j == 2 else "missing") for j in range(1, 9)}
        got, error = review.clean_review(_raw(marks, silhouette=s, changes=(changes or [[]] * 3)[i]), "object",
                                         listing, presence, set())
        assert error is None
        out.append(got)
    return out


def test_the_middle_score_is_taken_and_computed_criteria_are_measured():
    listing = _list()
    mapping = _mapping(listing)
    tab = acc.table(listing, mapping, inv.finish([dict(r) for r in ROWS]), [2.0, 0.85, 0.95])
    one = review.combine(_three(listing), "object", listing, tab, {"gates": {}, "passed": True})
    assert one["scores"]["silhouette"] == 7.0 and one["spread"]["silhouette"] == [6.0, 7.0, 9.0]
    assert one["scores"]["proportions"] == 10.0 and one["scores"]["materials"] == 10.0
    assert one["marks"][1] == "present" and one["marks"][2] == "faint" and one["marks"][3] == "missing"
    assert one["scores"]["parts"] == round(10 * 1.5 / 8, 2)
    assert not one["verdict"]["passed"] and "missing: F3 feature 3" in one["verdict"]["why"]
    gaps = one["verdict"]["kit_gaps"]
    assert any(g.startswith("F3 feature 3: the kit does not build it") for g in gaps)
    assert any(g.startswith("F2 feature 2: built but does not read") for g in gaps)


def test_the_same_reviews_give_the_same_score():
    listing = _list()
    tab = acc.table(listing, _mapping(listing), inv.finish([dict(r) for r in ROWS]), [2.0, 0.85, 0.95])
    a = review.combine(_three(listing, (6, 7, 9)), "object", listing, tab, {"gates": {}})
    b = review.combine(_three(listing, (9, 7, 6)), "object", listing, tab, {"gates": {}})
    assert a["score"] == b["score"]  # the order the three answered in changes nothing


def test_a_failed_gate_caps_the_clean_build_and_fails_the_version():
    listing = _list()
    tab = acc.table(listing, _mapping(listing), inv.finish([dict(r) for r in ROWS]), [2.0, 0.85, 0.95])
    checks = {"gates": {"no_floaters": {"pass": False, "detail": "11 loose pieces"}}, "passed": False}
    one = review.combine(_three(listing), "object", listing, tab, checks)
    assert one["scores"]["surface"] == 3.0 and "checks failed: no_floaters" in one["verdict"]["why"]


def test_a_judged_change_needs_two_reviewers_and_a_measured_one_needs_none():
    listing = _list()
    tab = acc.table(listing, _mapping(listing), inv.finish([dict(r) for r in ROWS]), [1.6, 0.85, 0.95])
    once = [[{"item": "SILHOUETTE", "change": "a camel back"}], [], []]
    one = review.combine(_three(listing, changes=once), "object", listing, tab, {"gates": {}})
    items = [c["item"] for c in one["verdict"]["sheet_changes"]]
    assert "S1" in items and "SILHOUETTE" not in items  # the measured size is a change; one reviewer's wish is not
    twice = [[{"item": "SILHOUETTE", "change": "a camel back"}], [{"item": "SILHOUETTE", "change": "a hump"}], []]
    one = review.combine(_three(listing, changes=twice), "object", listing, tab, {"gates": {}})
    assert "SILHOUETTE" in [c["item"] for c in one["verdict"]["sheet_changes"]]
    out = review.review_json(one, [], listing, tab, _mapping(listing), "object", acc.measured_score(tab))
    assert out["changes"][0]["target"] == "proportions" and out["tool_faults"] == one["verdict"]["kit_gaps"]


def test_what_landed_is_computed_from_the_two_versions():
    listing = _list()
    mapping = _mapping(listing)
    short = acc.table(listing, mapping, inv.finish([dict(r) for r in ROWS]), [1.6, 0.85, 0.95])
    right = acc.table(listing, mapping, inv.finish([dict(r) for r in ROWS]), [2.0, 0.85, 0.95])
    before = review.review_json(review.combine(_three(listing), "object", listing, short, {"gates": {}}), [],
                                listing, short, mapping, "object", 0)
    after = review.review_json(review.combine(_three(listing), "object", listing, right, {"gates": {}}), [],
                               listing, right, mapping, "object", 0)
    assert review.landed(before, after)[0] == {"change": 1, "landed": True}


def test_every_kind_is_scored_by_the_same_method():
    for kind in ("object", "scene", "car", "person", "mechanism", "ready_made"):
        ids = [c["id"] for c in review.criteria(kind)]
        assert ids[:5] == ["silhouette", "proportions", "parts", "surface", "materials"], kind
    assert [c["id"] for c in review.criteria("person")][5:] == ["face", "rig"]
    assert review.kind_of({"family": "person"}) == "person"
    assert review.kind_of({}, {"kind": "shell", "template": "car"}) == "car"
    assert review.kind_of({"family": "mechanical"}) == "mechanism"
    assert review.kind_of({"family": "scene"}) == "scene" and review.kind_of({"family": "furniture"}) == "object"
    assert at.load_rubric(None, {"family": "person"})["kind"] == "person"


def test_a_car_reviewer_scores_every_area():
    from modelgen.pipeline import Round
    listing = _list()
    rnd = Round(project="p", number=1, dir=Path("."), files=None, spec={}, plan={"kind": "shell", "template": "car"})
    sink = {}
    tools = {t.name: t for t in at.critic_tools(rnd, {"turntable": "t.jpg"},
                                                 {"kind": "car", "listing": listing, "presence": None}, sink)}
    assert "areas" in tools["submit_review"].schema["required"]
    raw = _raw({i: "present" for i in range(1, 9)})
    assert "score every area" in tools["submit_review"].fn(raw)["error"]
    raw["areas"] = {a: 7 for a in review.kind("car")["areas"]}
    assert tools["submit_review"].fn(raw)["ok"] and sink["review"]["areas"]["nose"] == 7


def test_a_gap_is_logged_once_with_its_kind_and_feature(tmp_path):
    rows = [{"source": "acceptance", "text": "F3 crest rail: no field", "feature": "crest rail"}]
    assert sheet_paths.log_gaps(tmp_path, "furniture", "sofa", 1, rows) == 1
    assert sheet_paths.log_gaps(tmp_path, "furniture", "sofa", 2, rows) == 0  # the same gap, the next version
    line = json.loads((tmp_path / sheet_paths.GAPS_FILE).read_text("utf-8"))
    assert line["kind"] == "furniture" and line["feature"] == "crest rail" and line["source"] == "acceptance"


# --- the calibration set ---------------------------------------------------------------------------

def test_every_calibration_list_is_a_valid_acceptance_list_and_every_case_names_its_object():
    from modelgen import calibrate
    lists, cases = calibrate.load()
    for name, raw in lists.items():
        listing = acc.clean(raw)
        listed = [f for f in listing["features"] if f.get("kind") != "pose"]  # the pose is judged, not built
        assert len(listed) == len(cases["objects"][name]["features"]), name
    assert {c["object"] for c in cases["cases"]} <= set(lists)
    ids = {c["id"] for c in cases["cases"]}
    assert all(r["a"] in ids and r.get("b", r["a"]) in ids for r in cases["rules"])


def test_a_calibration_case_builds_its_rows_from_the_saved_parts():
    from modelgen import calibrate
    lists, cases = calibrate.load()
    listing = acc.clean(lists["sword"])
    measure = {"parts": [{"part": "blade", "min": [-0.025, -0.003, 0.17], "max": [0.025, 0.003, 0.95]},
                         {"part": "guard", "min": [-0.1, -0.008, 0.15], "max": [0.1, 0.008, 0.17]},
                         {"part": "grip", "min": [-0.015, -0.012, 0.05], "max": [0.015, 0.012, 0.15]},
                         {"part": "pommel", "min": [-0.027, -0.015, 0.0], "max": [0.027, 0.015, 0.054]}]}
    case = next(c for c in cases["cases"] if c["id"] == "sword-v2")
    rows, mapping = calibrate.case_rows(cases["objects"]["sword"], case, listing, measure,
                                        {"blade": "#B9BEC4", "grip": "#4A2F1D"})
    by = {r["name"]: r for r in rows}
    assert by["fuller"]["reads"] is False and by["wheel pommel"]["reads"]
    assert [m["how"] for m in mapping].count("cannot") == 1  # the peened tang end was never built
    tab = acc.table(listing, mapping, rows, [0.2, 0.03, 0.95])
    assert tab["sizes"][0]["credit"] == 1.0 and tab["colours"][0]["credit"] == 1.0


def test_the_calibration_rules_are_checked_and_a_pass_mark_is_proposed():
    from modelgen import calibrate
    results = [{"id": "a", "score": 70.0, "passed": False, "marks": {"13": "faint"}},
               {"id": "b", "score": 71.5, "passed": False, "marks": {}},
               {"id": "phone-v1", "score": 81.0, "passed": True}]
    rules = calibrate.check_rules([{"kind": "within", "a": "a", "b": "b", "points": 2, "why": ""},
                                   {"kind": "above", "a": "a", "b": "b", "why": ""},
                                   {"kind": "mark_not", "a": "a", "feature": 13, "mark": "missing", "why": ""}], results)
    assert [r["held"] for r in rules] == [True, False, True]
    assert calibrate.propose_pass_mark(results)["proposed"] == 75


def test_a_failed_hard_gate_caps_the_whole_score():
    listing = _list()
    tab = acc.table(listing, _mapping(listing), inv.finish([dict(r) for r in ROWS]), [2.0, 0.85, 0.95])
    whole = review.combine(_three(listing), "object", listing, tab, {"gates": {}})
    broken = review.combine(_three(listing), "object", listing, tab,
                            {"gates": {"no_floaters": {"pass": False, "detail": "11 loose pieces"}}})
    assert whole["score"] > 30 and broken["score"] == 30.0


def test_a_requested_pose_is_a_feature_every_critic_marks_and_nothing_builds():
    listing = _list(pose="at rest, the arm folded")
    pose = listing["features"][-1]
    assert pose["name"] == "pose as asked" and pose["kind"] == "pose" and pose["what"] == "at rest, the arm folded"
    mapping = acc.clean_mapping([{"feature": 1, "how": "built", "makes": ["arms"]}]
                                + [{"feature": i, "how": "cannot"} for i in range(2, 9)], listing, ROWS)
    assert mapping[-1] == {"feature": 9, "how": "built", "makes": [], "note": "judged by eye"}
    presence = acc.presence(listing, mapping, inv.finish([dict(r) for r in ROWS]))
    assert presence[-1]["built"] and presence[-1]["reads"]


def test_calibration_runs_cases_side_by_side_but_one_blender_job_at_a_time():
    import asyncio
    import types
    from modelgen import calibrate
    running, most = [0], [0]

    async def job(*a, **k):
        running[0] += 1
        most[0] = max(most[0], running[0])
        await asyncio.sleep(0.01)
        running[0] -= 1
        return "done"

    fake = types.SimpleNamespace(run_job_async=job)
    calibrate.one_blender_at_a_time(fake)

    async def many():
        return await asyncio.gather(*(fake.run_job_async() for _ in range(5)))

    assert asyncio.run(many()) == ["done"] * 5 and most[0] == 1
