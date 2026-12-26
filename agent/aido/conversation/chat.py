"""Keep database transactions short and enforce a single active turn per private thread."""

from aido.observability import telemetry as obs


import json, logging
from sqlalchemy import select
from fastapi import HTTPException
from aido.storage.database import (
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
from aido.identity.auth import actor, public, throttle
from aido.conversation.history import recent
from aido.intelligence.tools import call, catalog, providers, Repository
from aido.identity.invitations import invitation
from aido.company.company_tables import direct_read
from aido.intelligence.context_builder import direct_intent
from aido.intelligence.pipeline import MAX_MESSAGE_LENGTH, Turn, run
from pydantic import BaseModel, Field
from collections import OrderedDict
from typing import Literal
from threading import Lock
from time import monotonic
from fastapi import APIRouter, Request
from sqlalchemy.exc import IntegrityError

router = APIRouter(tags=["Conversations"])
PAGE_SIZE = 40
HISTORY_LIMIT = PAGE_SIZE + 1
LEASE_SECONDS = 630
TURN_LIMIT = 30
MODEL_HISTORY = 12
UPLOAD_PREFIX = "Please review the file I uploaded: "


class MessageRequest(BaseModel):
    """Public input contract shared with the chat composer."""

    text: str = Field(min_length=1, max_length=MAX_MESSAGE_LENGTH, examples=["Who am I?"])
    action: str | None = None
    provider: str | None = None
    sheet_id: str | None = None
    review_sheet: bool = False


class HistoryCache:
    """Process-local LRU of serialized, committed messages. Never cache authorization."""

    def __init__(self, capacity=16, ttl=120, max_bytes=32768):
        """Initialize the per-process page limit, expiry, byte budget and cache lock."""
        self.capacity, self.ttl, self.max_bytes = capacity, ttl, max_bytes
        self.entries = OrderedDict()
        self.lock = Lock()

    def get(self, key):
        """Return a private thread snapshot until expiry."""
        with self.lock:
            item = self.entries.pop(key, None)
            if item and item[0] > monotonic():
                self.entries[key] = item
                return item[1]
        return ()

    def put(self, key, records):
        """Skip oversized pages, approvals, invitation state and structured records."""
        with self.lock:
            self.entries.pop(key, None)
            if not records or sum(len(row.payload.encode("utf-8")) for row in records) > self.max_bytes:
                return
            for row in records:
                payload = decode(row.payload)
                if payload.get("invite_state") or any(
                    card.get("type") not in ("employee_panel", "sheet")
                    for card in payload.get("data", [])
                ):
                    return
            self.entries[key] = (monotonic() + self.ttl, tuple(records))
            while len(self.entries) > self.capacity:
                self.entries.popitem(last=False)

    def discard(self, user):
        """Evict this principal's entries on logout."""
        with self.lock:
            for key in list(self.entries):
                if key[:2] == (user["tenant"], user["id"]):
                    del self.entries[key]


def scoped_thread(connection, user, key, *, for_update=False):
    """Require membership, optionally locking the thread while attaching a file."""
    query = select(threads).where(scoped(threads, user), threads.c.id == key)
    thread = one(connection, query.with_for_update() if for_update else query)
    require(thread, "Conversation unavailable.", 404)
    return thread


def resolve_thread(req, connection, user, *, new=False):
    """Reuse the latest private thread or create one and import history on first use."""
    thread = one(
        connection,
        select(threads)
        .where(scoped(threads, user))
        .order_by(threads.c.created.desc(), threads.c.id)
        .limit(1),
    )
    if thread and not new:
        return thread.id
    throttle("threads" + user["id"], 10)
    key = uid()
    connection.execute(threads.insert().values(id=key, actor=user["id"], tenant=user["tenant"]))
    if not thread:
        for message in recent(req.app.state.db, connection, user):
            if message.get("role") in ("user", "assistant"):
                append(
                    connection,
                    user,
                    key,
                    message["role"],
                    str(message.get("content", ""))[:MAX_MESSAGE_LENGTH],
                )
    return key


class ConversationRepository:
    """Use the caller's transaction. Scope every query to the authenticated thread."""

    def __init__(self, connection, user, key, cache):
        """Bind message access to the current transaction, tenant, actor and thread."""
        self.connection, self.user, self.key = connection, user, key
        self.cache = cache
        self.scope = (user["tenant"], user["id"], key)

    def read(self, cursor=None):
        """Read only the new suffix of an append-only thread, checking its anchor."""
        query = (
            select(messages.c.seq, messages.c.role, messages.c.payload)
            .where(scoped(messages, self.user), messages.c.thread == self.key)
            .order_by(messages.c.seq.desc())
            .limit(HISTORY_LIMIT)
        )
        if cursor is not None:
            return self.connection.execute(query.where(messages.c.seq < cursor)).all()
        cached = self.cache.get(self.scope)
        if cached:
            delta = self.connection.execute(query.where(messages.c.seq >= cached[0].seq)).all()
            if delta and delta[-1] == cached[0]:
                return (delta[:-1] + list(cached))[:HISTORY_LIMIT]
        return self.connection.execute(query).all()

    def save_pair(self, text, answer, cards, metadata):
        """Insert both messages atomically and return newest first."""

        def row(role, payload):
            """Serialize one speaker and payload for the paired message insert."""
            return dict(
                actor=self.user["id"],
                tenant=self.user["tenant"],
                thread=self.key,
                role=role,
                payload=json.dumps(payload),
            )

        statement = (
            messages.insert()
            .values(
                [
                    row("user", dict(text=text, data=[])),
                    row("assistant", dict(text=answer, data=cards, **metadata)),
                ]
            )
            .returning(messages.c.seq, messages.c.role, messages.c.payload)
        )
        return sorted(self.connection.execute(statement), key=lambda row: row.seq, reverse=True)

    def render(self, records, *, internal=False):
        """Refresh approval states from the database. Never expose invitation state."""
        data = []
        decoded = [(row, decode(row.payload)) for row in reversed(records[:PAGE_SIZE])]
        keys = {
            card["token"]
            for _, message in decoded
            for card in message.get("data", [])
            if card.get("type") == "action_proposal"
        }
        decisions = (
            {
                row["id"]: row
                for row in rows(
                    self.connection,
                    select(reviews).where(scoped(reviews, self.user), reviews.c.id.in_(keys)),
                )
            }
            if keys
            else {}
        )
        for row, message in decoded:
            if not internal:
                message.pop("invite_state", None)
            cards = message.get("data", [])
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
            data.append(dict(id=str(row.seq), role=row.role, **message))
        return dict(
            id=self.key,
            messages=data,
            has_more=len(records) > PAGE_SIZE,
            next_cursor=data[0]["id"] if len(records) > PAGE_SIZE else None,
        )


@router.get("/api/chat")
@obs.traced("chat.history")
def conversation(req: Request, conversation_id: str | None = None, cursor: int | None = None) -> dict:
    """Load the current chat or an authorized page of a specific conversation."""
    with req.app.state.db.engine.begin() as connection:
        user = actor(req, connection)
        if conversation_id is None:
            conversation_id = resolve_thread(req, connection, user)
        else:
            scoped_thread(connection, user, conversation_id)
        repo = ConversationRepository(connection, user, conversation_id, req.app.state.conversation_cache)
        records = repo.read(cursor)
        if cursor is None:
            repo.cache.put(repo.scope, records)
        return repo.render(records)


def append(connection, user, key, role, text, cards=None, **metadata) -> None:
    """Attach a single upload or imported message to an authorized conversation."""
    connection.execute(
        messages.insert().values(
            actor=user["id"],
            tenant=user["tenant"],
            thread=key,
            role=role,
            payload=json.dumps(dict(text=text, data=cards or [], **metadata)),
        )
    )


class ConversationService:
    """One authenticated turn. Release the database before any network inference."""

    def __init__(self, request: Request, key: str, message: MessageRequest):
        """Capture the request and allocate a unique lease token for this turn."""
        self.request, self.key, self.message = request, key, message
        self.db = request.app.state.db
        self.cache = request.app.state.conversation_cache
        self.token = uid()

    def process(self) -> dict:
        """Commit direct requests in one transaction. Revalidate model replies."""
        with self.db.engine.begin() as connection:
            preload = {}
            self.user = actor(self.request, connection, preload=preload)
            throttle("chat" + self.user["id"], TURN_LIMIT)
            self.claim(connection)
            store = ConversationRepository(connection, self.user, self.key, self.cache)
            records = store.read()
            history = store.render(records, internal=True)["messages"]
            self.previous = next(
                (
                    card
                    for item in reversed(history)
                    for card in item["data"]
                    if card.get("type") in ("sheet", "employee_panel")
                ),
                None,
            )
            repo = Repository(self.db, connection, self.user, preload=preload)
            direct = self.direct(repo, history)
            if direct:
                answer, cards, state = direct
                response, records = self.finish(store, records, answer, cards, invite_state=state)
            else:
                turn = self.model_input(repo, history)
        if not direct:
            response, records = self.model_reply(turn)
        self.cache.put(store.scope, records)
        return response

    def claim(self, connection) -> None:
        """A scoped update authorizes the thread and locks out overlapping turns."""
        timestamp = now()
        changed = connection.execute(
            threads.update()
            .where(threads.c.id == self.key, scoped(threads, self.user), threads.c.lease < timestamp)
            .values(lease=timestamp + LEASE_SECONDS, run=self.token)
        )
        require(changed.rowcount == 1, "Another message is processing.", 409)

    def release(self, connection) -> int:
        """Only this turn may release its lease."""
        return connection.execute(
            threads.update()
            .where(threads.c.id == self.key, scoped(threads, self.user), threads.c.run == self.token)
            .values(lease=0, run=None)
        ).rowcount

    def finish(self, store, records, answer, cards, **metadata):
        """Persist, release and construct the same paged response in one transaction."""
        require(self.release(store.connection) == 1, "Conversation changed.", 409)
        if records is None:
            # The release UPDATE holds the lock until commit, including concurrent uploads.
            records = store.read()
        shown = self.message.text
        if shown.startswith(UPLOAD_PREFIX):
            try:
                file_id = json.loads(shown[len(UPLOAD_PREFIX) :])["id"]
                shown = (
                    "Attached " + Repository(self.db, store.connection, self.user).blob(file_id).filename
                )
            except (KeyError, TypeError, ValueError):
                obs.annotate(invalid_upload_message=True)
        pair = store.save_pair(shown, answer, cards, metadata)
        records = (pair + records)[:HISTORY_LIMIT]
        result = store.render(records)
        for card in cards:
            if card.get("type") in ("employee_panel", "sheet"):
                result["open_sheet"] = card.get("id", "employees")
        return result, records

    def panel(self, repo, previous):
        """Check current access even when reusing a known panel reference."""
        if not previous:
            return {"error": "No previous table in this conversation."}
        if previous["type"] == "employee_panel":
            return call(self.db, repo.c, repo.a, "open_employee_table", {})
        repo.blob(previous["id"])
        return {"panel": "workbook", "ui": previous}

    def direct(self, repo, history):
        """Resolve explicit authenticated reads without sending private context to a model."""
        message = self.message
        if not message.action and not message.sheet_id:
            intent = direct_intent(message.text)
            if intent == "get_current_user":
                return (
                    f"Signed in as {self.user['name']} ({self.user['role'].replace('_', ' ')}).",
                    [],
                    {},
                )
            if intent in ("open_employee_table", "reopen_panel"):
                previous = self.previous if intent == "reopen_panel" else {"type": "employee_panel"}
                result = self.panel(repo, previous)
                if "error" in result:
                    return result["error"], [], {}
                return (
                    "Employee directory" if result["panel"] == "employees" else "Workbook preview",
                    [result["ui"]],
                    {},
                )
            result = direct_read(repo, message.text)
            if result:
                return result
        return invitation(repo, message.text, message.action, history[-1] if history else {})

    def model_input(self, repo, history) -> Turn:
        """Build model context only when deterministic handlers cannot answer."""
        options = providers()
        selected = self.message.provider or options["default"]
        require(
            selected in [x["id"] for x in options["options"]],
            "Configure the selected model provider.",
            503,
        )
        schema = catalog(repo, options=options)
        context = dict(
            user=public(self.user),
            role=self.user["role"],
            company=schema["company"],
            collections=schema["entities"],
            service_tables=schema.get("service_tables", {}),
            operation_ids=[item["id"] for item in schema["operations"]],
            uploads=rows(
                repo.c,
                select(files.c.id, files.c.filename)
                .where(scoped(files, self.user))
                .order_by(files.c.created.desc())
                .limit(5),
            ),
            pending=[
                dict(id=r["id"], operation=decode(r["payload"])["name"])
                for r in rows(
                    repo.c,
                    select(reviews).where(
                        scoped(reviews, self.user),
                        reviews.c.status == "pending",
                        reviews.c.expires > now(),
                    ),
                )
            ],
        )

        if self.previous:
            context["last_panel"] = self.previous["type"]
        active = self.message.sheet_id
        if active:
            f = repo.blob(active)
            require(f.mime == "application/vnd.ms-excel", "Invalid sheet.", 422)
            table = json.loads(f.text)
            context["active_sheet"] = {
                "id": active,
                "filename": f.filename,
                "rows": len(table),
                "columns": list(table[0])[:30] if table else [],
            }
            context["uploads"] = [{"id": active, "filename": f.filename}]
            if self.message.review_sheet:
                from aido.files.sheets import summary

                context = {"sheet_review": summary(table, schema["fields"])}
                history = []

        prior = [
            dict(
                role=m["role"],
                content=m["text"] + " " + " ".join(i.get("status", "") for i in m["data"]),
            )
            for m in history[-MODEL_HISTORY:]
        ]
        return Turn(
            request=self.message.text,
            provider=selected,
            history=prior,
            context=context,
            action=self.message.action,
        )

    def dispatch(self, name, args):
        """Recheck the session, lease and file scope at each tool boundary."""
        active = self.message.sheet_id
        try:
            with self.db.engine.begin() as connection:
                current = actor(self.request, connection)
                require(scoped_thread(connection, current, self.key).run == self.token)
                if active and name == "read_file":
                    require(args.get("id") == active, "Read the active revision only.")
                if active and name in ("propose_operation", "propose_plan"):

                    def verify(value):
                        """Reject nested proposal inputs that reference another workbook revision."""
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
                    return self.panel(Repository(self.db, connection, current), self.previous)
                return call(self.db, connection, current, name, args)
        except HTTPException as error:
            return {"error": error.detail}
        except IntegrityError:
            return {"error": "A conflicting record already exists."}

    def model_reply(self, turn):
        """Only failures need a dedicated cleanup transaction."""
        try:
            try:
                result = run(turn, self.dispatch, getattr(self.request.app.state, "transport", None))
            except (ValueError, KeyError, IndexError, TypeError, AttributeError):
                logging.exception("Chat turn failed")
                result = {
                    "answer": "Model response or settings invalid. Check pending approvals before retrying."
                }
            with self.db.engine.begin() as connection:
                current = actor(self.request, connection)
                require((current["tenant"], current["id"]) == (self.user["tenant"], self.user["id"]))
                store = ConversationRepository(connection, current, self.key, self.cache)
                # File uploads may have appended messages during inference.
                return self.finish(store, None, result["answer"], result.get("cards", []))
        except BaseException:
            with self.db.engine.begin() as connection:
                self.release(connection)
            raise


class NewChat(BaseModel, extra="forbid"):
    """Require an explicit command before starting a separate thread."""

    action: Literal["new"]


@router.post("/api/chat")
@obs.traced("chat.turn")
def turn(req: Request, message: NewChat | MessageRequest, conversation_id: str | None = None) -> dict:
    """Start a fresh conversation or send a message to the selected private thread."""
    if isinstance(message, NewChat):
        require(conversation_id is None, "Omit conversation_id for a new chat.", 422)
        with req.app.state.db.engine.begin() as connection:
            user = actor(req, connection)
            return dict(id=resolve_thread(req, connection, user, new=True), messages=[])
    require(conversation_id, "Select a conversation.", 422)
    require(message.text.strip(), "Enter a message.", 422)
    return ConversationService(req, conversation_id, message).process()
