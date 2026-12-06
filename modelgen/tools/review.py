"""The one critic's scoring, for every kind of model (OBJECTS_PLAN.md, "One critic").

Three reviewers look at the same version independently and none sees an earlier score. Each marks
every feature of the version's acceptance list (present, built but does not read, crude, missing)
naming the picture it judged it on, scores the judged criteria against written anchors
(review_kinds.yaml), and may propose changes, each tied to an item of the list. This module:

- checks each review's claims against what was built (tools/inventory.py): a feature the build
  made cannot be "missing", a feature it did not make cannot be "present"; a size is never the
  reviewer's word, it is measured;
- computes the criteria the measurements decide (features, sizes, colours, a mechanism's meshing);
- takes the middle of the three judged scores and the middle mark of each feature;
- and gives one verdict in three parts: the changes the sheet can make, the gaps in the kit, and
  pass or fail.

The review.json it writes keeps every field the rest of ModelGen reads (scores, score, summary,
changes, tool_faults, areas) and adds the acceptance results, the three reviews and the verdict.
Nothing here runs an agent or Blender.
"""

import json
import re
import statistics
from functools import lru_cache

import yaml

from .. import config
from ..colours import name_hex
from . import acceptance as acc

KINDS_FILE = config.PACKAGE / "review_kinds.yaml"
MARKS = ("present", "faint", "crude", "missing")   # faint: built, but too small or too close in colour to read
MARK_CREDIT = {"present": 1.0, "faint": 0.5, "crude": 0.5, "missing": 0.0}
MARK_RANK = {"missing": 0, "crude": 1, "faint": 2, "present": 3}
REVIEWERS = 3
MAX_CHANGES = 7


@lru_cache(maxsize=1)
def _data():
    return yaml.safe_load(KINDS_FILE.read_text(encoding="utf-8"))


def reload():
    _data.cache_clear()


def kind_of(spec, plan=None):
    """Which kind's data a version is scored with: car, person, mechanism, scene, ready_made or object."""
    spec, plan = spec or {}, plan or {}
    family = str(spec.get("family") or "")
    if plan.get("kind") == "shell" or plan.get("template") == "car" or spec.get("car") or family == "car":
        return "car"
    if family == "person" or plan.get("kind") == "character":
        return "person"
    if family == "mechanical" or plan.get("kind") == "parts" or spec.get("mechanism"):
        return "mechanism"
    if family == "scene" or spec.get("sheet_path") == "environment":
        return "scene"
    if plan.get("kind") in ("library", "animal") or spec.get("ready_made"):
        return "ready_made"
    return "object"


def kind(name):
    return dict(_data()["kinds"].get(name) or _data()["kinds"]["object"])


def criteria(kind_name):
    """The criteria a kind is scored on: the five shared ones, then the kind's extra ones, each with
    its id, name, weight, how (judged or computed), anchors (the kind's own anchor lines first) and caps."""
    k = kind(kind_name)
    own = k.get("anchors") or {}
    out = []
    for c in _data()["criteria"]:
        c = dict(c)
        if c["id"] in own:
            c["anchors"] = {**(c.get("anchors") or {}), **own[c["id"]]}
        out.append(c)
    return out + [dict(c) for c in k.get("extra") or []]


def judged_ids(kind_name):
    return [c["id"] for c in criteria(kind_name) if c.get("how") == "judged"]


def anchor_lines(kind_name):
    """The written anchors of every judged criterion, for the critic's task."""
    out = []
    for c in criteria(kind_name):
        if c.get("how") != "judged":
            continue
        out.append(f"- `{c['id']}` ({c['name']}):")
        for level in sorted(c.get("anchors") or {}, key=lambda v: -int(v)):
            out.append(f"    {level}: {c['anchors'][level]}")
    return out


# --- one reviewer's submission ---------------------------------------------------------------

