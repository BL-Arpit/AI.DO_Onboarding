"""Keep database transactions short and enforce a single active turn per private thread."""

import telemetry as obs


import json
from sqlalchemy import select
from fastapi import HTTPException
from database import (
    decode,
    files,
    messages,
    now,
    one,
    records,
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
        t = one(c, select(threads).where(scoped(threads, a)))
        if t and req.method == "GET":
            return {"id": t.id}
        key = uid()
        c.execute(threads.insert().values(id=key, actor=a["id"], tenant=a["tenant"]))
        if not t:
            for m in recent(req.app.state.db, c, a):
                if m.get("role") in ("user", "assistant"):
                    append(c, a, key, m["role"], str(m.get("content", ""))[:6000])
        return dict(id=key, messages=[])


def page(c, a, key, cursor=None):
    scoped_thread(c, a, key)
    q = select(messages).where(scoped(messages, a), messages.c.thread == key)
    if cursor:
        q = q.where(messages.c.seq < cursor)
    records = rows(c, q.order_by(messages.c.seq.desc()).limit(41))
    data = []
    for r in reversed(records[:40]):
        m = decode(r["payload"])
        cards = m.get("data", [])
        for card in cards:
            if card.get("type") == "action_proposal":
                review = one(
                    c,
                    select(reviews).where(
                        scoped(reviews, a), reviews.c.id == card["token"]
                    ),
                )
                status = review.status if review else "expired"
                if status == "pending" and review.expires < now():
                    status = "expired"
                if status != "pending":
                    card.update(type="action_result", status=status)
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


def append(c, a, key, role, text, cards=None):
    c.execute(
        messages.insert().values(
            actor=a["id"],
            tenant=a["tenant"],
            thread=key,
            role=role,
            payload=json.dumps(dict(text=text, data=cards or [])),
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
        options = providers()
        selected = b.get("provider") or options["default"]
        require(
            selected in [x["id"] for x in options["options"]],
            "Configure the selected model provider.",
            503,
        )
        history = page(c, a, key)["messages"][-12:]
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
        schema = catalog(Repository(db, c, a))
        context = dict(
            user=public(a),
            role=a["role"],
            company=schema["company"],
            collections=schema["entities"],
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
            for m in history
        ]
        try:
            result = run(
                Turn(request=text, provider=selected, history=prior, context=context),
                dispatch,
                getattr(req.app.state, "transport", None),
            )
        except (ValueError, KeyError, IndexError, TypeError, AttributeError):
            result = {
                "answer": "Model response or settings invalid. Check pending approvals before retrying.",
                "cards": [],
            }
        with db.engine.begin() as c:
            actor(req, c)
            require(scoped_thread(c, a, key).run == token)
            append(c, a, key, "user", text)
            cards = result.get("cards", [])
            panel = {"type": "employee_panel"}
            append(
                c,
                a,
                key,
                "assistant",
                result["answer"],
                [x for x in cards if x != panel],
            )
            response = page(c, a, key)
            if panel in cards:
                response["open_sheet"] = "employees"
            return response
    finally:
        with db.engine.begin() as c:
            c.execute(
                threads.update()
                .where(threads.c.id == key, threads.c.run == token)
                .values(lease=0, run=None)
            )
