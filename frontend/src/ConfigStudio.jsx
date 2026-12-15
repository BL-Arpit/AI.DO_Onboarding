import React, { useEffect, useRef, useState } from "react";
import "./config-studio.css";

export async function studioCall(path, session, method = "GET", body, signal) {
  const response = await fetch(path, {
    method, credentials: "same-origin", signal,
    headers: { Accept: "application/json", "Content-Type": "application/json", "X-CSRF-Token": session?.csrf_token || "" },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  const data = await response.json();
  if (!response.ok) throw new Error(typeof data.detail === "string" ? data.detail : "Review the highlighted settings before continuing.");
  return data;
}

export function companyMarkdown(company) {
  const lines = ["# About the company", `Company name: ${company.name}`, `Address: ${company.address || ""}`, "", "# Employee details we collect"];
  for (const field of company.fields.filter(f => !f.archived)) {
    const hints = [field.type || "text", ...(field.required ? ["required"] : []), ...(field.private ? ["private"] : [])];
    if (field.enum?.length) hints.push("choose from: " + field.enum.join(", "));
    lines.push(`- ${field.label} (${hints.join("; ")})`);
  }
  lines.push("", "# Documents we ask for");
  for (const requirement of company.documents) lines.push(`- ${requirement.label}: Any ${requirement.minimum} of: ${requirement.types.join(", ")}`);
  lines.push("", "# Steps for a new employee");
  company.steps.forEach((step, i) => lines.push(`${i + 1}. ${step.label} (owner: ${step.owner})`));
  lines.push("", "# Lists I want to see");
  const labels = Object.fromEntries(company.fields.map(f => [f.key, f.label]));
  company.views.forEach(view => lines.push(`- ${view.label}: ${view.columns.map(c => labels[c] || c).join(", ")}`));
  return lines.join("\n") + "\n";
}

function ruleMarkdown(rules, roles) {
  const lines = ["# Roles", "- " + roles.join(", "), "", "# Permissions", "| Role | Resource | Action | Scope | Target roles | PII | Default self | Protected target | Hidden fields |", "|---|---|---|---|---|---|---|---|---|"];
  rules.forEach(rule => lines.push("| " + [rule.role, rule.resource, rule.action, rule.scope || "tenant", (rule.target_roles || []).join(", "), rule.pii ? "yes" : "no", rule.default_self ? "yes" : "no", rule.protected_target_self || "", (rule.hidden_fields || []).join(", ")].join(" | ") + " |"));
  return lines.join("\n") + "\n";
}

export function ActionResult({result}) {
  return <section className="studio-proposal" role="status"><strong>{result.status === "completed" ? "Changes saved" : result.status === "cancelled" ? "Cancelled" : "Stopped for review"}</strong>{result.failed_step !== undefined && <p>Stopped at step {result.failed_step + 1}. Earlier completed steps are listed below.</p>}<ul>{result.completed?.map(step => <li key={step.step}>{step.action.replaceAll(".", " ")}: completed</li>)}</ul>{result.error && <p>{typeof result.error === "string" ? result.error : "Review the affected record before trying again."}</p>}</section>;
}

export function ActionProposal({ proposal, session, onComplete }) {
  const [busy, setBusy] = useState(false), [error, setError] = useState(""), [result, setResult] = useState(null), [bulk, setBulk] = useState(false);
  async function act(verb) {
    if (busy || result) return;
    setBusy(true); setError("");
    try {
      const done = await studioCall(`/api/actions/${proposal.token}/${verb}`, session, "POST", verb === "confirm" ? { bulk_ack: bulk } : undefined);
      setResult(done); onComplete?.(done);
    } catch (e) { setError(e.message); }
    finally { setBusy(false); }
  }
  if (result) return <ActionResult result={result}/>;
  return <section className="studio-proposal" aria-label="Review proposed changes">
    <h3>Review before confirming</h3>
    <ol>{proposal.steps.map((step, i) => <li key={i}><strong>{step.action.replaceAll(".", " ")}</strong><p>{proposal.dry_run?.[i]?.count || 0} record(s) affected</p>{proposal.dry_run?.[i]?.sample?.slice(0, 3).map((row, n) => <p key={n}>{row.name || row.label || row.after || row.id || "Selected record"}</p>)}</li>)}</ol>
    <p>What stays unchanged: {(proposal.unchanged || []).join(", ")}.</p>
    {proposal.requires_bulk_ack && <label><input type="checkbox" checked={bulk} onChange={e => setBulk(e.target.checked)} />I reviewed the additional bulk-operation impact.</label>}
    {error && <p role="alert">{error}</p>}
    <div className="feature-buttons"><button disabled={busy || (proposal.requires_bulk_ack && !bulk)} onClick={() => act("confirm")}>Confirm</button><button disabled={busy} onClick={() => act("cancel")}>Cancel</button></div>
  </section>;
}

const sections = ["Company", "Employee details", "Documents", "Steps", "Lists", "Offer letter", "Roles and permissions", "Hidden items"];
const suggestions = ["Emergency contact", "Blood group", "PF number", "Date of birth", "Designation"];
const types = [["text", "Text"], ["number", "Number"], ["date", "Date"], ["choice", "Choose one"], ["email", "Email"], ["phone", "Phone"], ["boolean", "Yes/no"], ["person", "Person"], ["file", "File"]];
const clone = value => JSON.parse(JSON.stringify(value));

export default function ConfigStudio({ session }) {
  const [original, setOriginal] = useState(null), [company, setCompany] = useState(null), [rules, setRules] = useState([]), [companyMD, setCompanyMD] = useState(""), [rulesMD, setRulesMD] = useState("");
  const [section, setSection] = useState("Company"), [raw, setRaw] = useState(false), [preview, setPreview] = useState(null), [error, setError] = useState(""), [busy, setBusy] = useState(false), [proposal, setProposal] = useState(null), [request, setRequest] = useState(""), [assistant, setAssistant] = useState(""), [resolutions, setResolutions] = useState({}), [versions, setVersions] = useState([]);
  const epoch = useRef(0), drag = useRef(null);
  async function load() {
    const current = await studioCall("/api/config-studio", session);
    setOriginal(current); setCompany(current.company); setRules(current.rules);
    setCompanyMD(current.company_md); setRulesMD(current.rules_md);
    setResolutions({}); setPreview(null);
    setVersions(await studioCall("/api/config-studio/versions", session));
  }
  useEffect(() => { load().catch(e => setError(e.message)); }, []);
  useEffect(() => {
    if (!original) return;
    const turn = ++epoch.current, controller = new AbortController();
    const timeout = setTimeout(() => studioCall("/api/config-studio/preview", session, "POST", { company_md: companyMD, rules_md: rulesMD, expected_version: original.version, resolutions, company, rules }, controller.signal).then(value => {
      if (turn !== epoch.current) return;
      setPreview(value); setCompany(value.compiled.company); setRules(value.compiled.rules); setError("");
    }).catch(e => { if (e.name !== "AbortError" && turn === epoch.current) setError(e.message); }), 350);
    return () => { clearTimeout(timeout); controller.abort(); };
  }, [companyMD, rulesMD, original?.version, resolutions]);
  function edit(change) {
    const next = clone(company); change(next); setCompany(next); setCompanyMD(companyMarkdown(next)); setProposal(null);
  }
  function editRule(index, key, value) {
    const next = clone(rules); next[index][key] = value; setRules(next); setRulesMD(ruleMarkdown(next, company.roles)); setProposal(null);
  }
  function rowMove(key, index) {
    const from = drag.current;
    if (from?.key !== key || from.index === index) return;
    edit(next => { const [row] = next[key].splice(from.index, 1); next[key].splice(index, 0, row); });
  }
  function reorderProps(key, index) { return { draggable: true, onDragStart: () => { drag.current = {key, index}; }, onDragOver: e => e.preventDefault(), onDrop: () => rowMove(key, index) }; }
  async function publish() {
    setBusy(true); setError("");
    try { setProposal(await studioCall("/api/config-studio/propose", session, "POST", { company_md: companyMD, rules_md: rulesMD, expected_version: original.version, resolutions, company, rules })); }
    catch (e) { setError(e.message); }
    finally { setBusy(false); }
  }
  async function ask() {
    setBusy(true);
    try {
      const conversation = await studioCall("/api/conversations", session, "POST");
      const result = await studioCall(`/api/conversations/${conversation.id}/turn`, session, "POST", {text:request+"\nCurrent unsaved company settings: "+JSON.stringify(company)});
      const reply=result.messages.filter(m=>m.role==='assistant').at(-1);setAssistant(reply?.text||'No answer was returned.');
      const cards=Array.isArray(reply?.data)?reply.data:[reply?.data];const pending=cards.find(card=>card?.type==='action_proposal');if(pending)setProposal(pending);
    } catch (e) { setError(e.message); }
    finally { setBusy(false); }
  }
  function template(name) {
    edit(next => {
      const simple = original.simple_company || original.company;
      next.fields = clone(simple.fields).filter(f => name !== "Blank" || ["name", "email"].includes(f.key));
      next.documents = clone(simple.documents); next.steps = clone(simple.steps); next.views = clone(simple.views);
      if (name === "Office/IT") next.fields.push({ id: "department", key: "department", label: "Department", type: "choice", enum: ["Sales", "Accounts", "Operations"], required: false, private: false });
      if (name === "Factory") next.fields.push({ id: "designation", key: "designation", label: "Designation", type: "text", required: false, private: false });
    });
  }
  if (!company) return <p role="status">{error || "Loading company settings…"}</p>;
  return <section className="config-studio" aria-label="Config Studio">
    <header className="studio-header"><div><h2>Company settings</h2><p>Change what you collect and how people work. Hidden details keep their saved data.</p></div><div><button onClick={() => setRaw(!raw)}>{raw ? "Guided editor" : "Raw Markdown"}</button><button onClick={() => template("Small shop")}>Reset to simple</button></div></header>
    <div className="studio-template"><label>Start from a template <select aria-label="Start from a template" value="" onChange={e => template(e.target.value)}><option value="">Choose…</option>{["Small shop", "Office/IT", "Factory", "Blank"].map(n => <option key={n}>{n}</option>)}</select></label></div>
    <div className="studio-layout"><nav aria-label="Settings sections">{sections.map(s => <button key={s} aria-current={section === s ? "page" : undefined} onClick={() => setSection(s)}>{s}</button>)}</nav>
      <main className="studio-editor">
        {raw ? <><p role="note">This is the authoring file. Guided cards show the same settings. Review anything the assistant was unsure about before publishing.</p><label>company.md<textarea aria-label="company.md" value={companyMD} onChange={e => { setCompanyMD(e.target.value); setProposal(null); }} /></label><label>rules.md<textarea aria-label="rules.md" value={rulesMD} onChange={e => { setRulesMD(e.target.value); setProposal(null); }} /></label></> : <>
          <h3>{section}</h3>
          {section === "Company" && <><label>Company name<input value={company.name} onChange={e => edit(n => { n.name = e.target.value; })} /></label><label>Address<textarea value={company.address || ""} onChange={e => edit(n => { n.address = e.target.value; })} /></label></>}
          {section === "Employee details" && <><p>Required applies when a record is added or edited. Existing missing values appear in To complete.</p>{company.fields.map((f, i) => !f.archived && <div className="studio-row" key={f.id} {...reorderProps("fields", i)}><span aria-label="Drag to reorder">⠿</span><label>Name<input aria-label={`Detail name ${i + 1}`} value={f.label} onChange={e => { const label = e.target.value; setResolutions(r => ({...r, [label]: f.id})); edit(n => { n.fields[i].label = label; }); }} /></label><label>Type<select aria-label={`Detail type ${i + 1}`} value={f.type} onChange={e => edit(n => { n.fields[i].type = e.target.value; })}>{types.map(([value, label]) => <option key={value} value={value}>{label}</option>)}</select></label><label><input type="checkbox" checked={f.required} onChange={e => edit(n => { n.fields[i].required = e.target.checked; })} />Required</label><label><input type="checkbox" checked={f.private} onChange={e => edit(n => { n.fields[i].private = e.target.checked; })} />Private</label><button aria-label={`Hide ${f.label}`} onClick={() => edit(n => { n.fields[i].archived = true; })}>Hide</button>{f.type === "choice" && <label>Choices<input value={(f.enum || []).join(", ")} onChange={e => edit(n => { n.fields[i].enum = e.target.value.split(",").map(v => v.trim()); })} /></label>}</div>)}<div className="feature-buttons">{suggestions.map(label => <button key={label} onClick={() => edit(n => { const key = label.toLowerCase().replaceAll(" ", "_"); if (!n.fields.some(f => f.key === key && !f.archived)) n.fields.push({ id: key, key, label, type: label === "Date of birth" ? "date" : "text", required: false, private: true }); })}>+ {label}</button>)}<button onClick={() => edit(n => n.fields.push({ id: `detail_${Date.now()}`, key: `detail_${Date.now()}`, label: "New detail", type: "text", required: false, private: false }))}>+ Add detail</button></div></>}
          {section === "Documents" && <>{company.documents.map((d, i) => <div className="studio-row" key={d.id}><label>Name<input value={d.label} onChange={e => edit(n => { n.documents[i].label = e.target.value; })} /></label><label>How many different types?<input type="number" min="0" value={d.minimum} onChange={e => edit(n => { n.documents[i].minimum = Number(e.target.value); })} /></label><label>Accepted documents<input value={d.types.join(", ")} onChange={e => edit(n => { n.documents[i].types = e.target.value.split(",").map(v => v.trim()); })} /></label><button onClick={() => edit(n => n.documents.splice(i, 1))}>Hide requirement</button></div>)}<button onClick={() => edit(n => n.documents.push({ id: `document_${Date.now()}`, label: "New document", minimum: 1, types: ["Photo"] }))}>+ Add document</button></>}
          {section === "Steps" && <>{company.steps.map((s, i) => <div className="studio-row" key={s.id} {...reorderProps("steps", i)}><span>⠿</span><label>Step<input value={s.label} onChange={e => edit(n => { n.steps[i].label = e.target.value; })} /></label><label>Responsible role<select value={s.owner} onChange={e => edit(n => { n.steps[i].owner = e.target.value; })}>{company.roles.map(r => <option key={r}>{r}</option>)}</select></label><button disabled={i === 0} onClick={() => edit(n => { [n.steps[i - 1], n.steps[i]] = [n.steps[i], n.steps[i - 1]]; })}>Move up</button><button onClick={() => edit(n => n.steps.splice(i, 1))}>Hide step</button></div>)}<button onClick={() => edit(n => n.steps.push({ id: `step_${Date.now()}`, label: "New step", owner: company.roles[0], due_days: 0 }))}>+ Add step</button></>}
          {section === "Lists" && <>{company.views.map((v, i) => <div className="studio-row" key={v.id}><label>List name<input value={v.label} onChange={e => edit(n => { n.views[i].label = e.target.value; })} /></label><label>Columns<input value={v.columns.join(", ")} onChange={e => edit(n => { n.views[i].columns = e.target.value.split(",").map(s => s.trim()); })} /></label><button onClick={() => edit(n => n.views.splice(i, 1))}>Hide list</button></div>)}<button onClick={() => edit(n => n.views.push({ id: `view_${Date.now()}`, label: "New list", entity: "employees", columns: ["name", "email"] }))}>+ Add list</button></>}
          {section === "Offer letter" && <p>Offer letters keep the existing reviewed template and HR/Owner signatories. Use Offer letters to prepare and send a version. The new catalog does not silently change legal terms.</p>}
          {section === "Roles and permissions" && <><p>Review who can act on each resource. Protected administrator access cannot be removed.</p><label>Company roles<input value={company.roles.join(", ")} onChange={e => { const roles = e.target.value.split(",").map(v => v.trim()); edit(n => { n.roles = roles; }); setRulesMD(ruleMarkdown(rules, roles)); }} /></label><table><thead><tr><th>Role</th><th>Resource</th><th>Action</th><th>Which records?</th><th>Private details</th></tr></thead><tbody>{rules.map((r, i) => <tr key={i}><td>{r.role}</td><td>{r.resource}</td><td>{r.action}</td><td><select aria-label={`Record scope ${i + 1}`} value={r.scope || "tenant"} onChange={e => editRule(i, "scope", e.target.value)}>{["tenant", "self", "team"].map(s => <option key={s} value={s}>{({tenant: "This company", self: "Only themselves", team: "Their team"})[s]}</option>)}</select></td><td><input type="checkbox" aria-label={`Private details ${i + 1}`} checked={!!r.pii} onChange={e => editRule(i, "pii", e.target.checked)} /></td></tr>)}</tbody></table></>}
          {section === "Hidden items" && <>{company.fields.filter(f => f.archived).map(f => <div className="studio-row" key={f.id}><span>{f.label} — saved values retained</span><button onClick={() => edit(n => { n.fields.find(x => x.id === f.id).archived = false; })}>Restore</button></div>)}</>}
        </>}
      </main>
      <aside className="studio-preview" aria-label="Live employee preview"><h3>Employee form</h3>{company.fields.filter(f => !f.archived).map(f => <label key={f.id}>{f.label}{f.required ? " *" : ""}{f.private ? " · Private" : ""}<input disabled placeholder={types.find(t => t[0] === f.type)?.[1] || "Text"} /></label>)}<h3>Document checklist</h3><ul>{company.documents.map(d => <li key={d.id}>{d.label}: {d.minimum} of {d.types.join(", ")}</li>)}</ul><h3>Step tracker</h3><ol>{company.steps.map(s => <li key={s.id}>{s.label} — {s.owner}</li>)}</ol><h3>List headers</h3>{company.views.map(v => <p key={v.id}>{v.label}: {v.columns.join(" · ")}</p>)}</aside>
    </div>
    <section className="studio-review"><h3>Here is what I understood</h3><p>{company.fields.filter(f => !f.archived).length} employee details · {company.documents.length} document requirements · {company.steps.length} steps · {company.views.length} lists</p>
      {preview && <><h3>What this changes</h3><ul>{preview.impact.added.map(f => <li key={f.id}>Add {f.label}</li>)}{preview.impact.removed.map(f => <li key={f.id}>Hide {f.label} for {f.affected_count} employees; their data stays saved.</li>)}{preview.impact.renamed.map(f => <li key={f.id}>Rename {f.before} to {f.after}; values stay saved.</li>)}</ul>{preview.compiled.notices.map((s, i) => <p key={i}>{s}</p>)}{preview.errors.map((s, i) => <p role="alert" key={i}>{s}</p>)}{!!preview.compiled.questions.length && <h3>Things I wasn't sure about</h3>}{preview.compiled.questions.map((q, i) => <div key={i}><p>{q.question}</p>{q.kind === "rename" && <><button onClick={() => setResolutions(r => ({ ...r, [q.label]: q.candidate_id }))}>Yes, same detail</button><button onClick={() => setResolutions(r => ({ ...r, [q.label]: "new" }))}>Make a new detail</button></>}</div>)}</>}
      <label>Tell the assistant what to change<textarea value={request} onChange={e => setRequest(e.target.value)} /></label><button disabled={busy || !request.trim()} onClick={ask}>Ask assistant</button><button disabled={busy || !preview?.compiled.questions.length} onClick={() => { setRequest("Help me resolve these settings questions: " + JSON.stringify(preview.compiled.questions)); }}>Fix it for me</button>{assistant && <p>{assistant}</p>}
      {error && <p role="alert">{error}</p>}<button disabled={busy || !preview || !!preview.errors.length || !!preview.compiled.questions.length} onClick={publish}>Review and publish</button>
      {proposal && <ActionProposal proposal={proposal} session={session} onComplete={result => { if (result.status === "completed") load().catch(e => setError(e.message)); }} />}
      <details><summary>Versions and seven-day undo</summary>{versions.map(v => <p key={v.version}>Version {v.version} <button disabled={busy || v.version === original.version} onClick={async () => { try { setProposal(await studioCall(`/api/config-studio/undo/${v.version}`, session, "POST")); } catch (e) { setError(e.message); } }}>Review undo</button></p>)}</details>
    </section>
  </section>;
}
