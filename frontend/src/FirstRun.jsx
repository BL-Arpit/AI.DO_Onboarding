// One editable message, followed by a read-only check before the only write.
import React, { useState } from "react";
import { Mark } from "./ui";
import "./first-run.css";

export default function FirstRun({template, busy, error, send, signOut, close}) {
  const [draft, setDraft] = useState(template || "");
  const [review, setReview] = useState(false);
  return (
    <main className="first-run">
      <section aria-labelledby="setup-title">
        <header><Mark /><strong>AI.DO</strong>
          <button disabled={busy} onClick={close || signOut}>{close ? "Back to chat" : "Sign out"}</button>
        </header>
        <h1 id="setup-title">{review ? "Approve the final structure" : "Company setup"}</h1>
        {template ? <>
          <p>{review ? "Check the people, tables and policies below. Approval saves the structure and queues new invitations." :
            close ? "Add columns or services here. Use account management to remove access." :
            "Complete all six steps in one message. Your workspace opens after approval."}</p>
          <form onSubmit={event => {event.preventDefault(); if (review) send(draft); else setReview(true);}}>
            <textarea key={String(review)} aria-label="Company setup message" value={draft} maxLength={16000}
              onChange={event => setDraft(event.target.value)} readOnly={busy || review} required />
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
