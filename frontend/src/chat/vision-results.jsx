// Render runtime cards and submit explicit review decisions.
import React, { useState } from "react";
import { runtimeRequest } from "../shared/api";
/** Identify fields that should stay out of the user-facing result. */
const internal = (key, value) =>
  ["id", "owner", "entity", "version", "archived"].includes(key) ||
  (/(?:_id|_by|_maker)$/.test(key) && /^(?:[a-f0-9]{32}|[a-f0-9]{8}-(?:[a-f0-9]{4}-){3}[a-f0-9]{12})$/i.test(value));

/** Format a result value for display. */
const text = (v) =>
  typeof v === "object" ? JSON.stringify(v) : String(v ?? "");
/** Present structured results and available review actions. */
export function RuntimeResult({ data, csrf, onSaved, openSheet, onExpired }) {
  const [done, setDone] = useState(data?.status || null),
    [busy, setBusy] = useState(false),
    [error, setError] = useState("");
  const [expired, setExpired] = useState(false);
  React.useEffect(() => {
    if (!data?.expires || done) return;
    const timer = setTimeout(
      () => setExpired(true),
      Math.max(0, data.expires * 1000 - Date.now()),
    );
    return () => clearTimeout(timer);
  }, [data?.expires, done]);
  if (Array.isArray(data))
    return (
      <>
        {data.map((card, i) => (
          <RuntimeResult
            key={card.token || card.id || i}
            data={card}
            csrf={csrf}
            onSaved={onSaved}
            openSheet={openSheet}
            onExpired={onExpired}
          />
        ))}
      </>
    );
  if (!data) return null;
  if (data.type === "sheet" || data.type === "employee_panel")
    return (
      <button
        className="sheet-link"
        onClick={() => openSheet(data.id || "employees")}
      >
        {data.type === "sheet" ? "Open spreadsheet" : "Open employee table"} ↗
      </button>
    );
  /** Submit the review decision and handle the server response. */
  async function apply(verb) {
    setBusy(true);
    setError("");
    try {
      const result = await runtimeRequest(
        "/api/actions/" + encodeURIComponent(data.token) + "/" + verb,
        { method: "POST", body: {}, csrf },
      );
      setDone(result.status);
      if (onSaved) await onSaved(result.configuration_changed);
    } catch (e) {
      if (e.status === 401) return onExpired?.();
      setError(
        e.status === 409
          ? "Review changed or expired. Request a fresh proposal."
          : e.message,
      );
    } finally {
      setBusy(false);
    }
  }
  const savedLabel = data.invite ? "Account created · Invitation queued" : "Changes saved";
  if (data.type === "action_proposal")
    return (
      <section className="result-card vision-runtime-result">
        <div className="card-heading">
          <h3>
            {done === "completed"
              ? savedLabel
              : done === "cancelled"
                ? "Cancelled"
                : "Review before confirming"}
          </h3>
        </div>
        {!done && (
          <>
            {data.invite ? (
              <p><strong>{data.invite.name}</strong> · {data.invite.role}<br/>{data.invite.email}</p>
            ) : <ol>
              {data.steps.map((step, i) => (
                <li key={i}>
                  {step.action.replaceAll(".", " ")}
                  {step.target && <strong> · {step.target}</strong>}
                  {step.changes?.map(({ field, before, after }) => (
                    <p key={field}>
                      {field}: {text(before)} → {text(after)}
                    </p>
                  ))}
                  {!step.changes?.length &&
                    data.dry_run?.[i]?.sample?.map((row, n) => (
                      <p key={n}>{row.name || row.id || "Selected record"}</p>
                    ))}
                </li>
              ))}
            </ol>}
            {data.expires && (
              <small>
                {expired
                  ? "Expired. Request a fresh proposal."
                  : "Expires " +
                    new Date(data.expires * 1000).toLocaleTimeString()}
              </small>
            )}
            <div className="card-actions">
              <button
                className="btn primary"
                disabled={busy || expired}
                onClick={() => apply("confirm")}
              >
                Confirm
              </button>
              <button
                className="btn"
                disabled={busy || expired}
                onClick={() => apply("cancel")}
              >
                Cancel
              </button>
            </div>
          </>
        )}
        {error && <p role="alert">{error}</p>}
      </section>
    );
  if (data.type === "runtime_table" && !(data.rows || []).length) return null;
  if (data.type === "runtime_table") {
    const columns =
      (data.columns || [...new Set(data.rows.flatMap(Object.keys))]).filter(
        (k) => !data.rows.some((row) => internal(k, row[k])),
      );
    return (
      <section className="result-card vision-runtime-result">
        <h3>{data.title || "Records"}</h3>
        <div style={{ overflowX: "auto" }}>
          <table>
            <thead>
              <tr>
                {columns.map((k) => (
                  <th key={k}>{k.replaceAll("_", " ")}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {(data.rows || []).map((row, i) => (
                <tr key={row.id || i}>
                  {columns.map((k) => (
                    <td key={k}>{text(row[k])}</td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
    );
  }
  if (data.type === "runtime_record")
    return (
      <section className="result-card vision-runtime-result">
        <h3>{data.record?.name || "Record"}</h3>
        <dl>
          {Object.entries(data.record || {})
            .filter(([k, v]) => !internal(k, v))
            .map(([k, v]) => (
              <div key={k}>
                <dt>{k.replaceAll("_", " ")}</dt>
                <dd>{text(v)}</dd>
              </div>
            ))}
        </dl>
      </section>
    );
  if (data.type === "runtime_artifact")
    return (
      <section className="result-card">
        <a className="btn" href={data.href}>
          {data.title || "Download file"}
        </a>
      </section>
    );
  if (data.type === "action_result" || data.status === "completed")
    return (
      <section className="result-card">
        <h3>
          {data.status === "completed"
            ? savedLabel
            : data.status === "cancelled"
              ? "Cancelled"
              : data.status === "expired"
                ? "Review expired"
                : "Earlier result"}
        </h3>
        {data.invite && <p>{data.invite.name} · {data.invite.role} · {data.invite.email}</p>}
        {data.artifact && <RuntimeResult data={data.artifact} />}
        {data.message && <p>{data.message}</p>}
      </section>
    );
  return (
    <section className="result-card">
      <h3>{data.title || "Result"}</h3>
      {data.message && <p>{data.message}</p>}
      {data.fields && (
        <dl>
          {Object.entries(data.fields).filter(([k, v]) => !internal(k, v)).map(([k, v]) => (
            <div key={k}>
              <dt>{k}</dt>
              <dd>{text(v)}</dd>
            </div>
          ))}
        </dl>
      )}
    </section>
  );
}
