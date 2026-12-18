// Render runtime cards and submit explicit review decisions.
import React, { useState } from "react";
import { runtimeRequest } from "./vision-transport";
const text = (v) =>
  typeof v === "object" ? JSON.stringify(v) : String(v ?? "");
export function RuntimeResult({ data, csrf, onSaved }) {
  const [done, setDone] = useState(data?.status || null),
    [busy, setBusy] = useState(false),
    [error, setError] = useState("");
  if (Array.isArray(data))
    return (
      <>
        {data.map((card, i) => (
          <RuntimeResult
            key={card.token || card.id || i}
            data={card}
            csrf={csrf}
            onSaved={onSaved}
          />
        ))}
      </>
    );
  if (!data) return null;
  async function apply(verb) {
    setBusy(true);
    setError("");
    try {
      const result = await runtimeRequest(
        "/api/actions/" + encodeURIComponent(data.token) + "/" + verb,
        { method: "POST", body: {}, csrf },
      );
      setDone(result.status);
      if (onSaved) await onSaved();
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  }
  if (data.type === "action_proposal")
    return (
      <section className="result-card vision-runtime-result">
        <div className="card-heading">
          <h3>
            {done === "completed"
              ? "Changes saved"
              : done === "cancelled"
                ? "Cancelled"
                : "Review before confirming"}
          </h3>
        </div>
        {!done && (
          <>
            <ol>
              {data.steps.map((step, i) => (
                <li key={i}>
                  {step.action.replaceAll(".", " ")}
                  {data.dry_run?.[i]?.sample?.map((row, n) => (
                    <p key={n}>{row.name || row.id || "Selected record"}</p>
                  ))}
                </li>
              ))}
            </ol>
            <div className="card-actions">
              <button
                className="btn primary"
                disabled={busy}
                onClick={() => apply("confirm")}
              >
                Confirm
              </button>
              <button
                className="btn"
                disabled={busy}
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
      data.columns ||
      [...new Set((data.rows || []).flatMap((r) => Object.keys(r)))].filter(
        (k) => !["owner", "entity", "archived"].includes(k),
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
        {data.download && (
          <a className="btn" href={data.download}>
            Download
          </a>
        )}
      </section>
    );
  }
  if (data.type === "runtime_record")
    return (
      <section className="result-card vision-runtime-result">
        <h3>{data.record?.name || "Record"}</h3>
        <dl>
          {Object.entries(data.record || {})
            .filter(([k]) => !["owner", "entity"].includes(k))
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
            ? "Changes saved"
            : data.status === "cancelled"
              ? "Cancelled"
              : "Earlier result"}
        </h3>
        {data.message && <p>{data.message}</p>}
      </section>
    );
  return (
    <section className="result-card">
      <h3>{data.title || "Result"}</h3>
      {data.message && <p>{data.message}</p>}
      {data.fields && (
        <dl>
          {Object.entries(data.fields).map(([k, v]) => (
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
