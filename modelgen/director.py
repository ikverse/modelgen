"""One chat turn with the director, and the director's report when a build finishes.

The director is the only agent that talks with the person. Its tools start a build, send a change
request to the current model, or look at how the current model is going.
"""

from . import config, db, pipeline, runner, talk, uploads
from .tools import agent_tools as at
from .tools import blender

HISTORY = 14
FALLBACK = ("Sorry, I could not reach Claude just now ({error}). Check that ClaudeIn is running on this PC "
            "(its icon is in the hidden icons by the clock), then send your message again.")


def current_project(name=None):
    if name:
        proj = db.get_project(name)
        if proj:
            return proj
    # the newest of the person's own models: one another program asked for (the /v1 API) is never
    # picked on its own, so a message in the chat cannot change it by accident
    own = next((p for p in db.list_projects() if not db.project_client(p["name"])), None)
    return db.get_project(own["name"]) if own else None


def project_summary(name):
    proj = db.get_project(name)
    if not proj:
        return {"project": None}
    versions = db.versions(name)
    done = [v for v in versions if v["status"] == "done"]
    latest = done[-1] if done else None
    return {
        "project": name,
        "title": proj["title"],
        "status": proj["status"],
        "building_now": pipeline.is_running(name),
        "versions": len(versions),
        "accepted_version": proj["accepted_version"],
        "latest": None if not latest else {
            "version": latest["number"], "score": latest["score"], "passed": latest["passed"],
            "summary": (latest["review"] or {}).get("summary"),
            "top_changes": (latest["review"] or {}).get("changes", [])[:3],
        },
        "recent": [e["data"].get("text") for e in db.events(name, limit=60) if e["kind"] == "phase"][-3:],
    }


def thread_of(project=None, draft=None):
    """The conversation a chat turn belongs to: a draft's ("draft:<id>"), a model's, or None (no model
    named: the conversation of a caller from before conversations were kept per model)."""
    if draft:
        return draft if str(draft).startswith(db.DRAFT) else f"{db.DRAFT}{draft}"
    return project if project and db.get_project(project) else None


def _line(m):
    meta = m.get("meta") or {}
    if m["role"] == "user":
        who = "Person"
    elif m["role"] == "agent":
        who = talk.CAST.get(talk.role_of(meta.get("agent") or "") or "", "A team member")
    else:
        who = "You"
    n = len(meta.get("attachments") or [])
    text = f"{who}: {m['text']}" + (f" [attached {n} image{'s' if n != 1 else ''}]" if n else "")
    if meta.get("part"):
        text += f" [about the part {meta['part'].get('name')} of v{meta['part'].get('version')}]"
    for card in meta.get("cards") or []:
        if card.get("type") == "question":
            text += f" [asked with buttons: {' / '.join(card.get('options') or [])}]"
        elif card.get("type") == "brief":
            text += f" [brief card: {card.get('title')}: {card.get('request')}]"
        elif card.get("type") == "queued":
            text += " [queued for when the build ends]"
    return text


def _history(thread=db.ALL):
    """The last lines of one conversation (thread: a model's name, "draft:<id>", or None)."""
    return "\n".join(_line(m) for m in db.messages(HISTORY, project=thread))


def version_card(project, number):
    """What the chat shows as a card for a finished version: title, score, cost, thumbnail."""
    proj = db.get_project(project)
    v = db.get_version(project, number) if proj else None
    if not v:
        return None
    turn = pipeline.version_dir(project, number) / "renders" / "sheet_turntable.jpg"
    score = f"{v['score'] / 10:.1f} / 10" if v.get("score") is not None else "not scored"
    changes = len((v.get("review") or {}).get("changes") or [])
    cost = db.spend_where(project, version=number)
    return {"project": project, "number": number, "title": f"{proj['title']} v{number}",
            "meta": f"{score} · {changes} change{'s' if changes != 1 else ''} · ${cost:.2f}",
            "thumb": f"/files/{project}/v{number}/renders/sheet_turntable.jpg" if turn.is_file() else None}


