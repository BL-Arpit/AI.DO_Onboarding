"""Keep database transactions short and enforce a single active turn per private thread."""

import telemetry as obs


import json, logging
from sqlalchemy import select
from fastapi import HTTPException
from database import (
    decode,
    files,
    messages,
    now,
    one,
    require,
    reviews,
    rows,
    scoped,
    threads,
    uid,
)
from auth import actor, public, throttle
from history import recent
from tools import call, catalog, providers, Repository
from invitations import invitation
from company_tables import direct_read
from context_builder import EMPLOYEE_LIST
from pipeline import Turn, run
from fastapi import APIRouter, Request
from sqlalchemy.exc import IntegrityError

router = APIRouter()


def scoped_thread(c, a, key):
    t = one(c, select(threads).where(scoped(threads, a), threads.c.id == key))
    require(t, "Conversation unavailable.", 404)
    return t


@router.post("/api/conversations")
@router.get("/api/conversation-home")
@obs.traced("chat.home")
def home(req: Request):
    with req.app.state.db.engine.begin() as c:
        a = actor(req, c)
        t = one(
            c,
            select(threads)
            .where(scoped(threads, a))
            .order_by(threads.c.created.desc(), threads.c.id)
            .limit(1),
        )
        if t and req.method == "GET":
            return {"id": t.id}
        throttle("threads" + a["id"], 10)
        key = uid()
        c.execute(threads.insert().values(id=key, actor=a["id"], tenant=a["tenant"]))
        if not t:
            for m in recent(req.app.state.db, c, a):
                if m.get("role") in ("user", "assistant"):
                    append(c, a, key, m["role"], str(m.get("content", ""))[:6000])
        return dict(id=key, messages=[])


def page(c, a, key, cursor=None, internal=False):
    scoped_thread(c, a, key)
    q = select(messages).where(scoped(messages, a), messages.c.thread == key)
    if cursor:
        q = q.where(messages.c.seq < cursor)
    records = rows(c, q.order_by(messages.c.seq.desc()).limit(41))
    data = []
    decoded = [(r, decode(r["payload"])) for r in reversed(records[:40])]
    keys = {
        card["token"]
        for _, m in decoded
        for card in m.get("data", [])
        if card.get("type") == "action_proposal"
    }
    decisions = (
        {
            r["id"]: r
            for r in rows(
                c, select(reviews).where(scoped(reviews, a), reviews.c.id.in_(keys))
            )
        }
        if keys
        else {}
    )
    for r, m in decoded:
        if not internal:
            m.pop("invite_state", None)
        cards = m.get("data", [])
        for card in cards:
            if card.get("type") == "action_proposal":
                review = decisions.get(card["token"])
                status = review["status"] if review else "expired"
                if status == "pending" and review["expires"] <= now():
                    status = "expired"
                if status != "pending":
                    invite = card.get("invite")
                    card.clear()
                    if invite:
                        card["invite"] = invite
                    card.update(type="action_result", status=status)
                    if status == "completed" and review:
                        artifact = decode(review["payload"]).get("artifact")
                        if artifact:
                            card["artifact"] = artifact
        data.append(dict(id=str(r["seq"]), role=r["role"], **m))
    return dict(
        id=key,
        messages=data,
        has_more=len(records) > 40,
        next_cursor=data[0]["id"] if len(records) > 40 else None,
    )


@router.get("/api/conversations/{key}")
@obs.traced("chat.history")
def conversation(req: Request, key: str, cursor: int | None = None):
    with req.app.state.db.engine.connect() as c:
        return page(c, actor(req, c), key, cursor)


def append(c, a, key, role, text, cards=None, **metadata):
    c.execute(
        messages.insert().values(
            actor=a["id"],
            tenant=a["tenant"],
            thread=key,
            role=role,
            payload=json.dumps(dict(text=text, data=cards or [], **metadata)),
        )
    )


