"""The server side of the decluttered page: one conversation per model, drafts, queued changes,
answers by model, undo after delete, the plain review and health. Every Claude call is a fake; no
Blender runs."""

import asyncio

import pytest
from fastapi.testclient import TestClient

from modelgen import db, director, pipeline, questions, runner, server, studio_state
from modelgen.colours import name_hex
from modelgen.messages import AssistantMessage, ResultMessage, TextBlock


@pytest.fixture(autouse=True)
def clean_state():
    questions.OPEN.clear()
    pipeline.PENDING_DELETE.clear()
    pipeline.SELECTED.clear()
    yield
    questions.OPEN.clear()
    pipeline.PENDING_DELETE.clear()
    pipeline.SELECTED.clear()


def fake(text="ok", captured=None, calls=()):
    """A director run that calls the named tools ((name, args), ...) and then says text."""
    async def query(*, prompt, options):
        if captured is not None:
            captured.append({"prompt": prompt, "tools": [t.name for t in options.tools]})
        tools = {t.name: t for t in options.tools}
        for name, args in calls:
            await tools[name].handler(args)
        yield AssistantMessage(content=[TextBlock(text=text)], model="m")
        yield ResultMessage(subtype="success", duration_ms=1, duration_api_ms=1, is_error=False, num_turns=1,
                            session_id="s", total_cost_usd=0.0, result=text)
    return query


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(runner, "query", fake("fine"))
    with TestClient(server.app) as c:
        yield c


def scored(title, score=55.0, passed=False, review=None):
    name = db.create_project(title, f"a {title}")["name"]
    db.add_version(name, 1)
    db.update_version(name, 1, status="done", score=score, passed=int(passed),
                      review=review or {"score": score, "summary": "The seat is thin.", "scores": {"silhouette": 6},
                                        "changes": [{"target": "seat", "parameter": "thickness",
                                                     "change": "make it 30 mm"},
                                                    {"target": "leg", "parameter": "taper", "change": "taper them"}]},
                      checks={"passed": True, "gates": {"watertight": {"pass": True, "detail": "closed"}}, "warnings": []})
    db.update_project(name, status="done" if passed else "needs_changes", base_version=1)
    (pipeline.version_dir(name, 1) / "renders").mkdir(parents=True, exist_ok=True)
    return name


def test_hange_reads_only_the_open_models_history():
    a, b = db.create_project("oak stool", "x")["name"], db.create_project("red mug", "y")["name"]
    db.add_message("user", "make the stool taller", a)
    db.add_message("user", "make the mug blue", b)
    seen = []
    asyncio.run(director.chat_turn("and darker", a, query_fn=fake(captured=seen)))
    assert "make the stool taller" in seen[0]["prompt"] and "mug" not in seen[0]["prompt"]
    assert [m["project"] for m in db.messages(project=a)] == [a, a, a]


def test_messages_are_kept_and_fetched_per_model(client):
    a, b = db.create_project("oak stool", "x")["name"], db.create_project("red mug", "y")["name"]
    village = db.create_project("hydrant", "z", options={"api": {"client": "village"}})["name"]
    db.add_message("user", "before conversations", None)
    for n in range(3):
        db.add_message("user", f"stool {n}", a)
    db.add_message("assistant", "mug reply", b)
    got = client.get(f"/api/messages?project={a}&limit=2").json()["messages"]
    assert [m["text"] for m in got] == ["stool 1", "stool 2"]
    older = client.get(f"/api/messages?project={a}&before={got[0]['id']}").json()["messages"]
    assert [m["text"] for m in older] == ["stool 0"]
    assert client.get(f"/api/messages?project={b}").json()["messages"][0]["role"] == "director"
    assert [m["text"] for m in client.get("/api/messages?project=archive").json()["messages"]] == ["before conversations"]
    page = client.get(f"/api/page?project={a}").json()
    assert {m["project"] for m in page["chat"]} == {a}
    assert {t["project"] for t in page["threads"]} == {a, b} and village not in {m["project"] for m in page["models"]}
    index = db.conn().execute("PRAGMA index_list(messages)").fetchall()
    assert any(r[1] == "messages_by_project" for r in index)


