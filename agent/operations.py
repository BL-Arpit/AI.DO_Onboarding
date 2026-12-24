"""Execute trusted blueprint steps in a rollback preview or an atomic confirmed transaction."""

import telemetry as obs


from datetime import date
import json, copy
import time
from sqlalchemy import select
from fastapi import HTTPException
from database import (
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
from policy import grant, validate, checks, evaluate, bindings, path
from repository import Repository
from accounts import account, mail_ready
from documents import offer_file


def permitted(repo, name):
    spec = rules["operations"].get(name)
    if not spec:
        return False
    owner_hr = (repo.a["role"] == "owner" and name.startswith(("employee.", "onboarding.", "document."))
                and "hr_admin" in spec["roles"] and repo.cfg["access"].get("owner_hr"))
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


class Plan(Repository):
    def __init__(self, *args):
        super().__init__(*args)
        self.deliveries = []
        self.preview = []
        self.artifact = None

    @obs.traced("operation")
    def apply(self, name, b, depth=0):
        require(depth <= 2 and permitted(self, name), "Operation unavailable.")
        obs.annotate(operation=name if name in rules["operations"] else "unknown")
        spec = rules["operations"][name]
        validate(spec["schema"], b)
        if name == "plan.execute":
            require(not depth)
            outputs = []

            def resolve(v):
                if isinstance(v, dict) and set(v) == {"from_step", "field"}:
                    v = {"$ref": str(v["from_step"]) + "." + v["field"]}
                if isinstance(v, dict) and set(v) == {"$ref"}:
                    n, _, field = v["$ref"].partition(".")
                    require(
                        n.isdigit() and int(n) < len(outputs), "Invalid reference.", 422
                    )
                    return path(outputs[int(n)], field)
                if isinstance(v, dict):
                    return {k: resolve(value) for k, value in v.items()}
                if isinstance(v, list):
                    return [resolve(i) for i in v]
                return v

            for step in b["steps"]:
                outputs.append(
                    self.apply(step["operation"], resolve(step["input"]), depth + 1)
                )
            return outputs
        if name in ("employee.create", "employee.update", "request.create"):
            values = b.get("values", b.get("changes", {})) or {}
            allowed = {f["key"] for f in self.cfg["fields"]} - set(
                rules["protected_fields"]
            )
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
                    require(values["department"] in [d.strip() for d in listed.split(",")],
                            "Use a department from company setup.", 422)
            if "email" in values:
                validate({"type": "string", "format": "email"}, values["email"])
        ctx = dict(
            actor=self.a,
            input=b,
            steps={},
            config=self.cfg,
            now=int(time.time() * 1000),
            today=date.today().isoformat(),
        )
        target = evaluate(spec.get("target"), ctx)
        r = None
        if target:
            r = self.get(target["entity"], target["id"], name == "employee.restore")
            require(
                r["version"] == target["version"],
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
                        owner=r["owner"],
                        target_role="employee",
                    )
                )
        ctx.update(
            record=r,
            related=(
                self.related(r)
                if "related." in json.dumps(spec)
                or any(step["command"] == "record.transition" for step in spec["steps"])
                else {}
            ),
        )
        checks(spec, ctx)
        if name == "request.approve":
            require(
                set(r["changes"])
                <= {f["key"] for f in self.cfg["fields"]}
                - set(rules["protected_fields"])
            )
        before = copy.deepcopy(r or {})
        review = dict(
            action=spec["label"],
            input=b,
            target=before.get("name")
            or before.get("employee_name")
            or before.get("id"),
        )
        self.preview.append(review)
        for raw in spec["steps"]:
            step = evaluate(raw, ctx)
            result = self.execute(step, ctx, depth)
            if raw.get("as"):
                ctx["steps"][raw["as"]] = result
        if r:
            review["changes"] = [
                {"field": k, "before": before.get(k), "after": v}
                for k, v in r.items()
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
            review["target"] = b["values"].get("name")
        return {
            **(
                ctx["steps"].get("employee")
                or r
                or (result if isinstance(result, dict) else {})
            ),
            **ctx["steps"],
            "record": r,
        }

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
            sha(json.dumps(staff))
            == "edeefbb5f32146d6d528d13b44607e7c9e2d92c8210bd15a8a00c5e5330bd9a8",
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
            self.preview.append(
                dict(action="Google Workspace", target=name, input={"email": email})
            )
        return len(staff)

    @obs.traced("operation.step")
    def execute(self, s, x, depth):
        cmd = s["command"]
        obs.annotate(command=cmd)
        r = x["record"]
        c = self.c
        if cmd.startswith("account."):
            if cmd == "account.update" and not s.get("changes"):
                return {}
            return account(self, s, self.deliveries)
        if cmd == "record.create":
            obj = {
                **s["values"],
                "entity": s["entity"],
                "id": uid(),
                "owner": s.get("owner") or self.a["id"],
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
        if cmd.startswith("record."):
            if s.get("target"):
                r = self.get(s["entity"], s["target"])
            if cmd == "record.transition":
                wf = rules["entities"][r["entity"]]["workflow"]
                event = wf["events"][s["event"]]
                require(
                    r[wf["field"]] in event["from"], "Invalid workflow transition.", 409
                )
                checks(event, x)
                r[wf["field"]] = event["to"]
            elif cmd == "record.patch":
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
                    }.intersection(s["values"])
                )
                r.update(s["values"])
            elif cmd in ("record.archive", "record.unarchive"):
                r["archived"] = cmd == "record.archive"
            else:
                raise HTTPException(422, "Unsupported record command.")
            return self.save(r)
        if cmd == "blob.link":
            f = self.blob(s["id"])
            require(
                not s.get("require_text") or f.text.strip(),
                "Document has no readable text.",
                422,
            )
            return {"id": f.id, "sha": f.digest}
        if cmd == "bulk.import":
            f = self.blob(s["id"])
            require(f.mime == "application/vnd.ms-excel")
            data = json.loads(f.text)
            require(0 < len(data) <= 100, "Import 1–100 rows at a time.", 422)
            if any(row.get("access") == "Google Workspace" for row in data):
                return self.import_google_staff(data)
            for row in data:
                self.apply(
                    s["operation"],
                    {"values": {k: str(v) for k, v in row.items() if v is not None}},
                    depth + 1,
                )
            return len(data)
        if cmd == "artifact.render":
            result = offer_file(c, self.a, x["steps"]["offer"], self.cfg)
            self.artifact = dict(
                type="runtime_artifact",
                href="/api/files/" + result[0],
                title="Download offer",
            )
            return result
        if cmd == "email.enqueue":
            require(
                mail_ready(),
                "Configure SMTP before sending.",
                503,
            )
            u = self.db.users
            recipient = one(
                c,
                select(u).where(
                    u.c.id == s["recipient"], u.c[self.db.tenant] == self.tenant
                ),
            )
            require(recipient and recipient.id == r["owner"])
            file = one(
                c,
                select(files).where(
                    files.c.tenant == self.tenant, files.c.id == r["files"][0]
                ),
            )
            require(file, "Offer document unavailable.", 404)
            self.deliveries.append(
                (recipient.email, s["subject"], s["text"], file.content)
            )
            return {}
        if cmd == "workflow.start":
            require(
                s["definition"] in self.cfg.get("workflows", {}),
                "Unknown workflow.",
                422,
            )
            definition = s["definition"]
            require(
                not self.query(
                    "workflows",
                    {"employee_id": r["id"], "definition": definition},
                    limit=1,
                ),
                "Workflow already started.",
                409,
            )
            tasks = copy.deepcopy(self.cfg["workflows"][definition]["steps"])
            require(tasks, "Workflow has no steps.", 422)
            tasks[0]["due"] = now() + 86400 * int(tasks[0].get("due_days", 0))
            return self.save(
                dict(
                    entity="workflows",
                    owner=r["owner"],
                    id=uid(),
                    version=0,
                    employee_id=r["id"],
                    definition=definition,
                    state=tasks[0]["id"],
                    tasks=tasks,
                )
            )
        if cmd == "workflow.advance":
            require(r["state"] != "completed", "Workflow already completed.", 409)
            tasks = r["tasks"]
            i = next((i for i, t in enumerate(tasks) if t["id"] == r["state"]), None)
            require(i is not None and tasks[i]["owner"] == self.a["role"])
            tasks[i].update(advanced_by=self.a["id"], advanced_at=now())
            if i + 1 < len(tasks):
                tasks[i + 1]["due"] = now() + 86400 * int(
                    tasks[i + 1].get("due_days", 0)
                )
            r["state"] = tasks[i + 1]["id"] if i + 1 < len(tasks) else "completed"
            return self.save(r)
        if cmd == "tenant.create":
            key = uid()
            cfg = {**defaults, "company": {**defaults["company"], "name": s["name"]}}
            c.execute(
                settings.insert().values(id=key, version=1, payload=json.dumps(cfg))
            )
            return {"id": key}
        if cmd == "job.resolve":
            require(
                s["status"] in ("completed", "cancelled")
                and s["expected"] == "delivery_unknown",
                "Check the mailbox and explicitly complete or cancel an uncertain delivery.",
                422,
            )
            require(
                c.execute(
                    jobs.update()
                    .where(
                        scoped(jobs, self.a),
                        jobs.c.id == s["id"],
                        jobs.c.status == "delivery_unknown",
                    )
                    .values(status=s["status"])
                ).rowcount
                == 1,
                "Delivery status changed.",
                409,
            )
            return {}
        if cmd in ("config.publish", "config.restore"):
            require(
                self.revision == x["input"]["expected_revision"],
                "Configuration changed.",
                409,
            )
            cfg = s.get("value")
            if cmd == "config.restore":
                entry = one(
                    c,
                    select(audit).where(
                        audit.c.id == s["id"],
                        audit.c.event == "config.snapshot",
                        audit.c.tenant == self.tenant,
                    ),
                )
                require(entry)
                cfg = decode(entry.payload)
            require(
                isinstance(cfg, dict)
                and set(defaults) <= set(cfg)
                and {"name", "email", "phone"} <= {f["key"] for f in cfg["fields"]},
                "Incomplete configuration.",
                422,
            )
            for key in ("employee_columns", "service_tables"):
                require(cfg.get(key) == self.cfg.get(key), "Use Company setup for schema changes.", 409)
            if "employee_columns" in self.cfg:
                require(cfg["fields"] == self.cfg["fields"], "Edit employee columns in Company setup.", 409)
            log(c, self.a, "config.snapshot", self.cfg)
            row = one(c, select(settings).where(settings.c.id == self.tenant))
            if row:
                require(
                    c.execute(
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
                c.execute(
                    settings.insert().values(
                        id=self.tenant,
                        version=self.revision + 1,
                        payload=json.dumps(cfg),
                    )
                )
            return {}
        raise HTTPException(422, "Unsupported command.")


@obs.traced("review.preview")
def propose(db, c, a, name, b):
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
            {"sample": [{"name": json.dumps(i["input"], ensure_ascii=False)}]}
            for i in plan.preview
        ],
    )
    return {"proposal": key, "ui": card}


@obs.traced("review.decision")
def decide(db, c, a, key, verb):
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
        operation=(
            source["name"] if source["name"] in rules["operations"] else "unknown"
        ),
    )
    batch = []
    if verb == "confirm":
        plan = Plan(db, c, a)
        require(plan.revision == row.revision, "Configuration changed.", 409)
        data = decode(row.payload)
        plan.apply(data["name"], data["input"])
        if plan.artifact:
            source["artifact"] = plan.artifact
            c.execute(
                reviews.update()
                .where(reviews.c.id == key)
                .values(payload=json.dumps(source))
            )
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
