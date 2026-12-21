// Keep the first chat focused on a single, editable setup message.
import React, { useState } from "react";
import { Mark } from "./ui";
import "./first-run.css";

export default function FirstRun({template, busy, error, send, signOut}) {
  const [draft, setDraft] = useState(template || "");
  return (
    <main className="first-run">
      <section aria-labelledby="setup-title">
        <header><Mark /><strong>AI.DO</strong>
          <button disabled={busy} onClick={signOut}>Sign out</button>
        </header>
        <h1 id="setup-title">Set up your workspace</h1>
        {template ? <>
          <p>Edit this message before sending. Chat and uploads will unlock once the company and accounts are saved.</p>
          <form onSubmit={event => {event.preventDefault(); send(draft);}}>
            <textarea aria-label="Company setup message" value={draft} maxLength={16000}
              onChange={event => setDraft(event.target.value)} readOnly={busy} required />
            <footer>
              <span>New accounts will receive email invitations.</span>
              <button type="submit" disabled={busy || !draft.trim()}>
                {busy ? "Saving…" : "Confirm setup and invite"}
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