def test_a_draft_asks_then_briefs_and_only_start_makes_the_model(client, monkeypatch):
    draft = client.post("/api/drafts").json()["draft"]
    seen = []
    monkeypatch.setattr(runner, "query", fake("Wood or metal?", captured=seen,
                                              calls=[("ask_question", {"options": ["Wood", "Metal"]})]))
    reply = client.post("/api/chat", json={"text": "a stool", "draft": draft,
                                           "options": {"budget_usd": 2}}).json()
    assert "start_build" not in seen[0]["tools"] and "ask_question" in seen[0]["tools"]
    assert reply["meta"]["cards"][0] == {"type": "question", "qid": f"{draft}-q1", "options": ["Wood", "Metal"],
                                         "answered": None}
    assert db.list_projects() == []
    monkeypatch.setattr(runner, "query", fake("Here is the brief.", calls=[
        ("post_brief", {"title": "oak stool", "request": "a three-legged oak stool", "kind": "stool"})]))
    reply = client.post("/api/chat", json={"text": "Wood", "draft": draft}).json()
    brief = reply["meta"]["cards"][0]
    assert brief["type"] == "brief" and brief["draft"] == draft and brief["budget"] == 2.0
    thread = f"draft:{draft}"
    assert db.messages(project=thread)[1]["meta"]["cards"][0]["answered"] == "Wood"  # the button became the answer
    assert db.list_projects() == []  # nothing is built until Start building
    started = []
    monkeypatch.setattr(server.blender, "available", lambda: True)
    monkeypatch.setattr(pipeline, "start", lambda name, **kw: started.append((name, kw)))
    name = client.post(f"/api/drafts/{draft}/start", json={}).json()["project"]
    assert started == [(name, {"request": "a three-legged oak stool", "on_done": director.report})]
    assert db.get_project(name)["options"]["budget_usd"] == 2.0
    assert db.messages(project=thread) == [] and len(db.messages(project=name)) == 4


def test_a_change_sent_mid_build_is_queued_and_starts_when_the_build_ends(monkeypatch):
    name = scored("oak stool")
    monkeypatch.setattr(pipeline.blender, "available", lambda: True)
    monkeypatch.setattr(director.blender, "available", lambda: True)
    monkeypatch.setattr(pipeline, "is_running", lambda project: True)
    msg = asyncio.run(director.chat_turn("make it darker", name, query_fn=fake(
        "Queued.", calls=[("request_changes", {"changes": "darker oak"})])))
    assert msg["queued"] and msg["meta"]["cards"][0]["type"] == "queued" and msg["meta"]["cards"][0]["version"] == 3
    assert [i["text"] for i in db.queue(name)] == ["darker oak"]
    monkeypatch.undo()
    runs = []

    async def fake_run(project, request, changes, next_version=False):
        runs.append(changes)
        return {"ok": True}
    monkeypatch.setattr(pipeline, "_run", fake_run)

    async def main():
        await pipeline.start(name, next_version=True)
        for _ in range(50):
            await asyncio.sleep(0.01)
            if len(runs) == 2 and not pipeline.is_running(name):
                break
    asyncio.run(main())
    assert runs == [None, "darker oak"] and db.queue(name) == []


def test_stop_can_drop_the_queue(client, monkeypatch):
    name = scored("oak stool")
    pipeline.queue(name, "darker oak")
    monkeypatch.setattr(pipeline, "stop", lambda project: True)
    client.post(f"/api/projects/{name}/stop", json={"queue": "keep"})
    assert db.queue(name)
    client.post(f"/api/projects/{name}/stop", json={"queue": "drop"})
    assert db.queue(name) == []


def test_an_answer_goes_to_the_model_it_names(client):
    a, b = scored("oak stool"), scored("red mug")
    asks = {q["project"]: q for q in client.get("/api/page").json()["asks"]}
    assert set(asks) == {a, b} and asks[b]["options"][0] == "Accept v1"
    r = client.post("/api/answer", json={"project": b, "qid": asks[b]["qid"], "choice": "Accept v1"}).json()
    assert r["action"] == "accepted" and r["project"] == b
    assert db.get_project(b)["accepted_version"] == 1 and db.get_project(a)["accepted_version"] is None

    async def two_wait():
        ta = asyncio.create_task(questions.ask(a, "critic", "Keep the legs?", ["yes", "no"], timeout=5))
        tb = asyncio.create_task(questions.ask(b, "critic", "Keep the handle?", ["yes", "no"], timeout=5))
        await asyncio.sleep(0.01)
        assert questions.answer("critic", "no", project=b)["project"] == b
        await asyncio.sleep(0.01)
        assert not ta.done() and await tb == "no"
        questions.answer("critic", "yes", project=a)
        return await ta
    assert asyncio.run(two_wait()) == "yes"


