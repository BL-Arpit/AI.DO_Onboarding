// One editable message, followed by a read-only check before the only write.
import React, { useState } from "react";
import { Mark } from "./ui";
import "./first-run.css";

export default function FirstRun({template, busy, error, generate, send, signOut, close}) {
  const [draft, setDraft] = useState(template || "");
  const [writing, setWriting] = useState(true);
  const [description, describe] = useState("");
  const [changes, setChanges] = useState([]);
  const [review, setReview] = useState(false);
  return (
    <main className="first-run">
      <section aria-labelledby="setup-title">
        <header><Mark /><strong>AI.DO</strong>
          <button disabled={busy} onClick={close || signOut}>{close ? "Back to chat" : "Sign out"}</button>
        </header>
        <h1 id="setup-title">{review ? "Approve the final structure" : "Company setup"}</h1>
        {template && writing ? <>
          <p>{close ? "Describe what you need to track next. Existing tables and records stay in place." :
            "Paste your company Markdown or describe the company, owners, HR team, verifiers and what you need to track. AI.DO will propose the tables and fields."}</p>
          <form onSubmit={event => {
            event.preventDefault();
            generate(description, result => {
              setDraft(result.markdown);
              setChanges(result.changes);
              setWriting(false);
            });
          }}>
            <textarea aria-label="Business requirements" value={description} maxLength={12000}
              placeholder="For example, we issue laptops to employees. Track the serial number, cost, issue date and whether each laptop has been returned."
              onChange={event => describe(event.target.value)} readOnly={busy} required/>
            <footer>
              <button type="button" disabled={busy} onClick={() => setWriting(false)}>
                {close ? "Edit current configuration" : "Use setup template"}
              </button>
              <button type="submit" disabled={busy || !description.trim()}>{busy ? "Designing…" : "Generate structure"}</button>
            </footer>
          </form>
          <small>This description and schema metadata go to the configured model. Leave out secrets and employee files. No database changes until approval.</small>
        </> : template ? <>
          {!review && <button type="button" disabled={busy} onClick={() => setWriting(true)}>Back to requirements</button>}
          {changes.length > 0 && <details><summary>Proposed additions ({changes.length})</summary>
            <ul>{changes.map(item => <li key={item}>{item}</li>)}</ul>
          </details>}
          <p>{review ? "Check the people, tables and policies below. Approval saves the structure and queues new invitations." :
            close ? "Add columns or services here. Use account management to remove access." :
            "Complete all six steps in one message. Your workspace opens after approval."}</p>
          <form onSubmit={event => {event.preventDefault(); if (review) send(draft); else setReview(true);}}>
            <textarea key={String(review)} aria-label="Company setup message" value={draft} maxLength={16000}
              onChange={event => {setDraft(event.target.value); setChanges([]);}} readOnly={busy || review} required />
            <footer>
              {review ? <button type="button" disabled={busy} onClick={() => setReview(false)}>Edit</button> :
                <span>No email is sent during review.</span>}
              <button type="submit" disabled={busy || !draft.trim()}>
                {busy ? "Saving…" : review ? "Approve and save" : "Review structure"}
              </button>
            </footer>
          </form>
        </> : <>
          <p>Your administrator needs to finish company setup before you can use this workspace.</p>
          <button onClick={() => window.location.reload()}>Check again</button>
        </>}
        {error && <p role="alert">{error}</p>}
      </section>
    </main>
  );
}
