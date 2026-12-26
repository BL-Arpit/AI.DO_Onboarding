"""Execute trusted blueprint steps in a rollback preview or an atomic confirmed transaction."""

from aido.observability import telemetry as obs


from datetime import date
import json, copy
import time
from sqlalchemy import select
from fastapi import HTTPException
from aido.storage.database import (
    audit,
    decode,
    defaults,
    files,
    jobs,
    log,
    now,
    one,
    require,
    reviews,
    rules,
    scoped,
    settings,
    sha,
    uid,
)
from aido.identity.policy import grant, validate, checks, evaluate, bindings, path
from aido.storage.repository import Repository
from aido.identity.accounts import account, mail_ready
from aido.files.documents import offer_file


def permitted(repo, name):
    """Check the blueprint role and tenant policy before exposing or executing an operation."""
    spec = rules["operations"].get(name)
    if not spec:
        return False
    owner_hr = (
        repo.a["role"] == "owner"
        and name.startswith(("employee.", "onboarding.", "document."))
        and "hr_admin" in spec["roles"]
        and repo.cfg["access"].get("owner_hr")
    )
    if repo.a["role"] not in spec["roles"] and not owner_hr:
        return False
    if name == "configuration.publish_document":
        return False
    return name not in bindings or grant(
        repo.db,
        repo.c,
        repo.a,
        *bindings[name],
        owner=repo.a["id"],
        target_role="employee",
    )


SECONDS_PER_DAY = 86_400
MAX_IMPORT_ROWS = 100
MAX_PLAN_DEPTH = 2


