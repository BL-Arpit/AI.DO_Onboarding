import React, { useEffect, useRef, useState } from "react";
import { createRoot } from "react-dom/client";
import "./style.css";
const pretty = (value) => JSON.stringify(value, null, 2);
const title = (value) => String(value).replaceAll("_", " ");
export function SchemaInput({
  name,
  schema,
  value,
  onChange,
  required = false,
}) {
  if (schema.enum)
    return (
      <label>
        {title(name)}
        <select
          aria-label={name}
          required={required}
          value={value ?? ""}
          onChange={(e) => onChange(e.target.value)}
        >
          <option value="">Choose</option>
          {schema.enum.map((v) => (
            <option key={String(v)} value={v}>
              {String(v)}
            </option>
          ))}
        </select>
      </label>
    );
  if (schema.type === "object" && schema.properties)
    return (
      <fieldset>
        <legend>{title(name)}</legend>
        {Object.entries(schema.properties).map(([key, spec]) => (
          <SchemaInput
            key={key}
            name={key}
            schema={spec}
            value={value?.[key]}
            required={schema.required?.includes(key)}
            onChange={(v) => onChange({ ...value, [key]: v })}
          />
        ))}
      </fieldset>
    );
  if (schema.type === "object" || schema.type === "array")
    return (
      <label>
        {title(name)} (JSON)
        <textarea
          aria-label={name}
          required={required}
          value={
            typeof value === "string"
              ? value
              : pretty(value ?? (schema.type === "array" ? [] : {}))
          }
          onChange={(e) => onChange(e.target.value)}
          rows="5"
        />
      </label>
    );
  if (schema.type === "boolean")
    return (
      <label className="check">
        <input
          aria-label={name}
          type="checkbox"
          checked={!!value}
          onChange={(e) => onChange(e.target.checked)}
        />
        {title(name)}
      </label>
    );
  return (
    <label>
      {title(name)}
      {required ? " *" : ""}
      <input
        aria-label={name}
        required={required}
        type={
          schema.format === "email"
            ? "email"
            : schema.format === "date"
              ? "date"
              : ["number", "integer"].includes(schema.type)
                ? "number"
                : "text"
        }
        value={value ?? ""}
        min={schema.minimum}
        max={schema.maximum}
        minLength={schema.minLength}
        maxLength={schema.maxLength}
        onChange={(e) =>
          onChange(
            ["number", "integer"].includes(schema.type) && e.target.value !== ""
              ? Number(e.target.value)
              : e.target.value,
          )
        }
      />
    </label>
  );
}
export function parseInput(value, schema) {
  if (schema.type === "array" && typeof value === "string")
    return JSON.parse(value);
  if (schema.type === "object") {
    if (typeof value === "string") return JSON.parse(value);
    return Object.fromEntries(
      Object.entries(value || {}).map(([key, v]) => [
        key,
        parseInput(v, schema.properties?.[key] || {}),
      ]),
    );
  }
  return value;
}
export function Proposal({ card, onDecide, busy }) {
  return (
    <section className="card">
      <h3>{card.title || "Review change"}</h3>
      <pre>{pretty(card.changes)}</pre>
      {card.result ? (
        <p>
          {card.result === "confirm"
            ? "Changes saved"
            : card.result === "expired"
              ? "Expired"
              : "Cancelled"}
        </p>
      ) : (
        <div className="row">
          <button disabled={busy} onClick={() => onDecide(card, "confirm")}>
            Confirm
          </button>
          <button disabled={busy} onClick={() => onDecide(card, "cancel")}>
            Cancel
          </button>
        </div>
      )}
    </section>
  );
}
export function Card({ card, onDecide, onOpen, busy }) {
  if (card.kind === "proposal")
    return <Proposal {...{ card, onDecide, busy }} />;
  if (card.kind === "artifact")
    return (
      <section className="card">
        <a href={card.href}>{card.title}</a>
      </section>
    );
  if (card.kind === "upload")
    return (
      <section className="card">
        <h3>{card.title}</h3>
        <p>
          Upload ID: <code>{card.id}</code>
        </p>
        <p>Ready for the agent to inspect. OCR text is unverified.</p>
        <details>
          <summary>Preview</summary>
          <pre>{card.text}</pre>
        </details>
      </section>
    );
  if (card.kind === "table") {
    const columns =
      card.columns ||
      [...new Set((card.rows || []).flatMap(Object.keys))]
        .filter((k) => !["entity", "owner", "archived"].includes(k))
        .slice(0, 10);
    return (
      <section className="card">
        <h3>{card.title}</h3>
        {card.download && <a href={card.download}>Download Excel</a>}
        <div className="table-scroll">
          <table>
            <thead>
              <tr>
                {columns.map((c) => (
                  <th key={c}>{title(c)}</th>
                ))}
                <th />
              </tr>
            </thead>
            <tbody>
              {(card.rows || []).map((r, i) => (
                <tr key={r.id || i}>
                  {columns.map((c) => (
                    <td key={c}>
                      {typeof r[c] === "object"
                        ? JSON.stringify(r[c])
                        : String(r[c] ?? "")}
                    </td>
                  ))}
                  <td>
                    {r.id && (r.entity || card.entity) && (
                      <button
                        onClick={() => onOpen(r.entity || card.entity, r.id)}
                      >
                        Open
                      </button>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        {!card.rows?.length && <p>No matching records.</p>}
      </section>
    );
  }
  if (card.kind === "record")
    return (
      <section className="card">
        <h3>
          {card.record.name || card.record.employee_name || "Saved record"}
        </h3>
        <pre>{pretty(card.record)}</pre>
        {Object.values(card.record)
          .flatMap((v) => (Array.isArray(v) ? v : []))
          .filter((v) => v?.filename && v?.id)
          .map((f) => (
            <p key={f.id}>
              <a href={"/api/files/" + f.id}>Download {f.filename}</a>
            </p>
          ))}
        {Object.entries(card.record)
          .filter(
            ([k, v]) =>
              typeof v === "string" && ["blob_id", "signed_blob"].includes(k),
          )
          .map(([k, v]) => (
            <p key={k}>
              <a href={"/api/files/" + v}>Download {title(k)}</a>
            </p>
          ))}
        {card.related && (
          <details>
            <summary>Related records</summary>
            <pre>{pretty(card.related)}</pre>
          </details>
        )}
      </section>
    );
  return null;
}
export function App() {
  const [session, setSession] = useState(null),
    [schema, setSchema] = useState(null),
    [threads, setThreads] = useState([]),
    [thread, setThread] = useState(null),
    [feed, setFeed] = useState([]),
    [text, setText] = useState(""),
    [busy, setBusy] = useState(false),
    [error, setError] = useState(""),
    [mode, setMode] = useState("chat"),
    [op, setOp] = useState(""),
    [input, setInput] = useState({}),
    [settings, setSettings] = useState(null),
    [configText, setConfigText] = useState(""),
    [history, setHistory] = useState([]),
    [drag, setDrag] = useState(false),
    [invite, setInvite] = useState(null);
  const bottom = useRef(null),
    fileInput = useRef(null);
  async function api(url, body, csrfOverride) {
    const response = await fetch(url, {
      method: body === undefined ? "GET" : "POST",
      headers: {
        "Content-Type": "application/json",
        ...(csrfOverride || session?.csrf
          ? { "X-CSRF-Token": csrfOverride || session.csrf }
          : {}),
      },
      ...(body === undefined ? {} : { body: JSON.stringify(body) }),
    });
    const data = await response.json();
    if (!response.ok) {
      if (response.status === 401 && url !== "/api/auth/login")
        setSession(null);
      throw Error(data.error || "Request failed.");
    }
    return data;
  }
  async function act(fn) {
    setError("");
    setBusy(true);
    try {
      await fn();
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  }
  async function refresh() {
    const s = await api("/api/auth/session");
    if (session?.user.tenant && session.user.tenant !== s.user.tenant) {
      setThread(null);
      setFeed([]);
    }
    setSession(s);
    if (!s.user.must_change) {
      setSchema(await api("/api/schema"));
      setThreads(await api("/api/threads"));
    }
    return s;
  }
  useEffect(() => {
    const token = new URLSearchParams(window.location.search).get("invite");
    if (token) {
      window.history.replaceState(null, "", "/");
      api("/api/invite/exchange", { token })
        .then(setInvite)
        .catch((e) => setError(e.message));
    } else refresh().catch(() => {});
  }, []);
  useEffect(() => {
    bottom.current?.scrollIntoView?.({ behavior: "smooth" });
  }, [feed]);
  function addCard(card) {
    setFeed((f) => [...f, { role: "assistant", content: "", cards: [card] }]);
    setMode("chat");
  }
  async function invoke(name, args = {}) {
    const result = await api("/api/tools", { name, arguments: args });
    if (result.ui) addCard(result.ui);
    return result;
  }
  async function decide(card, choice) {
    const applied = await api("/api/proposals/" + card.id + "/" + choice, {});
    setFeed((f) =>
      f.map((m) => ({
        ...m,
        cards: m.cards?.map((c) =>
          c.id === card.id
            ? { ...c, result: choice, changes: applied.changes || c.changes }
            : c,
        ),
      })),
    );
    await refresh();
  }
  async function newThread() {
    const t = await api("/api/threads", {});
    setThread(t.id);
    setFeed([]);
    setMode("chat");
    setThreads(await api("/api/threads"));
    return t.id;
  }
  async function loadThread(id) {
    const t = await api("/api/threads/" + id);
    setThread(id);
    setFeed(t.messages);
    setMode("chat");
  }
  async function send(e) {
    e.preventDefault();
    if (!text.trim() || busy) return;
    const value = text;
    setText("");
    await act(async () => {
      const key = thread || (await newThread());
      setFeed((f) => [...f, { role: "user", content: value, cards: [] }]);
      const result = await api("/api/threads/" + key + "/turn", {
        text: value,
      });
      setFeed((f) => [
        ...f,
        {
          role: "assistant",
          content: result.answer,
          cards: result.cards || [],
        },
      ]);
      setThreads(await api("/api/threads"));
    });
  }
  async function upload(file) {
    if (!file) return;
    await act(async () => {
      if (file.size > 10 * 1024 * 1024) throw Error("Use a file within 10 MB.");
      const base64 = await new Promise((resolve, reject) => {
        const r = new FileReader();
        r.onload = () => resolve(r.result.split(",")[1]);
        r.onerror = reject;
        r.readAsDataURL(file);
      });
      const r = await api("/api/uploads", { filename: file.name, base64 });
      addCard(r.ui);
      setText(`Inspect uploaded file ${r.id} and help me with it.`);
    });
  }
  const values = (e) => Object.fromEntries(new FormData(e.currentTarget));
  if (invite)
    return (
      <main className="login">
        <h1>Join your workspace</h1>
        <p>
          {invite.email} · {title(invite.role)}
        </p>
        <form
          onSubmit={(e) => {
            e.preventDefault();
            const b = values(e);
            act(async () => {
              const s = await api("/api/invite/activate", b, invite.csrf);
              setSession(s);
              setInvite(null);
              await refresh();
            });
          }}
        >
          <label>
            Choose a password
            <input type="password" name="password" minLength="12" required />
          </label>
          <button disabled={busy}>Activate account</button>
        </form>
        <p>
          <a href="/api/auth/google/start">Activate with Google</a>
        </p>
        {error && <p role="alert">{error}</p>}
      </main>
    );
  if (!session)
    return (
      <main className="login">
        <h1>AI.DO</h1>
        <p>Agentic workspace</p>
        <form
          onSubmit={(e) => {
            e.preventDefault();
            const b = values(e);
            act(async () => {
              const s = await api("/api/auth/login", b);
              setSession(s);
              await refresh();
            });
          }}
        >
          <label>
            Email
            <input aria-label="Email" name="email" type="email" required />
          </label>
          <label>
            Password
            <input
              aria-label="Password"
              name="password"
              type="password"
              required
            />
          </label>
          <button disabled={busy}>Sign in</button>
        </form>
        <p>
          <a href="/api/auth/google/start">Sign in with Google</a>
        </p>
        {error && <p role="alert">{error}</p>}
      </main>
    );
  if (session.user.must_change || mode === "password")
    return (
      <main className="login">
        <h1>Set your password</h1>
        <form
          onSubmit={(e) => {
            e.preventDefault();
            const b = values(e);
            act(async () => {
              await api("/api/auth/password", b);
              setSession(null);
              setMode("chat");
              setFeed([]);
            });
          }}
        >
          <label>
            Current password
            <input
              type="password"
              name="current"
              required={session.user.has_password !== false}
            />
          </label>
          <label>
            New password
            <input type="password" name="password" minLength="12" required />
          </label>
          <button disabled={busy}>Save password</button>
        </form>
        {error && <p role="alert">{error}</p>}
      </main>
    );
  const selected = schema?.operations.find((s) => s.id === op);
  return (
    <div
      className="workspace"
      onDragOver={(e) => {
        e.preventDefault();
        setDrag(true);
      }}
      onDragLeave={(e) => {
        if (!e.currentTarget.contains(e.relatedTarget)) setDrag(false);
      }}
      onDrop={(e) => {
        e.preventDefault();
        setDrag(false);
        upload(e.dataTransfer.files[0]);
      }}
    >
      {drag && <div className="drop-target">Drop a file to attach it</div>}
      <aside>
        <h1>AI.DO</h1>
        <button disabled={busy} onClick={() => act(newThread)}>
          New conversation
        </button>
        <button onClick={() => setMode("chat")}>Conversation</button>
        <button onClick={() => setMode("tools")}>Workspace tools</button>
        {schema?.operations.some((o) => o.id === "configuration.publish") && (
          <button
            onClick={() =>
              act(async () => {
                const s = await api("/api/config");
                setSettings(s);
                setConfigText(pretty(s.config));
                setHistory(await api("/api/config/history"));
                setMode("settings");
              })
            }
          >
            Company settings
          </button>
        )}
        <nav>
          {threads.map((t) => (
            <button
              key={t.id}
              className={thread === t.id ? "active" : ""}
              onClick={() => act(() => loadThread(t.id))}
            >
              {t.title}
            </button>
          ))}
        </nav>
        <footer>
          <strong>{session.user.name}</strong>
          <small>{title(session.user.role)}</small>
          <button onClick={() => setMode("password")}>Change password</button>
          <button
            onClick={() =>
              act(async () => {
                await api("/api/auth/logout", {});
                setSession(null);
                setFeed([]);
                setThread(null);
              })
            }
          >
            Sign out
          </button>
        </footer>
      </aside>
      <main>
        <header>
          <h2>{schema?.company.name || "Your workspace"}</h2>
          <span>{busy ? "Working…" : "AI.DO Agentic"}</span>
        </header>
        {error && (
          <div className="error" role="alert">
            {error}
          </div>
        )}
        {mode === "tools" && (
          <section>
            <h2>Workspace tools</h2>
            <div className="row">
              {schema?.entities.map((e) => (
                <button
                  key={e.key}
                  disabled={busy}
                  onClick={() =>
                    act(() =>
                      invoke("query_records", { entity: e.key, limit: 100 }),
                    )
                  }
                >
                  {e.label}
                </button>
              ))}
              <button
                disabled={busy}
                onClick={() => act(() => invoke("list_accounts"))}
              >
                Accounts
              </button>
              <button
                disabled={busy}
                onClick={() => act(() => invoke("list_deliveries"))}
              >
                Deliveries
              </button>
              <button
                disabled={busy}
                onClick={() =>
                  act(() => invoke("open_view", { view: "master" }))
                }
              >
                Master Excel
              </button>
              <button
                disabled={busy}
                onClick={() =>
                  act(async () => {
                    const ps = await api("/api/proposals/pending");
                    for (const p of ps)
                      addCard({
                        kind: "proposal",
                        id: p.id,
                        title: p.operation,
                        changes: p.input,
                      });
                  })
                }
              >
                Pending changes
              </button>
            </div>
            <label>
              Available operation
              <select
                aria-label="Available operation"
                value={op}
                onChange={(e) => {
                  setOp(e.target.value);
                  setInput({});
                }}
              >
                <option value="">Choose a task</option>
                {schema?.operations.map((o) => (
                  <option value={o.id} key={o.id}>
                    {o.label}
                  </option>
                ))}
              </select>
            </label>
            {selected && (
              <form
                onSubmit={(e) => {
                  e.preventDefault();
                  act(async () => {
                    const result = await api("/api/proposals", {
                      operation: op,
                      input: parseInput(input, selected.schema),
                    });
                    addCard(result.ui);
                  });
                }}
              >
                <SchemaInput
                  name={selected.label}
                  schema={selected.schema}
                  value={input}
                  onChange={setInput}
                />
                <button disabled={busy}>Review change</button>
              </form>
            )}
          </section>
        )}
        {mode === "settings" && (
          <section>
            <h2>Company configuration</h2>
            <p>
              Edit settings here, or describe the change in conversation.
              Changes require review.
            </p>
            <form
              onSubmit={(e) => {
                e.preventDefault();
                act(async () => {
                  const r = await api("/api/proposals", {
                    operation: "configuration.publish",
                    input: {
                      config: JSON.parse(configText),
                      expected_revision: settings.revision,
                    },
                  });
                  addCard(r.ui);
                });
              }}
            >
              <textarea
                className="config"
                aria-label="Company configuration"
                value={configText}
                onChange={(e) => setConfigText(e.target.value)}
              />
              <button disabled={busy}>Review settings</button>
            </form>
            <h3>Previous settings</h3>
            {history.map((h) => (
              <p key={h.id}>
                Revision {h.revision}{" "}
                <button
                  disabled={busy}
                  onClick={() =>
                    act(async () => {
                      const r = await api("/api/proposals", {
                        operation: "configuration.restore",
                        input: {
                          history_id: h.id,
                          expected_revision: settings.revision,
                        },
                      });
                      addCard(r.ui);
                    })
                  }
                >
                  Review restore
                </button>
              </p>
            ))}
          </section>
        )}
        {mode === "chat" && (
          <>
            <section className="messages">
              {!feed.length && (
                <div className="empty">
                  <h2>What would you like to do?</h2>
                  <p>
                    Describe the task. The agent will find the right tools and
                    prepare changes for review.
                  </p>
                </div>
              )}
              {feed.map((m, i) => (
                <article className={m.role} key={m.id || i}>
                  <strong>{m.role === "user" ? "You" : "AI.DO"}</strong>
                  {m.content && <p>{m.content}</p>}
                  {m.cards?.map((card, j) => (
                    <Card
                      key={card.id || j}
                      {...{ card, busy }}
                      onDecide={(c, v) => act(() => decide(c, v))}
                      onOpen={(entity, id) =>
                        act(() => invoke("get_record", { entity, id }))
                      }
                    />
                  ))}
                </article>
              ))}
              <div ref={bottom} />
            </section>
            <form className="composer" onSubmit={send}>
              <button
                type="button"
                aria-label="Attach file"
                disabled={busy}
                onClick={() => fileInput.current.click()}
              >
                +
              </button>
              <textarea
                aria-label="Message AI.DO"
                value={text}
                onChange={(e) => setText(e.target.value)}
                placeholder="Ask or describe a task…"
                maxLength="6000"
                onKeyDown={(e) => {
                  if (e.key === "Enter" && !e.shiftKey) {
                    e.preventDefault();
                    e.currentTarget.form.requestSubmit();
                  }
                }}
              />
              <button disabled={busy || !text.trim()}>Send</button>
              <input
                ref={fileInput}
                className="hidden"
                type="file"
                aria-label="Upload file"
                onChange={(e) => upload(e.target.files[0])}
              />
            </form>
          </>
        )}
      </main>
    </div>
  );
}
const root = document.getElementById("root");
if (root) createRoot(root).render(<App />);
