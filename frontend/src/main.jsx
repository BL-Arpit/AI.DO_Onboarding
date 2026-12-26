// Coordinate the chat workspace, session and conversation controls.
import FirstRun from "./FirstRun";
import DocumentPanel from "./DocumentPanel";
import SheetPanel from "./SheetPanel";
import { useAttachment } from "./useAttachment";
import React from "react";
import { useState, useEffect, useRef } from "react";
import {
  ArrowUp,
  Plus,
  X,
  ChevronDown,
  LogOut,
  Paperclip,
  FileText,
  Table2,
  Users,
  UserPlus,
  Check,
  ArrowRight,
  Upload,
  ShieldCheck,
  CheckCheck,
  Settings2,
} from "lucide-react";
import { TYPES, ROLES, formValues, Mark, Btn, ErrorLine } from "./ui";
import { Access } from "./login";
import { Message } from "./messages";
import { RuntimeResult as Result } from "./vision-results";
import { runtimeRequest as request, workspace } from "./api";
import { createRoot } from "react-dom/client";
import "./style.css";
import "./stitch.css";
/** Coordinate the signed-in workspace, conversation and preview panels. */
export function App() {
  const [documentsOpen, showDocuments] = useState(false);
  const [sheet, setSheet] = useState(null);
  const [revision, refresh] = useState(0);
  /** Select a workbook for the spreadsheet panel. */
  function openSheet(id) {
    showDocuments(false);
    if (id && id === sheet) refresh((n) => n + 1);
    setSheet(id);
    if (location.search.includes("sheet="))
      window.history.replaceState(null, "", id ? "/?sheet=" + id : "/");
  }

  const [session, setSession] = useState(null),
    [loading, setLoading] = useState(true),
    [thread, setThread] = useState(null);
  useEffect(() => {
    if (!session) {
      showDocuments(false);
      setEditor(null);
      setSheet(null);
    }
  }, [session]);
  const [busy, setBusy] = useState(false),
    [error, setError] = useState(""),
    [prompt, setPrompt] = useState("");
  const [menu, setMenu] = useState(false),
    [agent, setAgent] = useState(false);
  const [pending, setPending] = useState(null),
    [fresh, setFresh] = useState(-1);
  const [drag, setDrag] = useState(false),
    [editor, setEditor] = useState(null);
  const [requestForm, setRequestForm] = useState(false);
  const [documentPolicy, setDocumentPolicy] = useState(null);
  const [provider, setProvider] = useState("");
  const input = useRef(),
    scroll = useRef(),
    textarea = useRef(),
    lock = useRef(false),
    nearBottom = useRef(true),
    menuRef = useRef();
  /** Send a request using the current session context. */
  const api = (path, options = {}) =>
    request(path, { ...options, provider, csrf: session?.csrf_token });
  const role = session?.user.role,
    employee = role === "employee";
  useEffect(() => {
    /** Dismiss the menu when a click lands outside it. */
    const close = (e) => {
      if (menuRef.current && !menuRef.current.contains(e.target))
        setMenu(false);
    };
    /** Dismiss the menu when Escape is pressed. */
    const key = (e) => {
      if (e.key === "Escape") {
        setMenu(false);
        setAgent(false);
      }
    };
    document.addEventListener("pointerdown", close);
    document.addEventListener("keydown", key);
    return () => {
      document.removeEventListener("pointerdown", close);
      document.removeEventListener("keydown", key);
    };
  }, []);
  /** Initialize the workspace and conversation from session details. */
  async function start(details) {
    setSession(details);

    if (details.user.must_change || details.setup) return;
    const opt = { csrf: details.csrf_token };
    const [home, config] = await Promise.all([
      request("/api/conversation-home", opt),
      workspace(opt),
    ]);
    setDocumentPolicy(config);
    setProvider(config.model_providers?.default || "");
    let current = await request("/api/conversations/" + home.id, opt);
    if (
      !location.search.includes("sheet=") &&
      details.user.role === "employee" &&
      !current.messages?.length
    ) {
      current = await request("/api/conversations/" + current.id + "/turn", {
        ...opt,
        method: "POST",
        body: { text: "Get started", action: "profile" },
      });
    }
    setThread(current);
    const initial = new URLSearchParams(location.search).get("sheet");
    if (initial === "employees" || (initial && /^[a-f0-9]{32}$/.test(initial)))
      setSheet(initial);
    if (current.warnings?.length) setError(current.warnings.join(" "));
  }
  useEffect(() => {
    request("/api/auth/session")
      .then(start)
      .catch((e) => {
        if (e.status !== 401) setError(e.message);
      })
      .finally(() => setLoading(false));
  }, []);
  /** Run an action with shared busy and error handling. */
  async function perform(fn) {
    if (lock.current) return;
    lock.current = true;
    setBusy(true);
    setError("");
    try {
      await fn();
    } catch (e) {
      setError(e.message);
      if (e.status === 401) {
        setSession(null);
        setThread(null);
      }
    } finally {
      lock.current = false;
      setBusy(false);
      setPending(null);
    }
  }
  /** Refresh the thread while retaining previously loaded history. */
  function reveal(current) {
    const next =
      thread?.id === current.id && thread.messages?.length
        ? {
            ...current,
            next_cursor: thread.next_cursor,
            has_more: thread.has_more,
            messages: [
              ...thread.messages.filter(
                (m) => !current.messages.some((n) => n.id === m.id),
              ),
              ...current.messages,
            ],
          }
        : current;
    setThread(next);
    setFresh(next.messages.length - 1);
  }

  /** Submit a conversation turn and display the updated thread. */
  async function send(
    text,
    extra = {},
    activeSheet = sheet,
    reviewOnly = false,
  ) {
    if (!thread || !text.trim()) return;
    await perform(async () => {
      setMenu(false);
      setPending(text);
      nearBottom.current = true;
      setPrompt("");
      textarea.current?.focus({ preventScroll: true });
      if (textarea.current) textarea.current.style.height = "auto";
      setRequestForm(false);
      const result = await api("/api/conversations/" + thread.id + "/turn", {
        method: "POST",
        body: {
          ...(provider ? { provider } : {}),
          ...(activeSheet && activeSheet !== "employees"
            ? { sheet_id: activeSheet, review_sheet: reviewOnly }
            : {}),
          action: extra.action,
          text: Object.keys(extra).filter((k) => k !== "action").length
            ? text + "\nDetails supplied in the form: " + JSON.stringify(extra)
            : text,
        },
      });
      setPending(null);
      reveal(result);
      if (result.open_sheet) openSheet(result.open_sheet);
    });
  }
  useEffect(() => {
    if (nearBottom.current)
      scroll.current?.scrollTo({
        top: scroll.current.scrollHeight,
        behavior: window.matchMedia("(prefers-reduced-motion: reduce)").matches
          ? "instant"
          : "smooth",
      });
  }, [thread, pending]);
  const { file, setFile, kind, setKind, chooseFile, upload } = useAttachment({
    thread,
    provider,
    perform,
    nearBottom,
    setPending,
    api,
    reveal,
    openSheet,
    setMenu,
    setError,
  });
  /** Load the preceding page of conversation history. */
  async function older() {
    await perform(async () => {
      const page = await api(
        "/api/conversations/" +
          encodeURIComponent(thread.id) +
          "?cursor=" +
          encodeURIComponent(thread.next_cursor),
      );
      nearBottom.current = false;
      setThread({
        ...thread,
        next_cursor: page.next_cursor,
        has_more: page.has_more,
        messages: [...page.messages, ...thread.messages],
      });
      setFresh(-1);
    });
  }
  const oversight = [
    [
      "View submissions",
      Users,
      () => send("Show submissions", { action: "submissions" }),
    ],
    [
      "Employee requests",
      CheckCheck,
      () => send("Show requests", { action: "requests" }),
    ],
  ];
  const documentTypes = [
    ...new Set([
      ...(documentPolicy?.government_types || []),
      ...(documentPolicy?.bank_types || []),
    ]),
  ];
  const roleActions =
    role === "super_admin"
      ? [
          ["Invite owner", UserPlus, () => send("Invite owner")],
          [
            "Company accounts",
            Users,
            () => send("Show accounts", { action: "accounts" }),
          ],
        ]
      : role === "owner"
        ? [
            [
              "Appoint HR admin",
              UserPlus,
              () => send("Appoint HR", { action: "appoint" }),
            ],
            [
              "HR team",
              Users,
              () => send("Show HR list", { action: "hr_list" }),
            ],
            [
              "Manage HR accounts",
              Settings2,
              () => send("Show accounts", { action: "accounts" }),
            ],
            ...(documentPolicy?.capabilities?.includes("invite.hr_approver")
              ? [
                  [
                    "Invite approver",
                    UserPlus,
                    () => send("Invite an approver"),
                  ],
                ]
              : []),
            ...oversight,
          ]
        : ["hr_approver", "operation"].includes(role)
          ? oversight
          : employee
            ? [
                [
                  "My profile & checklist",
                  ShieldCheck,
                  () => send("My checklist", { action: "profile" }),
                ],
                [
                  "Request HR permission",
                  CheckCheck,
                  () => setRequestForm(true),
                ],
                [
                  "My requests",
                  FileText,
                  () => send("My requests", { action: "requests" }),
                ],
                [
                  "Submit for review",
                  CheckCheck,
                  () => send("Submit for review", { action: "submit" }),
                ],
              ]
            : [
                [
                  "Add employee",
                  UserPlus,
                  () => send("Add employee", { action: "add" }),
                ],
                ["Upload employee list", Upload, () => input.current.click()],
                [
                  "Manage employee accounts",
                  Settings2,
                  () => send("Show accounts", { action: "accounts" }),
                ],
                ...oversight,
              ];
  const canReview = ["hr_admin", "hr_approver"].includes(role) || (role === "owner" && documentPolicy?.owner_hr);
  /** Toggle the document preview panel. */
  function toggleDocuments() {
    openSheet(null);
    showDocuments(!documentsOpen);
    setMenu(false);
  }
  const actions = [
    ...(canReview ? [["Review documents", FileText, toggleDocuments]] : []),
    ["Upload document", Paperclip, () => input.current.click()],
    ...(["owner", "super_admin"].includes(role) ? [["Company setup", Settings2, () =>
      perform(async () => {
        setMenu(false);
        setEditor(await api("/api/setup"));
      })]] : []),
    ...roleActions,
  ];
  if (loading)
    return (
      <div className="app-loading">
        <Mark />
        <span>Opening your workspace</span>
      </div>
    );
  if (!session || session.user.must_change)
    return (
      <Access
        change={Boolean(session)}
        error={error}
        busy={busy}
        onSubmit={(values) =>
          perform(async () => {
            if (session) {
              await api("/api/auth/password", { method: "POST", body: values });

              setSession(null);
              setThread(null);
            } else {
              const auth = await request("/api/auth/login", {
                method: "POST",
                body: values,
              });
              await start(
                await request("/api/auth/session", { csrf: auth.csrf_token }),
              );
            }
          })
        }
      />
    );
  const draftKey = JSON.stringify(["aido.setup.v2", session.user.tenant, session.user.id, editor?.revision]);
  const setup = (session.setup || editor) &&
    <FirstRun template={(session.setup || editor).template}
      close={editor ? () => {setEditor(null); setError("");} : null} busy={busy} error={error}
      refresh={() => perform(async () => start(await request("/api/auth/session")))}
      draftKey={draftKey}
      check={(markdown, request, ready) => perform(async () => {
        const revision = editor?.revision;
        const proposal = request ? await api("/api/setup/draft", {
          method:"POST", body:{request, markdown, revision}
        }) : {markdown};
        const preview = await api("/api/setup/preview", {
          method:"POST", body:{markdown:proposal.markdown, revision}
        });
        ready({...proposal, ...preview});
      })}
      send={(markdown, clear) => perform(async () => {
        await api("/api/setup", { method: "POST", body: { markdown, confirm: true, revision: editor?.revision } });
        clear();
        if (editor) {
          setEditor(null);
          setDocumentPolicy(await workspace({csrf:session.csrf_token}));
        } else {
          await start(await request("/api/auth/session"));
        }
      })} />;
  const messages = thread?.messages || [];
  const workbook = messages
    .flatMap((m) => (Array.isArray(m.data) ? m.data : []))
    .filter((card) => card.type === "sheet")
    .at(-1);
  return (
    <div className="app">
      <section className="chat-shell">
        <header className="topbar">
          <div className="brand-group">
            {!session.setup && <>
            <button
              className="employee-toggle"
              title="Employee table"
              aria-label="Employee table"
              aria-expanded={sheet === "employees"}
              onClick={() =>
                openSheet(sheet === "employees" ? null : "employees")
              }
            >
              <Table2 size={18} /> <span>Employees</span>
            </button>
            {canReview && <button className="employee-toggle" title="Review documents"
              aria-label="Review submitted documents" aria-expanded={documentsOpen}
              onClick={toggleDocuments}><ShieldCheck size={18}/></button>}
            {workbook && (
              <button
                className="employee-toggle"
                title={workbook.filename}
                aria-label="Reopen Excel preview"
                aria-expanded={sheet === workbook.id}
                onClick={() =>
                  openSheet(sheet === workbook.id ? null : workbook.id)
                }
              >
                <FileText size={18} />
              </button>
            )}
            </>}
            <span className="brand-logo">
              <Mark />
              <span className="wordmark">AI.DO</span>
            </span>
            <span className="brand-divider" />
            {session.setup ? <strong>Company setup</strong> : <div className="agent-control">
              <button className="agent-button" onClick={() => setAgent(!agent)}>
                Onboarding <ChevronDown size={14} />
              </button>
              {agent && (
                <div className="agent-menu">
                  <Mark />
                  <div>
                    <strong>Onboarding agent</strong>
                    <small>Employee onboarding & document review</small>
                  </div>
                  <Check size={15} />
                </div>
              )}
            </div>}
          </div>
          <div className="header-account">
            {!!documentPolicy?.model_providers?.options?.length && (
              <select
                className="provider-select"
                aria-label="Model provider"
                disabled={busy}
                value={provider}
                onChange={(e) => setProvider(e.target.value)}
              >
                {documentPolicy.model_providers.options.map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.label}
                  </option>
                ))}
              </select>
            )}
            <div className="header-identity" title={session.user.email}>
              <strong>{session.user.name || session.user.email}</strong>
              <small>
                {ROLES[role] || role}
                {documentPolicy?.name ? ` · ${documentPolicy.name}` : ""}
              </small>
            </div>
            <button
              className="logout-button"
              disabled={busy}
              onClick={() =>
                perform(async () => {
                  await api("/api/auth/logout", { method: "POST" });
                  try { sessionStorage.removeItem(draftKey); } catch {}
                  setDocumentPolicy(null);
                  setSession(null);
                  setThread(null);
                  setFile(null);
                            setPrompt("");
                  setMenu(false);
                  setAgent(false);
                })
              }
            >
              <LogOut size={16} />
              <span>Sign out</span>
            </button>
          </div>
        </header>
        {session.setup ? setup : <>
        <div
          ref={scroll}
          className="chat-scroll"
          onScroll={(e) => {
            const t = e.currentTarget;
            nearBottom.current =
              t.scrollHeight - t.scrollTop - t.clientHeight < 140;
          }}
        >
          {!messages.length && !pending ? (
            <div className="welcome">
              <Mark large />
              <h1>AI.DO</h1>
            </div>
          ) : (
            <div
              className="message-list"
              aria-live="polite"
              aria-relevant="additions"
            >
              {thread?.has_more && (
                <button className="older" disabled={busy} onClick={older}>
                  Load earlier messages
                </button>
              )}
              {messages.map((message, i) => (
                <Message
                  key={message.id || `${thread.id}-${i}`}
                  message={message}
                  fresh={i === fresh}
                >
                  <Result
                    data={message.data}
                    csrf={session.csrf_token}
                    openSheet={openSheet}
                    onExpired={() => {
                      setSession(null);
                      setThread(null);
                    }}
                    onSaved={async (changed) => {
                      reveal(await api("/api/conversations/" + thread.id));
                      if (changed)
                        setDocumentPolicy(
                          await workspace({ csrf: session.csrf_token }),
                        );
                    }}
                  />
                </Message>
              ))}
              {pending && (
                <>
                  <Message message={{ role: "user", text: pending }} />
                  <div className="assistant-message pending" role="status">
                    <Mark />
                    <span className="thinking">
                      <i />
                      <i />
                      <i />
                    </span>
                    <span>Thinking</span>
                  </div>
                </>
              )}
            </div>
          )}
        </div>
        <footer className="composer-region">
          {requestForm && (
            <section className="result-card request-compose">
              <form
                onSubmit={(e) => {
                  e.preventDefault();
                  const v = formValues(e.currentTarget);
                  send("Request HR permission", {
                    action: "request_hr",
                    payload: { message: v.message, fields: {} },
                  });
                }}
              >
                <div className="card-heading">
                  <h3>Ask HR</h3>
                  <button
                    type="button"
                    className="icon-button"
                    aria-label="Close request form"
                    onClick={() => setRequestForm(false)}
                  >
                    <X size={16} />
                  </button>
                </div>
                <textarea
                  name="message"
                  aria-label="Request to HR"
                  placeholder="Describe the permission or help you need…"
                  minLength={3}
                  maxLength={2000}
                  required
                />
                <button className="btn primary" disabled={busy}>
                  Review request
                  <ArrowRight size={15} />
                </button>
              </form>
            </section>
          )}

          <ErrorLine text={error} />
          {file && (
            <div className="file-chip">
              <FileText size={20} />
              <div>
                <strong>{file.name}</strong>
                <span>
                  {(file.size / 1024).toFixed(0)} KB · Ready to upload
                </span>
              </div>
              {employee && documentTypes.length > 0 && (
                <select
                  aria-label="Document type"
                  value={kind}
                  onChange={(e) => setKind(e.target.value)}
                >
                  <option value="">Document type (optional)</option>
                  {documentTypes
                    .map((k) => [k, TYPES[k] || k])
                    .map(([k, v]) => (
                      <option key={k} value={k}>
                        {v}
                      </option>
                    ))}
                </select>
              )}
              <Btn primary disabled={busy} onClick={upload}>
                Upload
              </Btn>
              <button
                className="icon-button"
                aria-label="Remove attachment"
                disabled={busy}
                onClick={() => setFile(null)}
              >
                <X size={16} />
              </button>
            </div>
          )}
          <form
            className={"composer " + (drag ? "dragging" : "")}
            onSubmit={(e) => {
              e.preventDefault();
              if (!busy) send(prompt);
            }}
            onDragOver={(e) => {
              e.preventDefault();
              setDrag(true);
            }}
            onDragLeave={() => setDrag(false)}
            onDrop={(e) => {
              e.preventDefault();
              setDrag(false);
              if (e.dataTransfer.files.length > 1)
                setError("Attach one file at a time.");
              else chooseFile(e.dataTransfer.files[0]);
            }}
          >
            <div className="plus-control" ref={menuRef}>
              <button
                className={"plus-button " + (menu ? "open" : "")}
                type="button"
                disabled={busy}
                aria-expanded={menu}
                aria-label="Actions and attachments"
                onClick={() => setMenu(!menu)}
              >
                <Plus size={22} />
              </button>
              {menu && (
                <div className="action-menu">
                  {actions.map(([label, Icon, action]) => (
                    <button
                      key={label}
                      type="button"
                      onClick={() => {
                        setMenu(false);
                        action();
                      }}
                    >
                      <Icon size={17} />
                      <span>{label}</span>
                    </button>
                  ))}
                </div>
              )}
            </div>
            <textarea
              ref={textarea}
              rows={1}
              value={prompt}
              maxLength={3000}
              placeholder="Message Onboarding…"
              aria-label="Message Onboarding"
              onChange={(e) => {
                setPrompt(e.target.value);
                e.target.style.height = "auto";
                e.target.style.height =
                  Math.min(e.target.scrollHeight, 150) + "px";
              }}
              onKeyDown={(e) => {
                if (
                  e.key === "Enter" &&
                  !e.shiftKey &&
                  !e.nativeEvent.isComposing
                ) {
                  e.preventDefault();
                  if (prompt.trim() && !busy) send(prompt);
                }
              }}
            />
            <button
              className="send-button"
              type="submit"
              aria-label="Send message"
              disabled={busy || !prompt.trim()}
            >
              {busy ? <span className="send-spinner" /> : <ArrowUp size={20} />}
            </button>
          </form>
          <input
            ref={input}
            type="file"
            hidden
            accept=".pdf,.png,.jpg,.jpeg,.docx,.xls,.xlsx"
            onChange={(e) => {
              chooseFile(e.target.files[0]);
              e.target.value = "";
            }}
          />
        </footer>
        </>}
      </section>
      {editor && setup}
      {canReview && documentsOpen && thread && <DocumentPanel api={api} close={() => showDocuments(false)}/>}
      {sheet && thread && (
        <SheetPanel
          key={sheet + revision}
          id={sheet}
          api={api}
          busy={busy}
          close={() => openSheet(null)}
          review={(id) => {
            if (window.innerWidth <= 900) openSheet(null);
            send(
              "Explain the sheet_review findings on required fields, duplicate emails and the import row limit. Do not import.",
              {},
              id,
              true,
            );
          }}
        />
      )}
    </div>
  );
}
class WorkspaceBoundary extends React.Component {
  state = { failed: false };
  /** Switch the boundary to its fallback after a rendering error. */
  static getDerivedStateFromError() {
    return { failed: true };
  }
  /** Show the application or the recovery view after a failure. */
  render() {
    return this.state.failed ? (
      <main role="alert">
        Workspace unavailable.{" "}
        <button onClick={() => location.reload()}>Reload</button>
      </main>
    ) : (
      this.props.children
    );
  }
}
const root = document.getElementById("root");
if (root)
  createRoot(root).render(
    <WorkspaceBoundary>
      <App />
    </WorkspaceBoundary>,
  );