def report_cards(project, number):
    """The cards a finished version's message carries: the version, then what the next version would
    ask for (tick boxes and Build) when there is something."""
    v = db.get_version(project, number) if number else None
    if not v:
        return []
    from . import studio_state
    cards = [{"type": "version", "version": number,
              "score": round(v["score"] / 10, 1) if v.get("score") is not None else None,
              "passed": bool(v.get("passed")), "picture": studio_state._thumb(project, number)}]
    nxt = pipeline.next_changes(project)
    if nxt and nxt.get("items") and not v.get("passed"):
        cards.append({"type": "plan", "version": db.highest_version_number(project) + 1,
                      "items": [{"i": i, "short": it["short"], "target": it["target"], "auto": it["auto"]}
                                for i, it in enumerate(nxt["items"])]})
    return cards


def report_meta(project, number, card=None):
    """A build report's meta: the version it talks about, its cards, and the older card shape."""
    meta = {"version": number, "cards": report_cards(project, number)}
    if card:
        meta["card"] = card
    return meta


async def report(project, outcome):
    """Tell the person how a build ended, in the language they have been using."""
    # The report is written while the build task is still finishing, so is_running() still says
    # yes; the build is over by now, and the summary must say so.
    status = {**project_summary(project), "building_now": False}
    if outcome.get("error") == "blender_missing":
        facts = {"result": "could not start", "reason": f"Blender is not installed on this PC. The install command "
                                                        f"is: {config.INSTALL_HINT}"}
    elif outcome.get("error") == "stopped":
        facts = {"result": "the person stopped the build at a spending limit", "detail": outcome.get("reason"),
                 "status": status}
    elif outcome.get("error") == "cancelled":
        facts = {"result": "the person stopped the build themselves; confirm it is stopped in one sentence, "
                           "and that what was built so far is kept", "status": status}
    else:
        facts = {"result": outcome, "status": status}
    prompt = (f"A build has finished. Report it to the person now, in the language of their latest message.\n\n"
              f"## The result\n{at.dumps(facts)}\n\n## The conversation so far\n{_history(project)}")
    res = await runner.run_agent("director", prompt, [], project=project, doing="reporting the result")
    text = res.text if res.ok and res.text else (
        f"The build of {project} finished: {outcome.get('error') or ('not reviewed' if outcome.get('score') is None else 'score ' + str(outcome.get('score')))}.")
    card = version_card(project, outcome["version"]) if outcome.get("version") else None
    return db.add_message("assistant", text, project,
                          meta=report_meta(project, outcome["version"], card) if outcome.get("version") else None)


def _pending(thread=None):
    """Attachments and page options the person sent in this conversation for the model it will start.
    A draft's are all of its own; in the conversation with no model (thread None), those since the
    last model was started."""
    if thread is None:
        latest = db.list_projects()
        msgs = db.messages_since(latest[0]["created"] if latest else "0000", project=None)
    else:
        msgs = db.messages(1000, project=thread)
    refs, options = [], {}
    for m in msgs:
        if m["role"] != "user":
            continue
        refs += [a for a in (m["meta"].get("attachments") or []) if uploads.path(a)]
        options.update({k: v for k, v in (m["meta"].get("options") or {}).items() if v})
    return list(dict.fromkeys(refs)), options


MAX_DRAFT_QUESTIONS = 2


def _cards_of(thread, kind):
    return [(m, c) for m in db.messages(1000, project=thread) if m["role"] == "assistant"
            for c in (m.get("meta") or {}).get("cards") or [] if c.get("type") == kind]


def _mark_answered(thread, text):
    """The person's next message in a draft answers the director's open question card."""
    for m, card in reversed(_cards_of(thread, "question")):
        if card.get("answered") is None:
            meta = dict(m["meta"])
            meta["cards"] = [{**c, "answered": text} if c is card else c for c in meta.get("cards") or []]
            db.update_message_meta(m["id"], meta)
        break


def last_brief(draft):
    """The newest brief card of a draft conversation, or None."""
    found = _cards_of(f"{db.DRAFT}{draft}", "brief")
    return found[-1][1] if found else None


