// Select the appropriate view for each conversation result.
import React from "react";
import {
  ChevronRight,
  Paperclip,
  FileText,
  Users,
  Check,
  ArrowRight,
  Upload,
  ShieldCheck,
  Sparkles,
  CheckCheck,
} from "lucide-react";
import { Btn, Field, ErrorLine, Card, InlineForm, Delivery, Badge } from "./ui";
import { Person } from "./employee";
import { SchemaForm, AccountCard, RequestCard } from "./settings";
import { RuntimeResult } from "./vision-results";
export function Result({
  data,
  active,
  role,
  busy,
  fields,
  send,
  choose,
  csrf,
  onSaved,
}) {
  if (
    Array.isArray(data) ||
    [
      "action_proposal",
      "action_result",
      "runtime_table",
      "runtime_record",
      "runtime_artifact",
      "attachment_result",
      "document_result",
    ].includes(data.type)
  )
    return <RuntimeResult data={data} csrf={csrf} onSaved={onSaved} />;
  const confirm = () =>
    send("Confirm", { action: "confirm", confirmation_id: data.id });
  const cancel = () =>
    send("Cancel", { action: "cancel", confirmation_id: data.id });
  const confirmation = (
    <div className="card-actions">
      <Btn primary disabled={busy} onClick={confirm}>
        <Check size={15} />
        {data.confirm_label || "Confirm change"}
      </Btn>
      <Btn disabled={busy} onClick={cancel}>
        Cancel
      </Btn>
    </div>
  );
  switch (data.type) {
    case "accounts":
      return (
        <Card>
          <div className="card-heading">
            <Users size={17} />
            <h3>Company accounts</h3>
          </div>
          {data.accounts?.length ? (
            data.accounts.map((a) => (
              <AccountCard
                key={a.id + ":" + a.revision}
                account={a}
                busy={busy}
                send={send}
              />
            ))
          ) : (
            <p className="muted">No accounts found.</p>
          )}
        </Card>
      );
    case "requests":
      return (
        <Card>
          <div className="card-heading">
            <CheckCheck size={17} />
            <h3>Employee requests</h3>
          </div>
          {data.requests?.length ? (
            data.requests.map((r) => (
              <RequestCard
                key={r.id + ":" + r.version}
                item={r}
                role={role}
                busy={busy}
                send={send}
              />
            ))
          ) : (
            <p className="muted">No requests yet.</p>
          )}
        </Card>
      );

    case "owner_invite":
      return active ? (
        <InlineForm
          title="Invite the owner"
          subtitle="Send their invitation. Configure the schema afterward."
          busy={busy}
          cancel={cancel}
          submit={(v) =>
            send("Invite " + v.name, {
              draft_id: data.id,
              setup: {
                name: v.company,
                owner: { name: v.name, email: v.email },
              },
            })
          }
        >
          <Field
            label="Company name"
            name="company"
            placeholder="Company or organization"
            maxLength={160}
            required
          />
          <div className="form-grid">
            <Field
              label="Owner name"
              name="name"
              placeholder="Full name"
              maxLength={120}
              required
            />
            <Field
              label="Owner email"
              name="email"
              type="email"
              placeholder="owner@company.com"
              required
            />
          </div>
        </InlineForm>
      ) : null;
    case "employee_draft":
      return active ? (
        <InlineForm
          title="New employee"
          subtitle="Check the details before sending their invitation."
          busy={busy}
          cancel={cancel}
          submit={(v) => {
            const metadata = {};
            fields
              .filter(
                (f) =>
                  !["name", "email", "phone", "client", "track"].includes(
                    f.key,
                  ),
              )
              .forEach((f) => {
                const value = v["meta." + f.key];
                delete v["meta." + f.key];
                if (f.type === "boolean") metadata[f.key] = value === "on";
                else if (value)
                  metadata[f.key] = f.type === "number" ? Number(value) : value;
              });
            send("Review employee details", {
              action: "add",
              draft_id: data.id,
              fields: { ...v, metadata },
            });
          }}
        >
          <Field
            label="Full name"
            name="name"
            defaultValue={data.fields?.name || ""}
            required
            maxLength={120}
          />
          <div className="form-grid">
            <Field
              label="Email address"
              type="email"
              name="email"
              defaultValue={data.fields?.email || ""}
              required
            />
            <Field
              label="Phone number"
              type="tel"
              name="phone"
              defaultValue={data.fields?.phone || ""}
              required
            />
          </div>
          {fields
            .filter(
              (f) =>
                !["name", "email", "phone", "client", "track"].includes(f.key),
            )
            .map((f) => (
              <Field
                key={f.key}
                label={f.label}
                name={"meta." + f.key}
                type={
                  { date: "date", number: "number", boolean: "checkbox" }[
                    f.type
                  ] || "text"
                }
                required={f.type !== "boolean" && f.required}
                defaultValue={data.fields?.metadata?.[f.key]}
              />
            ))}
          {Object.values(data.errors || {}).map((e, i) => (
            <ErrorLine key={i} text={e} />
          ))}
        </InlineForm>
      ) : null;
    case "setup":
      if (!data.organization)
        return (
          <Result
            data={{ ...data, type: "owner_invite" }}
            active={active}
            role={role}
            busy={busy}
            fields={fields}
            send={send}
            choose={choose}
          />
        );
      return active ? (
        <SchemaForm
          key={data.id}
          data={data}
          send={send}
          busy={busy}
          cancel={cancel}
        />
      ) : null;
    case "schema_choice":
      return (
        <Card>
          <Delivery invitations={data.invitations} />
          {active && (
            <div className="schema-options">
              <button disabled={busy} onClick={choose}>
                <Upload size={20} />
                <strong>Upload a sheet</strong>
                <span>Use your existing employee columns</span>
                <ArrowRight size={16} />
              </button>
              <button
                disabled={busy}
                onClick={() => send("Create schema in chat")}
              >
                <Sparkles size={20} />
                <strong>Create through chat</strong>
                <span>Describe the fields and documents</span>
                <ArrowRight size={16} />
              </button>
            </div>
          )}
        </Card>
      );
    case "confirmation":
      return active ? (
        <Card>
          <div className="card-heading">
            <span className="soft-icon">
              <Check size={17} />
            </span>
            <h3>{data.confirm_label || "Review this action"}</h3>
          </div>
          <p className="muted">{data.summary}</p>
          {confirmation}
        </Card>
      ) : null;
    case "invitations":
      return (
        <Card>
          <h3>Invitation delivery</h3>
          <Delivery invitations={data.invitations} />
          {role === "hr_admin" && (
            <>
              <p className="muted">
                The employees can sign in using their invitation, upload their
                documents and submit them to HR. You can track their progress in
                the employee list.
              </p>
              <Btn disabled={busy} onClick={() => send("List employees")}>
                View employee list
              </Btn>
            </>
          )}
        </Card>
      );
    case "employee":
    case "profile":
      return (
        <Person
          person={data.employee || data.profile}
          role={role}
          busy={busy}
          send={send}
        />
      );
    case "employees":
      return (
        <Card>
          <div className="card-heading">
            <Users size={18} />
            <h3>Employees</h3>
            <span className="count">{data.employees?.length || 0}</span>
          </div>
          {!data.employees?.length ? (
            <p className="muted">
              No employees in this view. “List employees” shows everyone;
              “Review submissions” shows only applications submitted to HR.
            </p>
          ) : (
            data.employees.map((person) => (
              <button
                className="employee-row"
                key={person.id}
                disabled={busy}
                onClick={() =>
                  send("Show " + person.email, { action: "status" })
                }
              >
                <span className="person-avatar">{person.name?.[0]}</span>
                <span>
                  <strong>{person.name}</strong>
                  <small>{person.email}</small>
                </span>
                <Badge status={person.status} />
                <ChevronRight size={16} />
              </button>
            ))
          )}
        </Card>
      );
    case "hr_admins":
      return (
        <Card>
          <div className="card-heading">
            <ShieldCheck size={18} />
            <h3>HR team</h3>
          </div>
          {data.admins?.length ? (
            data.admins.map((a) => (
              <div className="employee-row" key={a.id}>
                <span className="person-avatar">{a.name?.[0]}</span>
                <span>
                  <strong>{a.name}</strong>
                  <small>{a.email}</small>
                </span>
                <Badge status={a.status} />
              </div>
            ))
          ) : (
            <p className="muted">No HR administrators found.</p>
          )}
        </Card>
      );
    case "import":
      return (
        <Card>
          <div className="card-heading">
            <FileText size={18} />
            <h3>Review employee list</h3>
          </div>
          <p className="muted">
            {data.accepted || 0} employees are ready to add. Confirm below to
            create their accounts and send invitations.
          </p>
          {(data.people || []).map((p) => (
            <div className="employee-row" key={p.email}>
              <span>
                <strong>{p.name}</strong>
                <small>{p.email}</small>
              </span>
            </div>
          ))}
          {(data.rejected || []).map((r, i) => (
            <ErrorLine
              key={i}
              text={"Row " + r.row + " · " + r.issues.join(", ")}
            />
          ))}
          {active && data.id && confirmation}
        </Card>
      );
    case "export":
      return data.href === "/api/onboarding/export" ? (
        <Card>
          <a className="btn" href={data.href}>
            <FileText size={16} />
            Download master Excel
          </a>
        </Card>
      ) : null;
    case "upload":
      return (
        <Btn onClick={choose} disabled={busy}>
          <Paperclip size={16} />
          Choose document
        </Btn>
      );
    default:
      return null;
  }
}