class Plan(Repository):
    """Execute a validated operation in the caller's preview or commit transaction."""

    def __init__(self, *args):
        """Initialize the per-plan preview, deferred deliveries and generated artifact."""
        super().__init__(*args)
        self.deliveries = []
        self.preview = []
        self.artifact = None

    @obs.traced("operation")
    def apply(self, name: str, payload: dict, depth: int = 0):
        """Validate permissions and input before running blueprint steps."""
        require(depth <= MAX_PLAN_DEPTH and permitted(self, name), "Operation unavailable.")
        obs.annotate(operation=name if name in rules["operations"] else "unknown")
        spec = rules["operations"][name]
        validate(spec["schema"], payload)
        if name == "plan.execute":
            return self._sequence(payload, depth)
        if name in ("employee.create", "employee.update", "request.create"):
            values = payload.get("values", payload.get("changes", {})) or {}
            allowed = {f["key"] for f in self.cfg["fields"]} - set(rules["protected_fields"])
            require(
                isinstance(values, dict) and set(values) <= allowed,
                "Unknown or protected employee field.",
                422,
            )
            if name == "employee.create":
                for f in self.cfg["fields"]:
                    if f.get("required"):
                        require(values.get(f["key"]), f"Missing {f['key']}", 422)
            if values.get("department"):
                listed = self.cfg["company"].get("departments", "")
                if listed and listed.lower() != "none":
                    require(
                        values["department"] in [d.strip() for d in listed.split(",")],
                        "Use a department from company setup.",
                        422,
                    )
            if "email" in values:
                validate({"type": "string", "format": "email"}, values["email"])
        context = dict(
            actor=self.a,
            input=payload,
            steps={},
            config=self.cfg,
            now=int(time.time() * 1000),
            today=date.today().isoformat(),
        )
        target = evaluate(spec.get("target"), context)
        record = None
        if target:
            record = self.get(target["entity"], target["id"], name == "employee.restore")
            require(
                record["version"] == target["version"],
                "Record changed. Refresh and retry.",
                409,
            )
            if name in bindings:
                require(
                    grant(
                        self.db,
                        self.c,
                        self.a,
                        *bindings[name],
                        owner=record["owner"],
                        target_role="employee",
                    )
                )
        context.update(
            record=record,
            related=(
                self.related(record)
                if "related." in json.dumps(spec)
                or any(step["command"] == "record.transition" for step in spec["steps"])
                else {}
            ),
        )
        checks(spec, context)
        if name == "request.approve":
            require(
                set(record["changes"])
                <= {f["key"] for f in self.cfg["fields"]} - set(rules["protected_fields"])
            )
        before = copy.deepcopy(record or {})
        review = dict(
            action=spec["label"],
            input=payload,
            target=before.get("name") or before.get("employee_name") or before.get("id"),
        )
        self.preview.append(review)
        for raw in spec["steps"]:
            step = evaluate(raw, context)
            result = self.execute(step, context, depth)
            if raw.get("as"):
                context["steps"][raw["as"]] = result
        if record:
            review["changes"] = [
                {"field": k, "before": before.get(k), "after": v}
                for k, v in record.items()
                if k
                not in {
                    "version",
                    "verification",
                    "last_maker",
                    "owner",
                    "files",
                    "tasks",
                }
                and before.get(k) != v
                and isinstance(v, (str, int, bool, type(None)))
            ]
        if name == "employee.create":
            review["target"] = payload["values"].get("name")
        return {
            **(
                context["steps"].get("employee")
                or record
                or (result if isinstance(result, dict) else {})
            ),
            **context["steps"],
            "record": record,
        }

    def _sequence(self, payload, depth):
        """Resolve references only to completed earlier steps in this plan."""
        require(not depth)
        outputs = []

        def resolve(v):
            """Resolve nested references against earlier outputs and reject unavailable steps."""
            if isinstance(v, dict) and set(v) == {"from_step", "field"}:
                v = {"$ref": str(v["from_step"]) + "." + v["field"]}
            if isinstance(v, dict) and set(v) == {"$ref"}:
                n, _, field = v["$ref"].partition(".")
                require(n.isdigit() and int(n) < len(outputs), "Invalid reference.", 422)
                return path(outputs[int(n)], field)
            if isinstance(v, dict):
                return {k: resolve(value) for k, value in v.items()}
            if isinstance(v, list):
                return [resolve(i) for i in v]
            return v

        for step in payload["steps"]:
            outputs.append(self.apply(step["operation"], resolve(step["input"]), depth + 1))
        return outputs

    def import_google_staff(self, data):
        """Bind this HR review to the approved nine-person roster without storing emails in code."""
        require(permitted(self, "employee.create"))
        require(
            all(
                set(r) == {"name", "email", "access"}
                and r["access"] == "Google Workspace"
                and isinstance(r["email"], str)
                and isinstance(r["name"], str)
                for r in data
            ),
            "Invalid Google Workspace roster.",
            422,
        )
        staff = sorted((r["name"], r["email"].strip().lower()) for r in data)
        require(
            sha(json.dumps(staff)) == "edeefbb5f32146d6d528d13b44607e7c9e2d92c8210bd15a8a00c5e5330bd9a8",
            "Use the approved nine-person Google workbook without changes.",
            422,
        )
        self.preview[-1].update(
            action="Activate existing employees and send Google welcome links",
            input={"recipients": len(staff)},
        )
        for name, email in staff:
            invite = dict(
                command="account.invite",
                role="employee",
                name=name,
                email=email,
                google_only=True,
            )
            owner = account(self, invite, self.deliveries)["id"]
            self.save(
                dict(
                    entity="employees",
                    id=uid(),
                    owner=owner,
                    version=0,
                    name=name,
                    email=email,
                    phone="",
                    status="onboarded",
                    employment_status="active",
                    last_maker=self.a["id"],
                    verification={},
                )
            )
            self.preview.append(dict(action="Google Workspace", target=name, input={"email": email}))
        return len(staff)

    @obs.traced("operation.step")
    def execute(self, step: dict, context: dict, depth: int):
        """Dispatch only explicitly registered blueprint commands."""
        command = step["command"]
        obs.annotate(command=command)
        handler = self.COMMANDS.get(command)
        if handler is None:
            raise HTTPException(422, "Unsupported command.")
        return handler(self, step, context, depth)

    def _account_change(self, step, context, depth):
        """Apply a reviewed account change and collect deferred mail."""
        command = step["command"]
        if command == "account.update" and not step.get("changes"):
            return {}
        return account(self, step, self.deliveries)

    def _create_record(self, step, context, depth):
        """Create a versioned record and reject duplicate evidence."""
        obj = {
            **step["values"],
            "entity": step["entity"],
            "id": uid(),
            "owner": step.get("owner") or self.a["id"],
            "version": 0,
            "archived": False,
        }
        if obj["entity"] == "evidence":
            require(
                not self.query("evidence", {"sha": obj["sha"]}),
                "Document already attached.",
                409,
            )
        return self.save(obj)

    def _change_record(self, step, context, depth):
        """Apply allowed changes or validate a workflow transition."""
        command = step["command"]
        record = context["record"]
        if step.get("target"):
            record = self.get(step["entity"], step["target"])
        if command == "record.transition":
            workflow = rules["entities"][record["entity"]]["workflow"]
            event = workflow["events"][step["event"]]
            require(record[workflow["field"]] in event["from"], "Invalid workflow transition.", 409)
            checks(event, context)
            record[workflow["field"]] = event["to"]
        elif command == "record.patch":
            require(
                not {
                    "id",
                    "owner",
                    "entity",
                    "version",
                    "archived",
                    "tenant",
                    "role",
                    "password",
                }.intersection(step["values"])
            )
            record.update(step["values"])
        elif command in ("record.archive", "record.unarchive"):
            record["archived"] = command == "record.archive"
        else:
            raise HTTPException(422, "Unsupported record command.")
        return self.save(record)

    def _link_blob(self, step, context, depth):
        """Resolve an authorized attachment and verify its text if required."""
        attachment = self.blob(step["id"])
        require(
            not step.get("require_text") or attachment.text.strip(),
            "Document has no readable text.",
            422,
        )
        return {"id": attachment.id, "sha": attachment.digest}

    def _import_rows(self, step, context, depth):
        """Apply the reviewed roster or validate each row as an operation."""
        attachment = self.blob(step["id"])
        require(attachment.mime == "application/vnd.ms-excel")
        data = json.loads(attachment.text)
        require(0 < len(data) <= MAX_IMPORT_ROWS, "Import 1–100 rows at a time.", 422)
        if any(row.get("access") == "Google Workspace" for row in data):
            return self.import_google_staff(data)
        for row in data:
            self.apply(
                step["operation"],
                {"values": {k: str(v) for k, v in row.items() if v is not None}},
                depth + 1,
            )
        return len(data)

    def _render_offer(self, step, context, depth):
        """Render the offer and register its download card."""
        connection = self.c
        result = offer_file(connection, self.a, context["steps"]["offer"], self.cfg)
        self.artifact = dict(
            type="runtime_artifact",
            href="/api/files/" + result[0],
            title="Download offer",
        )
        return result

    def _enqueue_offer(self, step, context, depth):
        """Verify recipient and file ownership before deferring delivery."""
        record = context["record"]
        connection = self.c
        require(
            mail_ready(),
            "Configure SMTP before sending.",
            503,
        )
        users = self.db.users
        recipient = one(
            connection,
            select(users).where(users.c.id == step["recipient"], users.c[self.db.tenant] == self.tenant),
        )
        require(recipient and recipient.id == record["owner"])
        file = one(
            connection,
            select(files).where(files.c.tenant == self.tenant, files.c.id == record["files"][0]),
        )
        require(file, "Offer document unavailable.", 404)
        self.deliveries.append((recipient.email, step["subject"], step["text"], file.content))
        return {}

    def _start_workflow(self, step, context, depth):
        """Create the first task once per employee and workflow."""
        record = context["record"]
        require(
            step["definition"] in self.cfg.get("workflows", {}),
            "Unknown workflow.",
            422,
        )
        definition = step["definition"]
        require(
            not self.query(
                "workflows",
                {"employee_id": record["id"], "definition": definition},
                limit=1,
            ),
            "Workflow already started.",
            409,
        )
        tasks = copy.deepcopy(self.cfg["workflows"][definition]["steps"])
        require(tasks, "Workflow has no steps.", 422)
        tasks[0]["due"] = now() + SECONDS_PER_DAY * int(tasks[0].get("due_days", 0))
        return self.save(
            dict(
                entity="workflows",
                owner=record["owner"],
                id=uid(),
                version=0,
                employee_id=record["id"],
                definition=definition,
                state=tasks[0]["id"],
                tasks=tasks,
            )
        )

    def _advance_workflow(self, step, context, depth):
        """Check task ownership before advancing and scheduling the next task."""
        record = context["record"]
        require(record["state"] != "completed", "Workflow already completed.", 409)
        tasks = record["tasks"]
        index = next((index for index, task in enumerate(tasks) if task["id"] == record["state"]), None)
        require(index is not None and tasks[index]["owner"] == self.a["role"])
        tasks[index].update(advanced_by=self.a["id"], advanced_at=now())
        if index + 1 < len(tasks):
            tasks[index + 1]["due"] = now() + SECONDS_PER_DAY * int(tasks[index + 1].get("due_days", 0))
        record["state"] = tasks[index + 1]["id"] if index + 1 < len(tasks) else "completed"
        return self.save(record)

    def _create_tenant(self, step, context, depth):
        """Initialize a tenant with independent company settings."""
        connection = self.c
        key = uid()
        cfg = {**defaults, "company": {**defaults["company"], "name": step["name"]}}
        connection.execute(settings.insert().values(id=key, version=1, payload=json.dumps(cfg)))
        return {"id": key}

    def _resolve_delivery(self, step, context, depth):
        """Record a manual decision for a delivery with unknown outcome."""
        connection = self.c
        require(
            step["status"] in ("completed", "cancelled") and step["expected"] == "delivery_unknown",
            "Check the mailbox and explicitly complete or cancel an uncertain delivery.",
            422,
        )
        require(
            connection.execute(
                jobs.update()
                .where(
                    scoped(jobs, self.a),
                    jobs.c.id == step["id"],
                    jobs.c.status == "delivery_unknown",
                )
                .values(status=step["status"])
            ).rowcount
            == 1,
            "Delivery status changed.",
            409,
        )
        return {}

    def _publish_configuration(self, step, context, depth):
        """Validate the revision and retain a snapshot before replacing settings."""
        command = step["command"]
        connection = self.c
        require(
            self.revision == context["input"]["expected_revision"],
            "Configuration changed.",
            409,
        )
        cfg = step.get("value")
        if command == "config.restore":
            entry = one(
                connection,
                select(audit).where(
                    audit.c.id == step["id"],
                    audit.c.event == "config.snapshot",
                    audit.c.tenant == self.tenant,
                ),
            )
            require(entry)
            cfg = decode(entry.payload)
        require(
            isinstance(cfg, dict)
            and set(defaults) <= set(cfg)
            and {"name", "email", "phone"} <= {attachment["key"] for attachment in cfg["fields"]},
            "Incomplete configuration.",
            422,
        )
        for key in ("employee_columns", "service_tables"):
            require(cfg.get(key) == self.cfg.get(key), "Use Company setup for schema changes.", 409)
        if "employee_columns" in self.cfg:
            require(cfg["fields"] == self.cfg["fields"], "Edit employee columns in Company setup.", 409)
        log(connection, self.a, "config.snapshot", self.cfg)
        row = one(connection, select(settings).where(settings.c.id == self.tenant))
        if row:
            require(
                connection.execute(
                    settings.update()
                    .where(
                        settings.c.id == self.tenant,
                        settings.c.version == self.revision,
                    )
                    .values(version=self.revision + 1, payload=json.dumps(cfg))
                ).rowcount
                == 1
            )
        else:
            connection.execute(
                settings.insert().values(
                    id=self.tenant,
                    version=self.revision + 1,
                    payload=json.dumps(cfg),
                )
            )
        return {}

    COMMANDS = {
        "account.assign_tenant": _account_change,
        "account.disable": _account_change,
        "account.enable": _account_change,
        "account.invite": _account_change,
        "account.resend": _account_change,
        "account.reset": _account_change,
        "account.status": _account_change,
        "account.update": _account_change,
        "record.create": _create_record,
        "record.archive": _change_record,
        "record.patch": _change_record,
        "record.transition": _change_record,
        "record.unarchive": _change_record,
        "blob.link": _link_blob,
        "bulk.import": _import_rows,
        "artifact.render": _render_offer,
        "email.enqueue": _enqueue_offer,
        "workflow.start": _start_workflow,
        "workflow.advance": _advance_workflow,
        "tenant.create": _create_tenant,
        "job.resolve": _resolve_delivery,
        "config.publish": _publish_configuration,
        "config.restore": _publish_configuration,
    }


