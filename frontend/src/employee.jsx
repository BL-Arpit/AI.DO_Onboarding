// Display employee profiles, evidence requirements and document previews.
import React from "react";
import { useState, useEffect } from "react";
import { X, ChevronLeft, ChevronRight, FileText, Check } from "lucide-react";
import { TYPES, formValues, Btn, Field, ErrorLine, Card, Badge } from "./ui";
export function Person({ person, role, busy, send }) {
  const [editing, setEditing] = useState(false);
  const [correctionError, setCorrectionError] = useState("");
  const [previewDoc, setPreviewDoc] = useState(null);
  if (!person) return null;
  return (
    <Card>
      <div className="card-heading">
        <span className="person-avatar">{person.name?.[0]}</span>
        <div className="person-title">
          <h3>{person.name}</h3>
          <small>{person.email}</small>
        </div>
        <Badge status={person.status} />
      </div>
      <dl className="detail-grid">
        {[
          ["Phone", person.phone],
          ["Client", person.client],
          ["Track", person.track],
        ]
          .filter(([, v]) => v)
          .map(([k, v]) => (
            <div key={k}>
              <dt>{k}</dt>
              <dd>{v}</dd>
            </div>
          ))}
      </dl>
      {person.workflow && (
        <section className="onboarding-guide" aria-label="Onboarding steps">
          <ol className="journey">
            <li
              className={person.workflow.ready_to_submit ? "done" : "current"}
            >
              1. Upload documents
            </li>
            <li
              className={
                person.status === "submitted" || person.status === "onboarded"
                  ? "done"
                  : ""
              }
            >
              2. Submit to HR
            </li>
            <li
              className={
                person.status === "onboarded"
                  ? "done"
                  : person.status === "submitted"
                    ? "current"
                    : ""
              }
            >
              3. HR review
            </li>
          </ol>
          <div className="requirement-list">
            {[
              [
                "Government documents",
                person.workflow.minimum_government,
                person.workflow.government_types,
                person.workflow.allowed_government_types,
              ],
              [
                "Bank proof",
                person.workflow.minimum_bank,
                person.workflow.bank_types,
                person.workflow.allowed_bank_types,
              ],
            ].map(([label, minimum, received, allowed]) => (
              <div className="requirement" key={label}>
                <strong>{label}</strong>
                <span>
                  {minimum
                    ? `${received.length} of ${minimum} received`
                    : "Not required by your company"}
                </span>
                <small>
                  {minimum
                    ? minimum === (allowed || []).length
                      ? "Upload each document below"
                      : `Choose ${minimum} different types below`
                    : (allowed || []).length
                      ? "Optional accepted documents"
                      : "No bank document needs to be uploaded."}
                </small>
                <ul className="document-requirements">
                  {(allowed || []).map((k) => (
                    <li key={k}>
                      <span>{TYPES[k] || k}</span>
                      <em>
                        {received.includes(k)
                          ? "Received"
                          : minimum
                            ? "Not uploaded"
                            : "Optional"}
                      </em>
                    </li>
                  ))}
                </ul>
              </div>
            ))}
          </div>
          <p className="next-step">
            {person.status === "submitted"
              ? "Submitted to HR. Wait for review; uploading is complete."
              : person.status === "onboarded"
                ? "HR approved onboarding."
                : person.workflow.ready_to_submit
                  ? "Documents received. Check the details, then submit your application to HR."
                  : "Upload the missing accepted documents using + → Upload document. Each required document must be a different type."}
          </p>
          {role === "employee" && person.status === "draft" && (
            <div className="card-actions">
              <Btn
                disabled={busy}
                onClick={() =>
                  send("How do I upload documents?", { action: "upload" })
                }
              >
                Upload guidance
              </Btn>
              <Btn
                primary
                disabled={busy || !person.workflow.ready_to_submit}
                onClick={() => send("Submit to HR", { action: "submit" })}
              >
                Submit to HR
              </Btn>
            </div>
          )}
        </section>
      )}
      <div className="document-list">
        {person.documents
          ?.filter(
            (doc, i, docs) =>
              !docs.slice(i + 1).some((other) => other.kind === doc.kind),
          )
          .map((doc) => (
            <button
              key={doc.id}
              disabled={busy}
              onClick={() =>
                setPreviewDoc(previewDoc?.id === doc.id ? null : doc)
              }
            >
              <span className="file-icon">
                <FileText size={17} />
              </span>
              <span>
                <strong>{TYPES[doc.kind] || doc.kind}</strong>
                <small>
                  Uploaded ·{" "}
                  {doc.extraction?.status === "success"
                    ? "Fields extracted"
                    : "Check extracted details"}{" "}
                  · Preview
                </small>
              </span>
              <ChevronRight size={16} />
            </button>
          ))}
      </div>
      {previewDoc?.extraction?.extracted_data && (
        <div className="extracted-fields">
          <h4>Details read from this document</h4>
          <dl className="detail-grid">
            {Object.entries(previewDoc.extraction.extracted_data)
              .filter(
                ([, v]) => v !== null && v !== "" && typeof v !== "object",
              )
              .map(([key, value]) => (
                <div key={key}>
                  <dt>{key.replaceAll("_", " ")}</dt>
                  <dd>{String(value)}</dd>
                </div>
              ))}
          </dl>
          <p className="muted">
            Check these details against your document. If they are incorrect,
            ask HR for help.
          </p>
        </div>
      )}
      {previewDoc && (
        <DocumentPreview
          key={previewDoc.id}
          doc={previewDoc}
          onClose={() => setPreviewDoc(null)}
        />
      )}
      {role === "employee" && (
        <>
          <Btn disabled={busy} onClick={() => setEditing(!editing)}>
            Request a correction
          </Btn>
          {editing && (
            <form
              className="form-fields compact-edit"
              onSubmit={(e) => {
                e.preventDefault();
                const v = formValues(e.currentTarget);
                const changes = Object.fromEntries(
                  Object.entries(v).filter(
                    ([k, value]) => value !== String(person[k] ?? ""),
                  ),
                );
                if (!Object.keys(changes).length) {
                  setCorrectionError(
                    "Change at least one detail before requesting a correction.",
                  );
                  return;
                }
                setCorrectionError("");
                send("Request a profile correction", {
                  action: "request_hr",
                  payload: {
                    message: "Please review my contact details.",
                    fields: changes,
                  },
                });
              }}
            >
              <Field
                name="name"
                label="Full name"
                defaultValue={person.name}
                required
              />
              <Field
                name="phone"
                label="Phone"
                defaultValue={person.phone}
                required
              />
              <Field
                name="email"
                type="email"
                label="Email address"
                defaultValue={person.email}
                required
              />
              <button className="btn primary" disabled={busy}>
                Review correction request
              </button>
              <ErrorLine text={correctionError} />
            </form>
          )}
        </>
      )}
      {role === "hr_admin" && person.status === "submitted" && (
        <div className="card-actions">
          <Btn
            primary
            disabled={busy}
            onClick={() =>
              send("Onboard " + person.email, { action: "onboard" })
            }
          >
            <Check size={15} />
            Approve onboarding
          </Btn>
          <Btn
            disabled={busy}
            onClick={() => send("Reopen " + person.email, { action: "reopen" })}
          >
            Request correction
          </Btn>
        </div>
      )}
      {role === "hr_admin" &&
        person.status !== "submitted" &&
        person.status !== "onboarded" && (
          <p className="muted">
            Awaiting the employee’s submission. HR approval is available after
            they choose Submit to HR.
          </p>
        )}
      {role === "hr_admin" && (
        <details className="quiet-details">
          <summary>More actions</summary>
          <Btn
            disabled={busy}
            onClick={() =>
              send("Offboard " + person.email, { action: "offboard" })
            }
          >
            Offboard employee
          </Btn>
        </details>
      )}
    </Card>
  );
}
export function DocumentPreview({ doc, onClose }) {
  const [page, setPage] = useState(1),
    [pages, setPages] = useState(1),
    [image, setImage] = useState(null),
    [error, setError] = useState(""),
    [loading, setLoading] = useState(true);
  useEffect(() => {
    const controller = new AbortController();
    let url;
    setLoading(true);
    setError("");
    fetch("/api/onboarding/documents/" + doc.id + "/preview?page=" + page, {
      credentials: "same-origin",
      signal: controller.signal,
    })
      .then(async (response) => {
        if (!response.ok) {
          const value = await response.json();
          throw new Error(value.detail || "Preview unavailable.");
        }
        const blob = await response.blob();
        if (controller.signal.aborted) return;
        url = URL.createObjectURL(blob);
        setImage(url);
        setPages(Number(response.headers.get("X-Page-Count")) || 1);
      })
      .catch((e) => {
        if (e.name !== "AbortError") setError(e.message);
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false);
      });
    return () => {
      controller.abort();
      if (url) URL.revokeObjectURL(url);
    };
  }, [doc.id, page]);
  return (
    <section className="inline-document" aria-label="Document preview">
      <div className="preview-toolbar">
        <span>{TYPES[doc.kind] || doc.kind}</span>
        <button
          className="icon-button"
          aria-label="Close document preview"
          onClick={onClose}
        >
          <X size={16} />
        </button>
      </div>
      <div className="preview-surface">
        {loading ? (
          <p className="muted">Loading preview…</p>
        ) : error ? (
          <ErrorLine text={error} />
        ) : (
          <img src={image} alt={(TYPES[doc.kind] || doc.kind) + " original"} />
        )}
      </div>
      {pages > 1 && (
        <div className="inline-pagination">
          <Btn
            disabled={loading || page <= 1}
            onClick={() => setPage(page - 1)}
          >
            <ChevronLeft size={15} />
            Previous
          </Btn>
          <span>
            {page} / {pages}
          </span>
          <Btn
            disabled={loading || page >= pages}
            onClick={() => setPage(page + 1)}
          >
            Next
            <ChevronRight size={15} />
          </Btn>
        </div>
      )}
    </section>
  );
}