@router.post("/api/conversations/{key}/turn")
@obs.traced("chat.turn")
def turn(req: Request, key: str, b: dict):
    db = req.app.state.db
    token = uid()
    text = b.get("text")
    require(
        isinstance(text, str) and 0 < len(text.strip()) <= 6000,
        "Provide a message of up to 6,000 characters.",
        422,
    )
    with db.engine.begin() as c:
        a = actor(req, c)
        throttle("chat" + a["id"], 30)
        require(
            c.execute(
                threads.update()
                .where(threads.c.id == key, scoped(threads, a), threads.c.lease < now())
                .values(lease=now() + 630, run=token)
            ).rowcount
            == 1,
            "Another message is processing.",
            409,
        )
        history = page(c, a, key, internal=True)["messages"]
        repo = Repository(db, c, a)
        direct = None
        if not b.get("action") and not b.get("sheet_id"):
            if EMPLOYEE_LIST.fullmatch(" ".join(text.lower().split()).rstrip("?.!")):
                repo.query("employees", limit=1)
                direct = ("Employee directory", [{"type": "employee_panel"}], {})
            else:
                direct = direct_read(repo, text)
        if direct is None:
            direct = invitation(repo, text, b.get("action"), history[-1] if history else {})
        if direct:
            answer, cards, state = direct
            append(c, a, key, "user", text)
            append(c, a, key, "assistant", answer, cards, invite_state=state)
            c.execute(
                threads.update()
                .where(threads.c.id == key, threads.c.run == token)
                .values(lease=0, run=None)
            )
            response = page(c, a, key)
            if any(card.get("type") == "employee_panel" for card in cards):
                response["open_sheet"] = "employees"
            return response
        options = providers()
        selected = b.get("provider") or options["default"]
        require(
            selected in [x["id"] for x in options["options"]],
            "Configure the selected model provider.",
            503,
        )
        schema = catalog(repo)
        context = dict(
            user=public(a),
            role=a["role"],
            company=schema["company"],
            collections=schema["entities"],
            service_tables=schema.get("service_tables",{}),
            operation_ids=[item["id"] for item in schema["operations"]],
            uploads=rows(
                c,
                select(files.c.id, files.c.filename)
                .where(scoped(files, a))
                .order_by(files.c.created.desc())
                .limit(5),
            ),
            pending=[
                dict(id=r["id"], operation=decode(r["payload"])["name"])
                for r in rows(
                    c,
                    select(reviews).where(
                        scoped(reviews, a),
                        reviews.c.status == "pending",
                        reviews.c.expires > now(),
                    ),
                )
            ],
        )

        previous = next(
            (
                card
                for m in reversed(history)
                for card in m.get("data", [])
                if card.get("type") in ("sheet", "employee_panel")
            ),
            None,
        )
        if previous:
            context["last_panel"] = previous["type"]
        active = b.get("sheet_id")
        if active:
            f = Repository(db, c, a).blob(active)
            require(f.mime == "application/vnd.ms-excel", "Invalid sheet.", 422)
            table = json.loads(f.text)
            context["active_sheet"] = {
                "id": active,
                "filename": f.filename,
                "rows": len(table),
                "columns": list(table[0])[:30] if table else [],
            }
            context["uploads"] = [{"id": active, "filename": f.filename}]
            if b.get("review_sheet") is True:
                from sheets import summary

                context = {"sheet_review": summary(table, schema["fields"])}
                history = []

    def dispatch(name, args):
        try:
            with db.engine.begin() as c:
                current = actor(req, c)
                require(scoped_thread(c, current, key).run == token)
                if active and name == "read_file":
                    require(args.get("id") == active, "Read the active revision only.")
                if active and name in ("propose_operation", "propose_plan"):

                    def verify(value):
                        if isinstance(value, dict):
                            if "blob_id" in value:
                                require(
                                    value["blob_id"] == active,
                                    "Use the active revision.",
                                )
                            for item in value.values():
                                verify(item)
                        elif isinstance(value, list):
                            for item in value:
                                verify(item)

                    verify(args)
                if name == "reopen_panel":
                    if not previous:
                        return {"error": "No previous table in this conversation."}
                    if previous["type"] == "employee_panel":
                        return call(db, c, current, "open_employee_table", {})
                    Repository(db, c, current).blob(previous["id"])
                    return {"panel": "workbook", "ui": previous}
                return call(db, c, current, name, args)
        except HTTPException as e:
            return {"error": e.detail}
        except IntegrityError:
            return {"error": "A conflicting record already exists."}

    try:
        prior = [
            dict(
                role=m["role"],
                content=m["text"]
                + " "
                + " ".join(i.get("status", "") for i in m["data"]),
            )
            for m in history[-12:]
        ]
        try:
            result = run(
                Turn(
                    request=text,
                    provider=selected,
                    history=prior,
                    context=context,
                    action=(
                        b.get("action") if isinstance(b.get("action"), str) else None
                    ),
                ),
                dispatch,
                getattr(req.app.state, "transport", None),
            )
        except (ValueError, KeyError, IndexError, TypeError, AttributeError):
            logging.exception("Chat turn failed")
            result = {
                "answer": "Model response or settings invalid. Check pending approvals before retrying.",
                "cards": [],
            }
        with db.engine.begin() as c:
            actor(req, c)
            require(scoped_thread(c, a, key).run == token)
            shown = text
            if text.startswith("Please review the file I uploaded: "):
                try:
                    file_id = json.loads(text.split(": ", 1)[1])["id"]
                    shown = "Attached " + Repository(db, c, a).blob(file_id).filename
                except (KeyError, TypeError, ValueError):
                    obs.annotate(invalid_upload_message=True)
            append(c, a, key, "user", shown)
            cards = result.get("cards", [])
            append(c, a, key, "assistant", result["answer"], cards)
            response = page(c, a, key)
            for card in cards:
                if card.get("type") in ("employee_panel", "sheet"):
                    response["open_sheet"] = card.get("id", "employees")
            return response
    finally:
        with db.engine.begin() as c:
            c.execute(
                threads.update()
                .where(threads.c.id == key, threads.c.run == token)
                .values(lease=0, run=None)
            )