@obs.traced("review.preview")
def propose(db, c, a, name, b):
    """Preview changes inside a savepoint and store a pending review after rollback."""
    plan = Plan(db, c, a)
    # Nothing in a preview may send mail or commit changes.
    savepoint = c.begin_nested()
    try:
        plan.apply(name, b)
    finally:
        savepoint.rollback()
    key = uid()
    expires = now() + 900
    obs.annotate(review_ref=obs.review_ref(key))
    data = dict(name=name, input=b, preview=plan.preview, origin_trace=obs.trace_id())
    c.execute(
        reviews.insert().values(
            id=key,
            actor=a["id"],
            tenant=a["tenant"],
            status="pending",
            revision=plan.revision,
            payload=json.dumps(data),
            expires=expires,
        )
    )
    card = dict(
        type="action_proposal",
        token=key,
        expires=expires,
        steps=[{k: v for k, v in i.items() if k != "input"} for i in plan.preview],
        dry_run=[
            {"sample": [{"name": json.dumps(i["input"], ensure_ascii=False)}]} for i in plan.preview
        ],
    )
    return {"proposal": key, "ui": card}


@obs.traced("review.decision")
def decide(db, c, a, key, verb):
    """Consume a pending decision, checking its revision before committing confirmed operations."""
    require(verb in ("confirm", "cancel"))
    obs.annotate(decision=verb, review_ref=obs.review_ref(key))
    status = "completed" if verb == "confirm" else "cancelled"
    row = one(
        c,
        reviews.update()
        .where(
            scoped(reviews, a),
            reviews.c.id == key,
            reviews.c.status == "pending",
            reviews.c.expires > now(),
        )
        .values(status=status)
        .returning(reviews),
    )
    require(row, "Review expired or already used.", 409)
    source = decode(row.payload)
    obs.annotate(
        origin_trace=source.get("origin_trace"),
        operation=(source["name"] if source["name"] in rules["operations"] else "unknown"),
    )
    batch = []
    if verb == "confirm":
        plan = Plan(db, c, a)
        require(plan.revision == row.revision, "Configuration changed.", 409)
        data = decode(row.payload)
        plan.apply(data["name"], data["input"])
        if plan.artifact:
            source["artifact"] = plan.artifact
            c.execute(reviews.update().where(reviews.c.id == key).values(payload=json.dumps(source)))
        for delivery in plan.deliveries:
            job = uid()
            batch.append((job, delivery))
            c.execute(
                jobs.insert().values(
                    id=job,
                    tenant=a["tenant"],
                    actor=a["id"],
                    recipient=delivery[0],
                    status="pending",
                    created=now(),
                    payload="{}",
                )
            )
    log(c, a, "review." + verb, {"id": key})
    result = {"type": "action_result", "status": status}
    if source.get("artifact"):
        result["artifact"] = source["artifact"]
    if verb == "confirm" and source["name"].startswith("configuration."):
        result["configuration_changed"] = True
    return result, batch