def clean_review(raw, kind_name, listing, presence, refused=None):
    """One reviewer's review checked against what was built. Returns (review, error): error is a
    message for the reviewer when a claim is refused for the first time (refused: the set of what
    was already refused once, kept by the caller); a second time the claim is corrected and noted
    in review["corrected"]. review: {scores, marks {feature id: {mark, seen}}, changes, kit_gaps,
    areas, summary, corrected}."""
    refused = refused if refused is not None else set()
    ids = judged_ids(kind_name)
    scores = {}
    for i in ids:
        try:
            v = float((raw.get("scores") or {}).get(i))
        except (TypeError, ValueError):
            return None, f"score every judged criterion 0 to 10: {ids}"
        scores[i] = max(0.0, min(10.0, v))
    built = {p["feature"]: p for p in presence or []}
    feats = {f["id"]: f for f in listing["features"]}
    marks, problems, corrected = {}, [], []
    for m in raw.get("features") or []:
        try:
            fid = int(m.get("feature"))
        except (TypeError, ValueError):
            continue
        mark = str(m.get("mark") or "").lower()
        if fid not in feats or mark not in MARKS:
            continue
        seen = " ".join(str(m.get("seen") or "").split())[:200]
        marks[fid] = {"mark": mark, "seen": seen}
    unmarked = [f for f in feats if f not in marks]
    if unmarked:
        return None, f"mark every feature of the acceptance list by its number: missing {unmarked}"
    blind = [f for f, m in marks.items() if not m["seen"]]
    if blind:
        return None, (f"features {blind}: say in `seen` which picture (or close-up) you judged each on and what "
                      "you saw there")
    for fid, m in marks.items():
        p = built.get(fid)
        if p is None:
            continue  # nothing known about what was built (a ready-made model): the eye decides
        if m["mark"] == "missing" and p["built"]:
            key = f"missing:{fid}"
            if key not in refused:
                problems.append(f"feature {fid} ({feats[fid]['name']}) is built ({', '.join(p['rows'])}): it is not "
                                "missing. If you cannot see it, mark it faint (built but does not read) or crude, "
                                "and say why")
                refused.add(key)
            else:
                m["mark"] = "faint"
                corrected.append(f"feature {fid}: marked missing although built ({', '.join(p['rows'])}); "
                                 "taken as faint")
        elif m["mark"] in ("present", "crude", "faint") and not p["built"]:
            key = f"present:{fid}"
            if key not in refused:
                problems.append(f"feature {fid} ({feats[fid]['name']}) is not built by this version: it cannot be "
                                f"{m['mark']}. Look again: what you saw is another part")
                refused.add(key)
            else:
                corrected.append(f"feature {fid}: marked {m['mark']} although nothing builds it; taken as missing")
                m["mark"] = "missing"
    sizes_said = [c for c in raw.get("changes") or [] if re.search(r"\b\d+(\.\d+)?\s*(mm|cm|m)\b", str(c.get("change")))
                  and not str(c.get("item") or "").upper().startswith("S")]
    if sizes_said and "sizes" not in refused:
        problems.append("a size is never your word: the sizes are measured (the size table in your task). Tie a "
                        "change about a size to its size item (S1, S2...) and say only which way it should go, or "
                        "drop the number")
        refused.add("sizes")
    if problems:
        return None, "; ".join(problems)
    changes = []
    for c in (raw.get("changes") or [])[:MAX_CHANGES]:
        item = str(c.get("item") or "").strip().upper()
        if not re.match(r"^(F\d+|S\d+|C\d+|SILHOUETTE|SURFACE|FACE|RIG|MOTION|POSE)$", item):
            continue
        text = " ".join(str(c.get("change") or "").split())[:300]
        if text:
            changes.append({"item": item, "change": text,
                            "short": " ".join(str(c.get("short") or text).split()[:8])})
    gaps = [" ".join(str(g).split())[:240] for g in raw.get("kit_gaps") or [] if str(g).strip()][:MAX_CHANGES]
    areas = {}
    for a in kind(kind_name).get("areas") or []:
        try:
            areas[a] = max(0.0, min(10.0, float((raw.get("areas") or {}).get(a))))
        except (TypeError, ValueError):
            return None, f"score every area of the car 0 to 10: {kind(kind_name)['areas']}"
    return {"scores": scores, "marks": marks, "changes": changes, "kit_gaps": gaps, "areas": areas,
            "summary": " ".join(str(raw.get("summary") or "").split())[:600], "corrected": corrected}, None


# --- the three reviews made one ------------------------------------------------------------

def _median(values):
    vals = [v for v in values if v is not None]
    return round(float(statistics.median(vals)), 2) if vals else None


