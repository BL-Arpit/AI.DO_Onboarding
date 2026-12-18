// Render schema editing, accounts and access requests.
import React from "react";
import { useState } from "react";
import { ArrowRight, Settings2 } from "lucide-react";
import { TYPES, ROLES, formValues, Btn, Field, Card, Badge } from "./ui";
export function SchemaForm({ data, send, busy, cancel }) {
  const [schema, setSchema] = useState(() => structuredClone(data.schema));
  function fieldChange(index, key, value) {
    setSchema((old) => ({
      ...old,
      fields: old.fields.map((f, i) =>
        i === index ? { ...f, [key]: value } : f,
      ),
    }));
  }
  return (
    <Card>
      <form
        onSubmit={(e) => {
          e.preventDefault();
          const rename_fields = {};
          data.schema.fields.forEach((f, i) => {
            if (f.key !== schema.fields[i].key)
              rename_fields[f.key] = schema.fields[i].key;
          });
          send("Review schema change", {
            draft_id: data.id,
            setup: {
              expected_version: data.organization.version,
              schema_definition: schema,
              rename_fields,
            },
          });
        }}
      >
        <div className="card-heading">
          <span className="soft-icon">
            <Settings2 size={17} />
          </span>
          <h3>Onboarding requirements</h3>
        </div>
        <p className="card-subtitle">
          {data.organization?.name} · Review the fields and documents your
          employees provide.
        </p>
        <fieldset disabled={busy} className="form-fields">
          <div className="form-grid">
            {[
              ["government_minimum", "Government documents"],
              ["bank_minimum", "Bank documents"],
            ].map(([k, label]) => (
              <Field
                key={k}
                label={label}
                type="number"
                min={0}
                max={2}
                value={schema[k]}
                onChange={(e) =>
                  setSchema({ ...schema, [k]: Number(e.target.value) })
                }
                required
              />
            ))}
          </div>
          {[
            ["government_types", ["PAN_CARD", "AADHAAR_CARD"]],
            ["bank_types", ["BANK_PASSBOOK", "CHEQUE"]],
          ].map(([group, kinds]) => (
            <div key={group} className="checkbox-row">
              {kinds.map((k) => (
                <label key={k}>
                  <input
                    type="checkbox"
                    checked={schema[group].includes(k)}
                    onChange={(e) =>
                      setSchema({
                        ...schema,
                        [group]: e.target.checked
                          ? [...schema[group], k]
                          : schema[group].filter((x) => x !== k),
                      })
                    }
                  />
                  {TYPES[k]}
                </label>
              ))}
            </div>
          ))}
          <details className="quiet-details">
            <summary>
              Employee fields <span>{schema.fields.length}</span>
            </summary>
            <div className="schema-fields">
              {schema.fields.map((f, i) => (
                <div key={i}>
                  <Field
                    label={f.label}
                    value={f.key}
                    disabled={[
                      "name",
                      "email",
                      "phone",
                      "client",
                      "track",
                    ].includes(f.key)}
                    onChange={(e) => fieldChange(i, "key", e.target.value)}
                  />
                  <select
                    aria-label={f.label + " type"}
                    value={f.type}
                    disabled={[
                      "name",
                      "email",
                      "phone",
                      "client",
                      "track",
                    ].includes(f.key)}
                    onChange={(e) => fieldChange(i, "type", e.target.value)}
                  >
                    {["text", "number", "date", "boolean"].map((t) => (
                      <option key={t}>{t}</option>
                    ))}
                  </select>
                  <label className="check-label">
                    <input
                      type="checkbox"
                      checked={f.required}
                      onChange={(e) =>
                        fieldChange(i, "required", e.target.checked)
                      }
                    />
                    Required
                  </label>
                </div>
              ))}
            </div>
          </details>
        </fieldset>
        <div className="card-actions">
          <button className="btn primary" disabled={busy}>
            Review schema
            <ArrowRight size={15} />
          </button>
          <Btn onClick={cancel} disabled={busy}>
            Cancel
          </Btn>
        </div>
      </form>
    </Card>
  );
}
export function AccountCard({ account: a, busy, send }) {
  const [edit, setEdit] = useState(false);
  return (
    <section className="account-record">
      <div className="employee-row">
        <span className="person-avatar">{a.name[0]}</span>
        <span>
          <strong>{a.name}</strong>
          <small>
            {a.email} · {ROLES[a.role]}
          </small>
        </span>
        <Badge
          status={
            a.disabled
              ? "disabled"
              : a.must_change
                ? "password_change_required"
                : "active"
          }
        />
      </div>
      <div className="account-actions">
        <Btn disabled={busy} onClick={() => setEdit(!edit)}>
          Correct details
        </Btn>
        {a.must_change && !a.disabled && (
          <Btn
            disabled={busy}
            onClick={() =>
              send("Resend invitation", {
                action: "account_resend",
                payload: { id: a.id },
              })
            }
          >
            Resend invitation
          </Btn>
        )}
        <Btn
          disabled={busy}
          onClick={() =>
            send(a.disabled ? "Restore account" : "Disable account", {
              action: a.disabled ? "account_enable" : "account_disable",
              payload: { id: a.id, revision: a.revision },
            })
          }
        >
          {a.disabled ? "Restore access" : "Disable access"}
        </Btn>
      </div>
      {edit && (
        <form
          className="form-fields compact-edit"
          onSubmit={(e) => {
            e.preventDefault();
            const v = formValues(e.currentTarget);
            const fields = Object.fromEntries(
              Object.entries(v).filter(([k, value]) => value !== a[k]),
            );
            if (Object.keys(fields).length)
              send("Correct account details", {
                action: "account_change",
                payload: { id: a.id, revision: a.revision, fields },
              });
          }}
        >
          <Field label="Full name" name="name" defaultValue={a.name} required />
          <Field
            label="Email address"
            name="email"
            type="email"
            defaultValue={a.email}
            required
          />
          <button className="btn primary" disabled={busy}>
            Review correction
          </button>
        </form>
      )}
    </section>
  );
}
export function RequestCard({ item: r, role, busy, send }) {
  return (
    <section className="request-record">
      <div className="card-heading">
        <h3>{r.name || "Your request"}</h3>
        <Badge status={r.status} />
      </div>
      <p className="muted">{r.message}</p>
      {Object.entries(r.fields || {}).map(([k, value]) => (
        <p className="request-value" key={k}>
          {k} · {String(r.before_values?.[k] ?? "")} → {String(value)}
        </p>
      ))}
      {r.note && <p className="muted">HR decision · {r.note}</p>}
      {r.status === "pending" && role === "employee" && (
        <Btn
          disabled={busy}
          onClick={() =>
            send("Cancel my request", {
              action: "cancel_request",
              payload: { id: r.id },
            })
          }
        >
          Cancel request
        </Btn>
      )}
      {r.status === "pending" && role === "hr_admin" && (
        <form
          onSubmit={(e) => {
            e.preventDefault();
            const v = formValues(e.currentTarget);
            send("Review HR decision", {
              action: e.nativeEvent.submitter.value,
              payload: { id: r.id, note: v.note },
            });
          }}
        >
          <textarea
            name="note"
            aria-label="HR decision reason"
            placeholder="Reason for your decision…"
            minLength={3}
            maxLength={1000}
            required
          />
          <div className="card-actions">
            <button
              className="btn primary"
              value="approve_request"
              disabled={busy}
            >
              Approve request
            </button>
            <button className="btn" value="reject_request" disabled={busy}>
              Reject request
            </button>
          </div>
        </form>
      )}
    </section>
  );
}