def _draft_tools(thread, draft, cards, refs, pending_options):
    """A draft's tools: ask a question with buttons (at most two in the whole draft) and post the
    brief card. Nothing is created or built: the person presses Start building on the card."""
    asked = len(_cards_of(thread, "question"))

    def ask_question(args):
        nonlocal asked
        if asked >= MAX_DRAFT_QUESTIONS:
            return {"ok": False, "error": "you already asked two questions; post the brief now with your defaults"}
        options = [str(o).strip() for o in args.get("options") or [] if str(o).strip()][:4]
        if not options:
            return {"ok": False, "error": "give two to four short answer buttons"}
        asked += 1
        cards.append({"type": "question", "qid": f"{draft}-q{asked}", "options": options, "answered": None})
        return {"ok": True, "note": "the buttons show under your reply; write the question itself as your reply"}

    def post_brief(args):
        title, request = str(args.get("title") or "").strip(), str(args.get("request") or "").strip()
        if not title or not request:
            return {"ok": False, "error": "give a title and the full request"}
        detail = args.get("detail") if args.get("detail") in ("low", "game", "high") else pending_options.get("detail")
        card = {"type": "brief", "draft": draft, "title": title, "request": request,
                "kind": str(args.get("kind") or "").strip() or None,
                "size": args.get("size") or pending_options.get("size"), "detail": detail,
                "budget": args.get("budget_usd") or pending_options.get("budget_usd"),
                "references": len(refs)}
        cards.append(card)
        return {"ok": True, "note": "the brief card with a Start building button shows under your reply; nothing "
                                    "is built until the person presses it"}

    schema = {"type": "object", "properties": {
        "question": {"type": "string"}, "options": {"type": "array", "items": {"type": "string"}}},
        "required": ["options"]}
    brief_schema = {"type": "object", "properties": {
        "title": {"type": "string"}, "request": {"type": "string"}, "kind": {"type": "string"},
        "size": {"type": "object"}, "detail": {"type": "string", "enum": ["low", "game", "high"]},
        "budget_usd": {"type": "number"}}, "required": ["title", "request"]}
    return [
        runner.AgentTool("ask_question", "Ask the person one short question with two to four answer buttons "
                         "(options, each a few words). At most two questions in the whole conversation. Write the "
                         "question itself as your reply.", schema, ask_question),
        runner.AgentTool("post_brief", "Post the brief card for the new model: title (two to four English words), "
                         "request (the full English request with everything the person said and your defaults), "
                         "kind (one or two words: chair, car, character...), and size, detail (low, game or high) "
                         "and budget_usd when the person gave them. The person starts the build from the card.",
                         brief_schema, post_brief),
    ] + (at.reference_tools(paths=[uploads.path(r) for r in refs]) if refs else [])


def _next_version_number(project):
    building = any(v["status"] == "building" for v in db.versions(project))
    return db.highest_version_number(project) + (1 if building else 2)


