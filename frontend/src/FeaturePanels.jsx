import React, { useEffect, useState } from "react";
import "./features.css";
import { GoogleButton, LoginLayout } from "./AuthScreen";

const labels = {
  PAN_CARD: "PAN card",
  AADHAAR_CARD: "Aadhaar",
  BANK_PASSBOOK: "Bank passbook",
  CHEQUE: "Cancelled cheque",
};
const readable = (s) => s?.replaceAll("_", " ");
export async function call(path, session, method = "GET", body) {
  const headers = { Accept: "application/json" };
  if (method !== "GET") headers["X-CSRF-Token"] = session?.csrf_token || "";
  if (body && !(body instanceof FormData)) {
    headers["Content-Type"] = "application/json";
    body = JSON.stringify(body);
  }
  const r = await fetch(path, {
    method,
    body,
    headers,
    credentials: "same-origin",
  });
  const data = await r.json().catch(() => ({}));
  if (!r.ok)
    throw new Error(
      typeof data.detail === "string"
        ? data.detail
        : JSON.stringify(data.detail || data.errors || "Request failed"),
    );
  return data;
}
function useTask() {
  const [busy, setBusy] = useState(false),
    [error, setError] = useState("");
  return {
    busy,
    error,
    run: async (fn) => {
      if (busy) return;
      setBusy(true);
      setError("");
      try {
        await fn();
      } catch (e) {
        setError(e.message);
      } finally {
        setBusy(false);
      }
    },
  };
}
function Notice({ task }) {
  return (
    <>
      {task.busy && <p role="status">Working…</p>}
      {task.error && (
        <p role="alert" className="feature-error">
          {task.error}
        </p>
      )}
    </>
  );
}
function Confirm({ proposal, task, apply, cancel, children }) {
  return (
    proposal && (
      <section className="feature-confirm">
        <strong>Review before confirming</strong>
        {children}
        <div className="feature-buttons">
          <button disabled={task.busy} onClick={() => task.run(apply)}>
            Confirm
          </button>
          <button disabled={task.busy} onClick={() => task.run(cancel)}>
            Cancel
          </button>
        </div>
      </section>
    )
  );
}
const jobFields = [
  ["designation", "Job title"],
  ["department", "Department"],
  ["work_location", "Work location"],
  ["reporting_manager", "Reporting manager"],
  ["joining_date", "Joining date", "date"],
  ["probation", "Probation terms"],
  ["working_hours", "Working hours"],
  ["leave_policy", "Leave policy"],
  ["notice_period", "Notice period"],
  ["valid_until", "Offer valid until", "date"],
];
export function Offers({ session, onSessionChange }) {
  const task = useTask(),
    employee = session.user.role === "employee";
  const [people, setPeople] = useState([]),
    [selected, setSelected] = useState(""),
    [letters, setLetters] = useState([]),
    [proposal, setProposal] = useState(null),
    [form, setForm] = useState(false),
    [legal, setLegal] = useState(false),
    [delivery, setDelivery] = useState("gmail"),
    [stateFilter, setStateFilter] = useState("all"),
    [signatories, setSignatories] = useState([]),
    [validityDays, setValidityDays] = useState(14),
    [search, setSearch] = useState("");
  const [components, setComponents] = useState([
    { label: "Annual gross", annual_amount: "" },
  ]);
  const load = async (id = selected) => {
    setLetters(
      await call(
        employee ? "/api/offers/mine" : "/api/offers/employee/" + id,
        session,
      ),
    );
  };
  useEffect(() => {
    task.run(async () => {
      if (employee) await load();
      else setPeople(await call("/api/offers/employees", session));
    });
  }, []);
  const prepare = async (path, body, summary) => {
    const p = await call(path, session, "POST", body);
    setProposal({ ...p, summary, terms: body?.terms });
  };
  const cancel = async () => {
    await call(
      "/api/feature-actions/" + proposal.confirmation_id,
      session,
      "DELETE",
    );
    setProposal(null);
  };
  const apply = async () => {
    await call("/api/offers/confirm", session, "POST", {
      confirmation_id: proposal.confirmation_id,
      operation: proposal.operation,
    });
    setProposal(null);
    setForm(false);
    await load();
    if (onSessionChange) await onSessionChange();
    if (!employee) setPeople(await call("/api/offers/employees", session));
  };
  const generate = (e) => {
    e.preventDefault();
    const data = Object.fromEntries(new FormData(e.currentTarget));
    if (!data.hr_signatory_id) delete data.hr_signatory_id;
    const person = people.find((p) => p.id === selected);
    task.run(() =>
      prepare(
        "/api/offers/employee/" + selected + "/generate/preview",
        {
          employee_version: person.version,
          terms: {
            ...data,
            compensation: components.map((c) => ({
              ...c,
              annual_amount: String(c.annual_amount),
            })),
          },
        },
        "Generate a new version. Any previous offer will be withdrawn.",
      ),
    );
  };
  const transition = (o, action) =>
    task.run(() =>
      prepare(
        "/api/offers/" + o.id + "/transition/preview",
        {
          revision: o.revision,
          action,
          manual: delivery === "manual",
          legal_review_confirmed: legal,
        },
        action === "hr_verified"
          ? "Verify the signed copy and activate this employee."
          : action === "sent"
            ? delivery === "manual"
              ? "Record that you have already sent the downloaded PDF yourself."
              : "Send the offer PDF to the employee using Gmail."
            : readable(action) + " this offer.",
      ),
    );
  const upload = (o, file) => {
    if (!file) return;
    const b = new FormData();
    b.append("revision", o.revision);
    b.append("file", file);
    task.run(() =>
      prepare(
        "/api/offers/" + o.id + "/signed/preview",
        b,
        "Attach " + file.name + ". HR must review it before activation.",
      ),
    );
  };
  return (
    <section className="feature-panel">
      <div className="feature-heading">
        <h2>{employee ? "My offer" : "Offer letters"}</h2>
        <p>
          {employee
            ? "Review the offer, sign it, then upload your signed copy. HR checks it before activating your account."
            : "Generate an offer, review the terms, send it, and verify the returned signed copy."}
        </p>
      </div>
      <Notice task={task} />
      {!employee && (
        <>
          <div className="feature-buttons">
            <label>
              Find employee
              <input
                aria-label="Find offer employee"
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                placeholder="Name or email"
              />
            </label>
            <button
              disabled={task.busy || !!proposal}
              onClick={() =>
                task.run(async () =>
                  setPeople(
                    await call(
                      "/api/offers/employees?q=" + encodeURIComponent(search),
                      session,
                    ),
                  ),
                )
              }
            >
              Search employees
            </button>
            <label>
              Employment status
              <select
                aria-label="Employment status"
                value={stateFilter}
                onChange={(e) => setStateFilter(e.target.value)}
              >
                <option value="all">All</option>
                <option value="active">Active</option>
                <option value="inactive">Inactive</option>
              </select>
            </label>
            <label>
              Employee
              <select
                aria-label="Offer employee"
                value={selected}
                disabled={task.busy || !!proposal}
                onChange={(e) => {
                  const id = e.target.value;
                  setSelected(id);
                  setForm(false);
                  setLetters([]);
                  if (id) task.run(() => load(id));
                }}
              >
                <option value="">Choose an employee</option>
                {people
                  .filter(
                    (p) =>
                      stateFilter === "all" ||
                      p.employment_status === stateFilter,
                  )
                  .map((p) => (
                    <option key={p.id} value={p.id}>
                      {p.name} · {p.email}
                    </option>
                  ))}
              </select>
            </label>
          </div>
          {selected && !proposal && (
            <button
              disabled={task.busy}
              onClick={() =>
                task.run(async () => {
                  if (!form) {
                    setValidityDays(
                      (await call("/api/offers/defaults", session))
                        .validity_days,
                    );
                    setSignatories(
                      await call("/api/offers/signatories", session),
                    );
                  }
                  setForm(!form);
                })
              }
            >
              {form ? "Close terms" : "Create offer version"}
            </button>
          )}
        </>
      )}
      {form && !proposal && (
        <form onSubmit={generate} className="feature-form">
          <h3>Offer terms</h3>
          <p>
            Use approved company terms. No legal or compensation text is
            generated by AI.
          </p>
          <div className="feature-fields">
            {jobFields.map(([key, label, type]) => (
              <label key={key}>
                {label}
                <input
                  name={key}
                  defaultValue={
                    key === "valid_until"
                      ? new Date(Date.now() + validityDays * 86400000)
                          .toISOString()
                          .slice(0, 10)
                      : undefined
                  }
                  type={type || "text"}
                  required
                  maxLength={300}
                />
              </label>
            ))}
            <label>
              Employment type
              <select name="employment_type">
                <option value="full_time">Full time</option>
                <option value="part_time">Part time</option>
                <option value="fixed_term">Fixed term</option>
                <option value="internship">Internship</option>
                <option value="contractor">Contractor</option>
              </select>
            </label>
            <label>
              Currency
              <input
                name="currency"
                required
                pattern="[A-Z]{3}"
                maxLength={3}
                defaultValue="INR"
              />
            </label>
            <label>
              HR signatory
              <select
                name="hr_signatory_id"
                required
                defaultValue={
                  session.user.role === "hr_admin" ? session.user.id : ""
                }
              >
                <option value="">Choose HR signatory</option>
                {signatories.map((h) => (
                  <option key={h.id} value={h.id}>
                    {h.name} · {h.email}
                  </option>
                ))}
              </select>
            </label>
          </div>
          <h4>Annual compensation</h4>
          {components.map((c, i) => (
            <div className="feature-buttons" key={i}>
              <label>
                Component
                <input
                  required
                  value={c.label}
                  onChange={(e) =>
                    setComponents(
                      components.map((x, j) =>
                        i === j ? { ...x, label: e.target.value } : x,
                      ),
                    )
                  }
                />
              </label>
              <label>
                Annual amount
                <input
                  type="number"
                  min="0"
                  step="0.01"
                  required
                  value={c.annual_amount}
                  onChange={(e) =>
                    setComponents(
                      components.map((x, j) =>
                        i === j ? { ...x, annual_amount: e.target.value } : x,
                      ),
                    )
                  }
                />
              </label>
              {i > 0 && (
                <button
                  type="button"
                  onClick={() =>
                    setComponents(components.filter((_, j) => j !== i))
                  }
                >
                  Remove
                </button>
              )}
            </div>
          ))}
          <div className="feature-buttons">
            <button
              type="button"
              disabled={components.length >= 20}
              onClick={() =>
                setComponents([...components, { label: "", annual_amount: "" }])
              }
            >
              Add component
            </button>
            <button disabled={task.busy} type="submit">
              Review & generate
            </button>
          </div>
        </form>
      )}
      <Confirm proposal={proposal} task={task} apply={apply} cancel={cancel}>
        <p>{proposal?.summary}</p>
        {proposal?.terms && (
          <pre>{JSON.stringify(proposal.terms, null, 2)}</pre>
        )}
        {proposal?.file && (
          <p>
            {proposal.file.filename} · {(proposal.file.size / 1024).toFixed(0)}{" "}
            KB
          </p>
        )}
      </Confirm>
      {!letters.length && !task.busy && (
        <p>
          No offers yet
          {employee
            ? ". HR will prepare your offer here."
            : ". Select an employee to begin."}
        </p>
      )}
      {letters.map((o) => (
        <article className="offer-card" key={o.id}>
          <div className="feature-buttons">
            <h3>Offer v{o.letter_version}</h3>
            <span className="feature-badge">{readable(o.status)}</span>
          </div>
          <p>
            {o.reference} · Valid until {o.valid_until}
          </p>
          <p>
            {o.terms.designation} · {o.terms.department} ·{" "}
            {o.terms.work_location}
          </p>
          <p>Delivery: {readable(o.delivery)}</p>
          {["delivery_failed", "delivery_unknown", "sending"].includes(
            o.delivery,
          ) && (
            <p className="feature-error">
              {o.delivery === "delivery_failed"
                ? "Email was not sent. Retry Gmail or download the PDF, send it yourself, and record manual delivery."
                : "Delivery is uncertain. Check the sender mailbox; after 10 minutes you may record manual delivery. Do not resend blindly."}
            </p>
          )}
          <div className="feature-buttons">
            {o.files.map((f) => (
              <a key={f.id} href={"/api/offers/files/" + f.id}>
                {readable(f.category)} (
                {f.mime.includes("pdf")
                  ? "PDF"
                  : f.mime.includes("word")
                    ? "DOCX"
                    : "image"}
                )
              </a>
            ))}
          </div>
          {!employee && !proposal && (
            <>
              <label className="feature-check">
                <input
                  type="checkbox"
                  checked={legal}
                  onChange={(e) => setLegal(e.target.checked)}
                />
                Company legal review completed
              </label>
              <label>
                Delivery method
                <select
                  value={delivery}
                  onChange={(e) => setDelivery(e.target.value)}
                >
                  <option value="gmail">Gmail API</option>
                  <option value="manual">Already sent manually</option>
                </select>
              </label>
              <div className="feature-buttons">
                {o.status === "draft" && (
                  <button
                    disabled={task.busy || !legal}
                    onClick={() => transition(o, "sent")}
                  >
                    {delivery === "manual"
                      ? "Record manual delivery"
                      : "Send offer"}
                  </button>
                )}
                {o.status === "signed_copy_received" && (
                  <>
                    <button
                      disabled={task.busy}
                      onClick={() => transition(o, "hr_verified")}
                    >
                      Verify signed copy & activate
                    </button>
                    <button
                      disabled={task.busy}
                      onClick={() => transition(o, "rejected")}
                    >
                      Reject signed copy
                    </button>
                  </>
                )}
                {!["withdrawn", "expired"].includes(o.status) && (
                  <button
                    disabled={task.busy}
                    onClick={() => transition(o, "withdrawn")}
                  >
                    Withdraw
                  </button>
                )}
                <button
                  disabled={
                    task.busy ||
                    ["sending", "delivery_unknown"].includes(o.delivery)
                  }
                  onClick={() =>
                    task.run(() =>
                      prepare(
                        "/api/offers/" + o.id + "/resend/preview",
                        {},
                        "Generate a replacement version and withdraw the old offer. Review and send the new version separately.",
                      ),
                    )
                  }
                >
                  Revise offer
                </button>
              </div>
            </>
          )}
          {["sent", "rejected"].includes(o.status) && !proposal && (
            <label className="feature-upload">
              Upload signed copy (PDF, DOCX, PNG or JPEG, up to 10 MB)
              <input
                aria-label="Signed offer"
                type="file"
                accept=".pdf,.docx,.png,.jpg,.jpeg"
                disabled={task.busy}
                onChange={(e) => {
                  upload(o, e.target.files[0]);
                  e.target.value = "";
                }}
              />
            </label>
          )}
          {o.status === "signed_copy_received" && (
            <p>
              Signed copy received. Awaiting HR verification; this does not
              activate the account automatically.
            </p>
          )}
          {o.status === "hr_verified" && <p>HR verified this offer.</p>}
        </article>
      ))}
    </section>
  );
}
export function CompanyConfig({ session, onApplied }) {
  const task = useTask(),
    [text, setText] = useState(""),
    [proposal, setProposal] = useState(null),
    [versions, setVersions] = useState([]),
    [validation, setValidation] = useState(null),
    [result, setResult] = useState(null);
  const load = async () =>
    setVersions(await call("/api/company-config/versions", session));
  useEffect(() => {
    task.run(load);
  }, []);
  const cancel = async () => {
    await call(
      "/api/feature-actions/" + proposal.confirmation_id,
      session,
      "DELETE",
    );
    setProposal(null);
  };
  return (
    <section className="feature-panel">
      <h2>Company configuration</h2>
      <p>
        Only the super admin can configure onboarding. Upload or edit Markdown,
        validate, then review and confirm.
      </p>
      <Notice task={task} />
      <a href="/api/company-config/template">Download template</a>
      <label>
        Upload Markdown
        <input
          type="file"
          accept=".md,.txt"
          disabled={task.busy || !!proposal}
          onChange={(e) => {
            const f = e.target.files[0];
            if (f)
              task.run(async () => {
                if (f.size > 102400) throw new Error("Maximum 100 KB.");
                setText(await f.text());
                setValidation(null);
              });
          }}
        />
      </label>
      <label>
        Configuration Markdown
        <textarea
          className="md-editor"
          value={text}
          disabled={!!proposal}
          onChange={(e) => {
            setText(e.target.value);
            setValidation(null);
          }}
          maxLength={102400}
        />
      </label>
      <div className="feature-buttons">
        <button
          disabled={task.busy || !!proposal || !text}
          onClick={() =>
            task.run(async () =>
              setValidation(
                await call("/api/company-config/validate", session, "POST", {
                  markdown: text,
                }),
              ),
            )
          }
        >
          Validate
        </button>
        <button
          disabled={task.busy || !!proposal || !text}
          onClick={() =>
            task.run(async () =>
              setProposal(
                await call("/api/company-config/preview", session, "POST", {
                  markdown: text,
                }),
              ),
            )
          }
        >
          Review changes
        </button>
      </div>
      {validation && (
        <p>Valid configuration. {validation.warnings.join(" ")}</p>
      )}
      <Confirm
        proposal={proposal}
        task={task}
        cancel={cancel}
        apply={async () => {
          setResult(
            await call("/api/company-config/apply", session, "POST", {
              confirmation_id: proposal.confirmation_id,
            }),
          );
          setProposal(null);
          await load();
          await onApplied();
        }}
      >
        <p>
          Company: {proposal?.company_name}. Owner:{" "}
          {proposal?.owner_invitation?.email}
        </p>
        <pre>{JSON.stringify(proposal?.diff, null, 2)}</pre>
      </Confirm>
      {result && (
        <p>
          Configuration applied.{" "}
          {result.invitations
            ?.map((i) =>
              i.invite_link ? (
                <a key={i.email} href={i.invite_link}>
                  Copy invitation for {i.email}
                </a>
              ) : (
                i.email
              ),
            )
            .map((x, i) => (
              <React.Fragment key={i}>{x} </React.Fragment>
            ))}
        </p>
      )}
      <h3>Version history</h3>
      {versions.map((v) => (
        <div className="feature-buttons" key={v.version}>
          <span>Version {v.version}</span>
          <button
            disabled={task.busy || !!proposal}
            onClick={() => setText(v.markdown)}
          >
            Open
          </button>
          <button
            disabled={task.busy || !!proposal}
            onClick={() =>
              task.run(async () =>
                setProposal(
                  await call(
                    "/api/company-config/rollback/" + v.version + "/preview",
                    session,
                    "POST",
                    {},
                  ),
                ),
              )
            }
          >
            Review rollback
          </button>
        </div>
      ))}
    </section>
  );
}
export function GoogleAccount({ session }) {
  const task = useTask(),
    [proposal, setProposal] = useState(null);
  return (
    <section className="feature-panel">
      <h2>Sign-in options</h2>
      <Notice task={task} />
      <button
        disabled={task.busy}
        onClick={() =>
          task.run(async () => {
            const p = await call("/api/auth/google/link", session, "POST", {});
            window.location.assign(p.url);
          })
        }
      >
        Link Google account
      </button>
      <form
        className="feature-form"
        onSubmit={(e) => {
          e.preventDefault();
          const password = new FormData(e.currentTarget).get("password");
          task.run(async () => {
            await call("/api/auth/password/create", session, "POST", {
              password,
            });
            window.location.assign("/");
          });
        }}
      >
        <label>
          Create a password for a Google-only account
          <input
            name="password"
            type="password"
            minLength={8}
            maxLength={256}
            required
            autoComplete="new-password"
          />
        </label>
        <button disabled={task.busy}>Set password & sign out</button>
      </form>
      <button
        disabled={task.busy || !!proposal}
        onClick={() =>
          task.run(async () =>
            setProposal(
              await call(
                "/api/auth/google/unlink/preview",
                session,
                "POST",
                {},
              ),
            ),
          )
        }
      >
        Unlink Google
      </button>
      <Confirm
        proposal={proposal}
        task={task}
        cancel={async () => {
          await call(
            "/api/feature-actions/" + proposal.confirmation_id,
            session,
            "DELETE",
          );
          setProposal(null);
        }}
        apply={async () => {
          await call("/api/auth/google/unlink/confirm", session, "POST", {
            confirmation_id: proposal.confirmation_id,
          });
          window.location.assign("/");
        }}
      >
        <p>A permitted password must be set first. You will be signed out.</p>
      </Confirm>
    </section>
  );
}
export function InviteLogin({ token }) {
  const task = useTask(),
    [claim, setClaim] = useState(null),
    [retry, setRetry] = useState(0);
  useEffect(() => {
    history.replaceState(null, "", "/login");
    task.run(async () =>
      setClaim(
        await call("/api/auth/invites/validate", null, "POST", { token }),
      ),
    );
  }, [retry]);
  return (
    <LoginLayout><section className="login-card invitation-card">
      <span className="login-kicker">YOU’RE INVITED</span><h1>Your next chapter starts here.</h1>
      <Notice task={task} />
      {claim ? (
        <>
          <p>
            Join {claim.company} as {readable(claim.role)}.
          </p>
          <GoogleButton disabled={task.busy}/><div className="login-divider"><span>or set a password</span></div>
          <form className="login-form"
            onSubmit={(e) => {
              e.preventDefault();
              const password = new FormData(e.currentTarget).get("password");
              task.run(async () => {
                await call("/api/auth/invites/password", claim, "POST", {
                  password,
                });
                window.location.assign("/");
              });
            }}
          >
            <label>
              Or choose a password
              <input
                name="password"
                type="password"
                required
                minLength={8}
                maxLength={256}
                autoComplete="new-password"
              />
            </label>
            <button className="login-submit" disabled={task.busy}>Activate account</button>
          </form>
        </>
      ) : (
        !task.busy && (
          <button onClick={() => setRetry(retry + 1)}>Retry invitation</button>
        )
      )}
      <a href="/">Back to sign in</a>
    </section></LoginLayout>
  );
}
export function PendingOnboarding({ session, features, refresh, logout }) {
  const task = useTask(),
    [person, setPerson] = useState(null),
    [kind, setKind] = useState(""),
    [file, setFile] = useState(null),
    [confirmSubmit, setConfirmSubmit] = useState(false);
  const load = async () => setPerson(await call("/api/onboarding/me", session));
  useEffect(() => {
    task.run(load);
  }, []);
  const flow = person?.workflow || {},
    allowed = [
      ...(flow.allowed_government_types || []),
      ...(flow.allowed_bank_types || []),
    ];
  return (
    <main className="pending-workspace">
      <header>
        <strong>AI.DO · Onboarding</strong>
        <span>{session.user.name}</span>
      </header>
      <section className="feature-panel">
        <h2>Welcome, {session.user.name}</h2>
        <p>
          Your account is awaiting HR verification. Complete your document
          checklist and return your signed offer below.
        </p>
        <Notice task={task} />
        {person && (
          <>
            <h3>Documents · {readable(person.status)}</h3>
            <p>
              {(flow.missing || [])
                .map((m) => (typeof m === "string" ? m : JSON.stringify(m)))
                .join(" · ") || "Your document checklist is complete."}
            </p>
            <p>
              Accepted documents:{" "}
              {allowed.map((k) => labels[k] || k).join(", ")}. Your company
              rules are checked on every upload.
            </p>
            <div className="feature-buttons">
              <label>
                Document type
                <select value={kind} onChange={(e) => setKind(e.target.value)}>
                  <option value="">Choose type</option>
                  {allowed.map((k) => (
                    <option key={k} value={k}>
                      {labels[k] || k}
                    </option>
                  ))}
                </select>
              </label>
              <label>
                Document
                <input
                  type="file"
                  accept=".pdf,.png,.jpg,.jpeg"
                  onChange={(e) => setFile(e.target.files[0])}
                />
              </label>
              <button
                disabled={task.busy || !file || !kind}
                onClick={() =>
                  task.run(async () => {
                    const body = new FormData();
                    body.append("file", file);
                    body.append("document_type", kind);
                    setPerson(
                      await call(
                        "/api/onboarding/me/documents",
                        session,
                        "POST",
                        body,
                      ),
                    );
                    setFile(null);
                  })
                }
              >
                Upload document
              </button>
            </div>
            {person.documents?.map((d) => (
              <p key={d.id}>
                {labels[d.kind] || d.kind}
                <a
                  target="_blank"
                  rel="noopener noreferrer"
                  href={"/api/onboarding/documents/" + d.id + "/preview"}
                >
                  {" "}
                  Preview document
                </a>
              </p>
            ))}
            <button disabled={task.busy} onClick={() => setConfirmSubmit(true)}>
              Submit documents to HR
            </button>
            {confirmSubmit && (
              <div className="feature-confirm">
                <p>Send your current documents for HR review?</p>
                <button
                  disabled={task.busy}
                  onClick={() =>
                    task.run(async () => {
                      setPerson(
                        await call(
                          "/api/onboarding/me/submit",
                          session,
                          "POST",
                          { version: person.version },
                        ),
                      );
                      setConfirmSubmit(false);
                    })
                  }
                >
                  Confirm submission
                </button>
                <button onClick={() => setConfirmSubmit(false)}>Cancel</button>
              </div>
            )}
          </>
        )}
      </section>
      {features.FEATURE_OFFER_LETTER && (
        <Offers session={session} onSessionChange={refresh} />
      )}
      <div className="feature-panel">
        <button disabled={task.busy} onClick={() => task.run(refresh)}>
          Check activation status
        </button>
      </div>
      <button className="logout-button" onClick={logout}>
        Log out
      </button>
    </main>
  );
}