def test_a_deleted_version_can_be_undone_until_the_timer_runs(client, monkeypatch):
    name = scored("oak stool")
    timers = []
    monkeypatch.setattr(server, "_later", lambda s, fn: timers.append(fn) or type("T", (), {"cancel": lambda self: None})())
    assert client.post(f"/api/projects/{name}/versions/1/delete").json()["undo_seconds"] == 8
    v = client.get(f"/api/page?project={name}").json()["model"]["versions"][0]
    assert v["pending_delete"] is True
    assert client.get(f"/api/projects/{name}/versions/1/export.zip").status_code == 409
    assert client.post(f"/api/projects/{name}/revert", json={"version": 1}).status_code == 409
    assert pipeline.base_number(name) is None  # no build starts from it
    assert client.post(f"/api/projects/{name}/versions/1/undo").json() == {"ok": True}
    timers.pop()()  # the undo time ends: nothing is removed after an undo
    assert db.get_version(name, 1) and pipeline.version_dir(name, 1).is_dir()
    client.post(f"/api/projects/{name}/versions/1/delete")
    timers.pop()()
    assert db.get_version(name, 1) is None


def test_an_old_review_still_gives_a_plain_review():
    name = scored("red mug", score=69.0, review={"score": 69.0, "summary": "Close, but the glaze is #1f3a8a. The rim is fine.",
                                     "scores": {"silhouette": 7},
                                     "changes": [{"target": "materials", "parameter": "glaze colour",
                                                  "change": "make it #c0392b"}]})
    db.add_version(name, 2)
    db.update_version(name, 2, status="done", score=60.0, review={"score": 60.0, "summary": "", "scores": {},
                                                                  "changes": [{"target": "materials",
                                                                               "parameter": "glaze colour",
                                                                               "change": "make it #c0392b"}]},
                      checks={"passed": True, "gates": {}, "warnings": []})
    vs = {v["number"]: v for v in studio_state.versions(name)}
    p = vs[1]["plain"]
    assert p["score"] == 6.9 and p["pass"] == 7.8 and p["passed"] is False
    assert [r["key"] for r in p["rules"]] == ["score", "checks", "features"] and not p["rules"][0]["ok"]
    assert p["sentence"] == "Close, but the glaze is dark blue." and "#" not in p["details"]["notes"]
    assert p["fixable"][0]["short"] == "glaze colour" and "red" in p["fixable"][0]["text"]
    nxt = pipeline.next_changes(name)
    assert nxt["items"] and p["next"]["items"][0]["text"] == "glaze colour: make it red"
    assert [(i["target"], i["auto"]) for i in p["next"]["items"]] == [(i["target"], i["auto"]) for i in nxt["items"]]
    assert vs[2]["plain"]["fixable"][0]["asked"] == 1 and vs[2]["plain"]["trend"] == [
        {"version": 1, "score": 6.9}, {"version": 2, "score": 6.0}]


def test_only_the_ticked_items_reach_the_build():
    name = scored("oak stool")
    items = pipeline.next_changes(name)["items"]
    pipeline.SELECTED[name] = {(items[1]["target"], items[1]["text"])}
    notes, review = pipeline.critic_notes_of(name, 1, ["seat", "leg"])
    assert notes == {"leg": ["taper: taper them"]} and len(review["changes"]) == 2  # the review judges them all
    assert pipeline._sheet_review(name, 1)["changes"] == [review["changes"][1]]
    assert len(pipeline.next_changes(name)["items"]) == 2  # the page still lists every item


def test_health_probes_claudein_with_a_fake(monkeypatch):
    async def up(app=None):
        return {"version": "1.2"}
    asyncio.run(studio_state.probe_claudein(up))
    h = studio_state.health()
    assert h["claudein"] == {"ok": True, "text": "ClaudeIn 1.2 · ready"} and set(h) == {"blender", "claudein",
                                                                                       "spend", "version"}

    async def down(app=None):
        raise ConnectionError("refused")
    asyncio.run(studio_state.probe_claudein(down))
    assert studio_state.health()["claudein"]["ok"] is False


def test_colour_codes_become_names():
    assert name_hex("wears #1f3a8a, should be #c0392b") == "wears dark blue, should be red"
    assert name_hex("no colour here") == "no colour here"


def test_two_codes_with_one_name_are_told_apart():
    assert name_hex("to #4A1E12 instead of #3B2416") == "to dark brown instead of less red dark brown"


def test_a_sheet_models_next_list_has_every_change_and_others_flag_dropped_ones():
    import json
    name = scored("plain bench", review={"score": 55.0, "summary": "", "scores": {},
                                         "changes": [{"target": "details", "parameter": "legs", "change": "turn them"}]})
    plan = pipeline.version_dir(name, 1) / "plan.json"
    plan.write_text(json.dumps({"kind": "sheet", "path": "furniture"}), encoding="utf-8")
    assert [i["text"] for i in pipeline.next_changes(name)["items"]] == ["legs: turn them"]
    assert studio_state.versions(name)[0]["plain"]["fixable"][0]["sent"] is True
    plan.write_text(json.dumps({"parts": [{"name": "seat"}]}), encoding="utf-8")  # a parts build has no "details" part
    assert studio_state.versions(name)[0]["plain"]["fixable"][0]["sent"] is False