def _middle_mark(marks):
    ranked = sorted(MARK_RANK[m] for m in marks)
    rank = ranked[len(ranked) // 2] if len(ranked) % 2 else ranked[len(ranked) // 2 - 1]  # the lower middle on a tie
    return next(m for m, r in MARK_RANK.items() if r == rank)


def _caps(kind_name, checks):
    """{criterion: the most it may score} from the gates and the build's own numbers."""
    gates = (checks or {}).get("gates") or {}
    out = {}
    for c in criteria(kind_name):
        for gate, cap in (c.get("caps") or {}).items():
            failed = False
            if gate == "over_budget":
                failed = bool((checks or {}).get("over_budget"))
            elif gate == "unmaterialled":
                failed = bool((checks or {}).get("unmaterialled"))
            elif gate in gates:
                failed = not gates[gate].get("pass", True)
            if failed:
                out[c["id"]] = min(out.get(c["id"], 10.0), float(cap))
    return out


MESH_GATES = ("parts_on_their_mounts", "teeth_clear", "teeth_engaged", "centre_distance", "speed_ratio", "no_clashes")


def _computed(cid, listing, tab, marks, checks):
    """A computed criterion's score 0-10, or None when there is nothing to compute it from."""
    if cid == "parts":
        feats = listing["features"]
        if not feats:
            return None
        weight = {f["id"]: (1.0 if f.get("must", True) else 0.5) for f in feats}
        got = sum(weight[f["id"]] * MARK_CREDIT[marks[f["id"]]] for f in feats)
        return round(10.0 * got / sum(weight.values()), 2)
    if cid == "proportions":
        vals = [s["credit"] for s in (tab or {}).get("sizes") or [] if s["credit"] is not None]
        return round(10.0 * sum(vals) / len(vals), 2) if vals else None
    if cid == "materials":
        vals = [c["credit"] for c in (tab or {}).get("colours") or [] if c["credit"] is not None]
        return round(10.0 * sum(vals) / len(vals), 2) if vals else None
    if cid == "meshing":
        gates = (checks or {}).get("gates") or {}
        mine = [g for g in MESH_GATES if g in gates]
        if not mine:
            return None
        if not gates.get("parts_on_their_mounts", {"pass": True})["pass"]:
            return 0.0
        return round(10.0 * sum(1 for g in mine if gates[g]["pass"]) / len(mine), 2)
    return None


def combine(reviews, kind_name, listing, tab, checks, pass_score=80.0):
    """The one review of a version from its three (cleaned) reviews: the judged scores' medians,
    the middle mark of each feature (never better than what was built allows), the computed
    criteria, the weighted score, and the verdict. tab: acceptance.table of the version."""
    crit = criteria(kind_name)
    caps = _caps(kind_name, checks)
    presence = {p["feature"]: p for p in (tab or {}).get("presence") or []}
    marks = {}
    for f in listing["features"]:
        got = [r["marks"][f["id"]]["mark"] for r in reviews if f["id"] in r["marks"]]
        mark = _middle_mark(got) if got else "missing"
        p = presence.get(f["id"])
        if p is not None and not p["built"]:
            mark = "missing"
        elif p is not None and p["built"] and mark == "missing":
            mark = "faint"
        elif p is not None and p["built"] and not p["reads"] and mark == "present":
            mark = "faint"  # the measurements say it is too small or faint to read, whatever was seen
        marks[f["id"]] = mark
    scores, spread, how = {}, {}, {}
    for c in crit:
        if c.get("how") == "judged":
            vals = [r["scores"].get(c["id"]) for r in reviews]
            v = _median(vals)
            spread[c["id"]] = [x for x in vals if x is not None]
        else:
            v = _computed(c["id"], listing, tab, marks, checks)
            if v is None:  # nothing to compute it from (no sizes measurable): the judged silhouette stands in
                v = _median([r["scores"].get("silhouette") for r in reviews])
        if v is not None and c["id"] in caps:
            v = min(v, caps[c["id"]])
        scores[c["id"]] = v if v is not None else 0.0
        how[c["id"]] = c.get("how")
    total = weight = 0.0
    for c in crit:
        total += float(c["weight"]) * scores[c["id"]]
        weight += float(c["weight"])
    score = round(10.0 * total / weight, 1) if weight else 0.0
    gates = (checks or {}).get("gates") or {}
    for gate, cap in (_data().get("score_caps") or {}).items():
        if gate in gates and not gates[gate].get("pass", True):
            score = min(score, float(cap))
    areas = {}
    for a in kind(kind_name).get("areas") or []:
        areas[a] = _median([r["areas"].get(a) for r in reviews])
    verdict = _verdict(reviews, kind_name, listing, tab, marks, checks, score, pass_score)
    middle = sorted(reviews, key=lambda r: r["scores"].get("silhouette", 0))[len(reviews) // 2] if reviews else {}
    return {"scores": scores, "score": score, "how": how, "spread": spread, "marks": marks, "areas": areas,
            "verdict": verdict, "summary": middle.get("summary", ""),
            "corrected": [c for r in reviews for c in r.get("corrected") or []]}


def _verdict(reviews, kind_name, listing, tab, marks, checks, score, pass_score):
    targets = kind(kind_name).get("targets") or {}
    feats = {f["id"]: f for f in listing["features"]}
    changes, gaps = [], []
    # measured: sizes and colours off, features not built — each a sheet change unless the kit cannot
    cannot = {p["feature"] for p in (tab or {}).get("presence") or [] if not p["built"]}
    for s in (tab or {}).get("sizes") or []:
        if s["credit"] is not None and s["credit"] < 1.0 and (s["feature"] == acc.WHOLE or s["feature"] not in cannot):
            what = "the whole model" if s["feature"] == acc.WHOLE else feats[s["feature"]]["name"]
            way = "bigger" if s["built"] is not None and s["built"] < s["min"] else "smaller"
            want = f"{s['min']:g} to {s['max']:g} m"
            changes.append({"item": f"S{s['id']}", "target": targets.get("size", "proportions"),
                            "parameter": f"{what} {s['axis']}", "criterion": "proportions",
                            "change": f"{what}: its {s['axis']} measures {s['built']:.3f} m; make it {want} "
                                      f"({s['source']})" if s["built"] is not None else
                                      f"{what}: make its {s['axis']} {want}",
                            "short": f"{what[:30]} {way}", "measured": True})
    for c in (tab or {}).get("colours") or []:
        if c["credit"] is not None and c["credit"] < 1.0:
            what = "the whole model" if c["feature"] == acc.WHOLE else feats[c["feature"]]["name"]
            changes.append({"item": f"C{c['id']}", "target": targets.get("colour", "materials"),
                            "parameter": f"{what} colour", "criterion": "materials",
                            "change": f"{what}: wears {c['built'] or 'no colour'}, should be {c['hex']} ({c['source']})",
                            "short": f"{what[:30]} colour {c['hex']}", "measured": True,
                            # beside the fields other programs read: the same change with colour names
                            "plain": name_hex(f"{what[:30]} colour {c['hex']}"),
                            "plain_change": name_hex(f"{what}: wears {c['built'] or 'no colour'}, should be "
                                                     f"{c['hex']}")})
    for fid, mark in marks.items():
        f = feats[fid]
        if fid in cannot:
            gaps.append(f"F{fid} {f['name']}: the kit does not build it")
        elif mark == "faint":
            why = next((p.get("why") for p in (tab or {}).get("presence") or [] if p["feature"] == fid and p.get("why")),
                       "")
            gaps.append(f"F{fid} {f['name']}: built but does not read in the renders" + (f" ({why})" if why else ""))
    # judged: a change two of the three reviewers tie to the same item; a kit gap two of them name
    by_item = {}
    for r in reviews:
        for c in r.get("changes") or []:
            by_item.setdefault(c["item"], []).append(c)
    agreed = max(2, (len(reviews) + 1) // 2) if len(reviews) > 1 else 1
    measured_items = {c["item"] for c in changes}
    for item, said in by_item.items():
        if item in measured_items or len(said) < agreed:
            continue
        crit = {"F": "parts", "S": "proportions", "C": "materials"}.get(item[0], item.lower())
        target_key = {"F": "feature", "S": "size", "C": "colour"}.get(item[0], item.lower())
        if item[0] == "F" and item[1:].isdigit() and int(item[1:]) in cannot:
            continue  # the kit cannot build it: a gap, already listed, never a change
        first = said[0]
        changes.append({"item": item, "target": targets.get(target_key, targets.get("feature", "details")),
                        "parameter": item, "criterion": crit if crit in {c["id"] for c in criteria(kind_name)} else
                        "silhouette", "change": first["change"], "short": first["short"], "agreed": len(said)})
    seen = {g.lower() for g in gaps}
    words = {}
    for r in reviews:
        for g in r.get("kit_gaps") or []:
            key = re.sub(r"[^a-z ]", "", g.lower())[:60]
            words.setdefault(key, []).append(g)
    for key, said in words.items():
        if len(said) >= agreed and said[0].lower() not in seen:
            gaps.append(said[0])
    gates = (checks or {}).get("gates") or {}
    failed_gates = sorted(k for k, g in gates.items() if not g.get("pass", True))
    missing_must = [f"F{fid} {feats[fid]['name']}" for fid, m in marks.items()
                    if m == "missing" and feats[fid].get("must", True)]
    passed = not failed_gates and not missing_must and score >= pass_score
    why = []
    if failed_gates:
        why.append("checks failed: " + ", ".join(failed_gates))
    if missing_must:
        why.append("missing: " + "; ".join(missing_must))
    if score < pass_score:
        why.append(f"score {score:g} under the pass mark {pass_score:g}")
    return {"sheet_changes": changes[:MAX_CHANGES * 2], "kit_gaps": gaps, "passed": passed,
            "why": "; ".join(why) if why else "every check passed, every listed feature is there and the score "
                                                "reaches the pass mark"}


def review_json(one, reviews, listing, tab, mapping, kind_name, measured):
    """What is saved as review.json and in the database: the fields every reader already uses, then
    the acceptance results, the three reviews and the verdict."""
    v = one["verdict"]
    out = {"scores": one["scores"], "score": one["score"], "summary": one["summary"],
           "changes": [{k: c[k] for k in ("target", "parameter", "change", "short", "criterion", "item", "plain",
                                                      "plain_change") if k in c}
                       for c in v["sheet_changes"]],
           "tool_faults": list(v["kit_gaps"]), "kind": kind_name, "method": "one critic: three reviews, median",
           "verdict": v, "acceptance": {"list": listing, "mapping": mapping, "marks": one["marks"], **(tab or {})},
           "measured_score": measured, "how": one["how"], "spread": one["spread"],
           "reviews": reviews, "corrected": one["corrected"]}
    if one.get("areas"):
        out["areas"] = one["areas"]
    return out


def landed(previous, current):
    """Which of the previous version's sheet changes the new version made, computed from the two
    acceptance tables: a size or colour change landed when its credit rose, a feature change when
    its mark rose. [{change, landed}] by the previous list's numbers."""
    if not previous or not current:
        return []
    prev_acc, cur_acc = previous.get("acceptance") or {}, current.get("acceptance") or {}

    def credit(accd, item):
        kind_, n = item[0], item[1:]
        rows = accd.get("sizes" if kind_ == "S" else "colours" if kind_ == "C" else "marks") or []
        if kind_ == "F":
            m = (accd.get("marks") or {}).get(n) or (accd.get("marks") or {}).get(int(n) if n.isdigit() else n)
            return MARK_RANK.get(m, -1)
        for r in rows:
            if str(r.get("id")) == n:
                return r.get("credit") if r.get("credit") is not None else -1
        return -1

    out = []
    for i, c in enumerate(previous.get("changes") or [], 1):
        item = str(c.get("item") or "")
        if not item or item[0] not in "FSC":
            jud_prev = (previous.get("scores") or {}).get(c.get("criterion"))
            jud_cur = (current.get("scores") or {}).get(c.get("criterion"))
            out.append({"change": i, "landed": bool(jud_prev is not None and jud_cur is not None and jud_cur > jud_prev)})
            continue
        out.append({"change": i, "landed": credit(cur_acc, item) > credit(prev_acc, item)})
    return out


def changes_for_designer(review):
    """The verdict's sheet changes as numbered words for the designer (the sheet paths' rounds)."""
    lines = []
    for c in (review or {}).get("changes") or []:
        lines.append(f"{c.get('item') or c.get('target')}: {c.get('change')}")
    return lines


def dumps(obj):
    return json.dumps(obj, indent=1, ensure_ascii=False, default=str)