async def chat_turn(text, project=None, query_fn=None, attachments=None, options=None, draft=None, part=None,
                    version=None):
    """Store the person's message, run the director, store and return its reply.

    project: the model this conversation is about (the director reads only its messages). draft: a
    new-model conversation instead ("draft:<id>"): the director asks at most two questions and posts
    a brief card, and never builds. Neither: the conversation with no model, where the director may
    start one (the way callers from before conversations per model work).
    attachments: upload ids of reference images sent with the message. options: what the person set
    on the New model screen (size, budget_usd); both go to the next model the director starts.
    part: {name, version} when the message is about one part ("Ask about this"); version: the version
    the person was looking at.
    The reply carries "queued": True when a change was queued because the model is building."""
    thread = thread_of(project, draft)
    proj = db.get_project(thread) if thread and not draft else None
    state = {"project": proj["name"] if proj else None, "queued": False}
    meta = {}
    if attachments:
        meta["attachments"] = [a for a in attachments if uploads.path(a)]
    if options:
        meta["options"] = {k: v for k, v in options.items() if k in ("size", "budget_usd", "target", "detail") and v}
    if isinstance(part, dict) and part.get("name"):
        meta["part"] = {"name": str(part["name"])[:120], "version": part.get("version")}
    if version:
        meta["version"] = version
    turn_started = db.now()
    if draft:
        _mark_answered(thread, text)
    db.add_message("user", text, thread, meta=meta or None)
    refs, pending_options = _pending(thread)
    cards = []

    def start_build(args):
        if not blender.available():
            return {"ok": False, "error": f"Blender is not installed on this PC, so nothing can be built yet. "
                                          f"Tell the person to install it with: {config.INSTALL_HINT}"}
        created = db.create_project(args["title"], args["request"],
                                    options={"references": refs, **pending_options})
        # The message that started this model, and what this chat turn costs, belong to it, not
        # to the model that was open before.
        db.move_chat_turn(state["project"], created["name"], turn_started)
        state["project"] = created["name"]
        db.add_event("project_created", project=created["name"], data={"title": created["title"]})
        pipeline.start(created["name"], request=args["request"], on_done=report)
        return {"ok": True, "project": created["name"]}

    def request_changes(args):
        name = state["project"]
        if not name:
            return {"ok": False, "error": "there is no model yet; start one with start_build"}
        if not blender.available():
            return {"ok": False, "error": f"Blender is not installed ({config.INSTALL_HINT})"}
        if pipeline.is_running(name):
            item = pipeline.queue(name, args["changes"])
            state["queued"] = True
            cards.append({"type": "queued", "version": _next_version_number(name), "text": item["text"]})
            return {"ok": True, "queued": True, "note": "the team is still building; this change is queued and "
                                                        "starts by itself when the current build finishes"}
        try:
            pipeline.start(name, changes=args["changes"], on_done=report)
        except pipeline.Busy:
            item = pipeline.queue(name, args["changes"])
            state["queued"] = True
            cards.append({"type": "queued", "version": _next_version_number(name), "text": item["text"]})
            return {"ok": True, "queued": True, "note": "queued; it starts when the current build finishes"}
        db.add_event("change_requested", project=name, data={"text": args["changes"]})
        return {"ok": True, "project": name}

    def stop_build(args):
        name = state["project"]
        if not name or not pipeline.stop(name):
            return {"ok": False, "error": "nothing is being built right now"}
        return {"ok": True, "project": name, "note": "stopped; a short report follows on its own, so just confirm"}

    def status(args):
        out = project_summary(state["project"]) if state["project"] else {"project": None}
        if state["project"]:
            out["queued_changes"] = [i["text"] for i in db.queue(state["project"])]
        return out

    def review_again(args):
        name = state["project"]
        if not name:
            return {"ok": False, "error": "there is no model yet"}
        try:
            number = int(args.get("version") or 0)
        except (TypeError, ValueError):
            number = 0
        v = db.get_version(name, number) if number else None
        if not v or v["status"] != "done":
            return {"ok": False, "error": f"there is no finished v{number} to review"}
        try:
            pipeline.start(name, on_done=report, review=number)
        except pipeline.Busy:
            return {"ok": False, "busy": True, "error": "the team is still working on this model; ask again when "
                                                        "it finishes"}
        return {"ok": True, "project": name, "note": f"the critic is reviewing v{number} again; a report follows"}

    def team_member(args):
        return talk.work_summary(args.get("name", ""), state["project"])

    extra = ""
    if refs:
        extra += (f"\n\n## Reference images\nThe person attached {len(refs)} reference image(s) for the next model. "
                  "Look at them with view_reference.")
    # what it is built for and its detail only fill the Export tab: the build never sees them
    shown = {k: v for k, v in pending_options.items() if k not in ("target", "detail")}
    if shown and not proj:
        extra += f"\n\n## Set on the page for the next model\n{at.dumps(shown)}"
    if meta.get("part"):
        extra += (f"\n\n## The person is pointing at a part\n{meta['part']['name']} of v{meta['part']['version']}: "
                  "their message is about it.")
    if draft:
        asked = len(_cards_of(thread, "question"))
        prompt = (f"## A new model (draft)\nThis conversation has no model yet: the person is describing a new one. "
                  f"Ask at most {MAX_DRAFT_QUESTIONS} short questions in the whole conversation, each with "
                  f"ask_question and two to four answer buttons (asked so far: {asked}); then call post_brief. "
                  "Never start a build: the person presses Start building on the brief card."
                  f"\n\n## The conversation so far (the last line is new)\n{_history(thread)}"
                  f"{extra}\n\nReply to the person's latest message.")
        tools = _draft_tools(thread, draft, cards, refs, pending_options)
    else:
        current = at.dumps(status({})) if state["project"] else "none yet"
        prompt = (f"## The current model\n{current}\n\n## The conversation so far (the last line is new)\n"
                  f"{_history(thread)}{extra}\n\nReply to the person's latest message.")
        tools = at.director_tools(start_build, request_changes, status, team_member,
                                  [uploads.path(r) for r in refs], stop_build=stop_build,
                                  review_again=review_again)
    res = await runner.run_agent("director", prompt, tools, project=state["project"], doing="chatting",
                                 query_fn=query_fn)
    reply = res.text if res.ok and res.text.strip() else FALLBACK.format(error=res.error or "no reply")
    msg = db.add_message("assistant", reply, thread if draft else state["project"], meta={"cards": cards} if cards else None)
    return {**msg, "queued": state["queued"]}
