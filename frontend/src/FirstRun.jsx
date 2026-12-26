// One tab-scoped draft. Only a validated, unchanged preview can be submitted.
import React, { useEffect, useState } from "react";
import { ArrowLeft, ArrowRight, X, Plus, Check } from "lucide-react";
import "./first-run.css";

const people = ["Owner", "HR admin", "HR verifier"];
const repeated = [...people, "Table"];
const toggle = /^(Owners also|Use a custom|Require a different)/;

/** Parse the Markdown template into ordered steps and editable fields. */
function sections(template) {
  return template.split(/^## \d+\. /m).slice(1).map(part => {
    const [title, ...lines] = part.trim().split("\n");
    const hint = lines[0]?.includes(":") ? "" : lines.shift();
    const fields = {};
    for (const line of lines.filter(Boolean)) {
      const label = line.split(":")[0], raw = line.slice(label.length+1).trim();
      const value = raw.startsWith("[") || raw === "None" && repeated.includes(label) ? "" : raw;
      (fields[label] ??= []).push(value);
    }
    return {title, hint, fields};
  });
}

/** Build the custom letter option from the template label. */
const letterSwitch = label => "Use a custom "+label.split(" ")[0].toLowerCase()+" letter";

/** Convert the edited steps back to the setup Markdown accepted by the server. */
function serialize(steps) {
  return steps.map(({title,fields}, i) => [
    "## " + (i+1) + ". " + title,
    ...Object.entries(fields).flatMap(([label, rows]) => rows.map(value => {
      if (label.endsWith("letter text") && fields[letterSwitch(label)][0] === "No")
        return label + ": Generic";
      const blank = people.includes(label) || label === "Table" || /columns$|promoters$|services$/.test(label);
      return label + ": " + (value.trim() || (blank ? "None" : ""));
    })),
  ].join("\n")).join("\n\n");
}

const names = ["Company","People","Employees","Documents","Rules","Review"];
const examples = {
  "Company name":"Registered name", "Signatory":"Who signs letters?",
  "Locations":"Offices or remote", "Departments":"Engineering, Finance, HR",
  "Job titles":"Analyst, Team lead", "Reporting order":"Most senior role to most junior",
  "Table":"equipment | serial text, issued date"
};
const hints = [
  "Start with your company details. Separate multiple locations, departments and titles with commas.",
  "HR admins can also verify and approve. Add a separate verifier only if needed.",
  "Name, email and phone are included. Separate additional fields with commas.",
  "Set the minimum for each document group. Default letters are included.",
  "Set deadlines in days. Independent approval needs two different reviewers."
];

/** Open the setup editor for the current draft. */
export default function FirstRun(props) {
  const panel = React.useRef(null);
  useEffect(() => {
    const dialog = panel.current;
    if (!dialog) return;
    dialog.showModal();
    return () => dialog.close();
  }, []);
  if (!props.template) return <main className="setup-wait">
    <p>Your administrator needs to finish company setup.</p>
    <button disabled={props.busy} onClick={props.refresh}>Check again</button>
    {props.error && <p role="alert">{props.error}</p>}
  </main>;
  const form = <Wizard key={props.draftKey} {...props}/>;
  return props.close ? <dialog ref={panel} className="setup-panel" aria-label="Company setup"
    onCancel={e=>{e.preventDefault(); if (!props.busy) props.close();}}>{form}</dialog> : form;
}

/** Keep setup edits across steps and request a preview before confirmation. */
function Wizard({template, draftKey, busy, error, check, send, close}) {
  const content = React.useRef(null);
  /** Initialize a draft from the supplied company template. */
  const fresh = () => ({steps:sections(template), page:0, request:""});
  const [draft, setDraft] = useState(() => {
    try { return JSON.parse(sessionStorage.getItem(draftKey)) || fresh(); }
    catch { return fresh(); }
  });
  const {steps,page,request} = draft;
  const [preview, show] = useState(null);
  const [saved, setSaved] = useState(false);
  useEffect(() => {
    try { sessionStorage.setItem(draftKey,JSON.stringify(draft)); setSaved(true); }
    catch { setSaved(false); }
  }, [draft,draftKey]);
  /** Remove this draft from browser session storage when available. */
  function clear() { try { sessionStorage.removeItem(draftKey); } catch {} }
  /** Invalidate the previous preview whenever the draft changes. */
  function change(values) { show(null); setDraft({...draft,...values}); }
  /** Switch steps and scroll the editor to the top. */
  function go(page) {
    change({page});
    content.current.scrollTop = 0;
  }
  /** Replace one field on the active step while preserving other steps. */
  function update(label, rows) {
    change({steps:steps.map((s,i) => i === page ? {...s, fields:{...s.fields,[label]:rows}} : s)});
  }
  const step = steps[page];
  const summary = preview ? sections(preview.markdown) : steps;
  const departments = steps[0].fields.Departments[0];
  const title = page===0 ? "Company details" : step?.title || (preview ? "Confirm setup" : "Review your setup");
  /** Focus the editor after navigating to another step. */
  const move = (i) => { go(i); content.current.focus(); };
  return <section className="first-run" aria-label="Company setup">
    <header>
      {close && <div className="setup-heading"><strong>Company setup</strong>
        <button aria-label="Back to chat" disabled={busy} onClick={close}><X size={20}/></button></div>}
      <nav aria-label="Setup steps">{names.map((name,i)=>
        <button key={name} disabled={busy} aria-current={page===i ? "step" : undefined}
          aria-label={i<5 ? (i+1)+". "+name : name} onClick={()=>move(i)}>
          <span>{name}</span><small>{i===5 ? "Review" : i+1}</small>
        </button>)}</nav>
    </header>
    <div className="setup-body" tabIndex={-1} ref={content}>
      <div className="setup-position">{page<5 ? "Step "+(page+1)+" of 5" : "Final review"}</div>
      <h1>{title}</h1>
      <fieldset disabled={busy} data-page={page}>
      {step ? <>
        <p>{hints[page]}</p>
        {page===2 && <p>Departments · {departments || "Not set"} <button onClick={()=>move(0)}>Edit</button></p>}
        {page===4 && <p>HR admin · {steps[1].fields["HR admin"].join(", ") || "None"}<br/>
          Verifier · {steps[1].fields["HR verifier"].join(", ") || "Combined with HR"} <button onClick={()=>move(1)}>Edit</button></p>}
        {Object.entries(step.fields).map(([label,rows])=>{
          const letter = label.endsWith("letter text");
          if (letter && step.fields[letterSwitch(label)][0]!=="Yes") return null;
          return <div className="setup-field" key={label}>
            {rows.map((v,i)=>{
              /** Replace only the row currently being edited. */
              const edit = value => update(label, rows.map((r,j)=>i===j ? value : r));
              const caption = label+(i ? " "+(i+1) : "");
              if (toggle.test(label)) return <label className="setup-switch" key={i}>{label}
                <input type="checkbox" checked={v==="Yes"} onChange={e=>edit(e.target.checked?"Yes":"No")}/>
              </label>;
              return <div className="setup-row" key={i}>
                {people.includes(label) ? <Person value={v} caption={caption} edit={edit}/> :
                <label>{caption}
                  {letter ? <textarea value={v==="Generic"?"":v.replaceAll("\\n","\n")} maxLength={6000}
                    onChange={e=>edit(e.target.value.replaceAll("\n","\\n"))}/> :
                    <input type="text" value={v} onChange={e=>edit(e.target.value)}
                      placeholder={examples[label] || ""}
                      maxLength={label==="Table" ? 16000 : 500}/>}
                </label>}
                {rows.length>1 && <button aria-label={"Remove "+caption} onClick={()=>update(label,rows.filter((_,j)=>j!==i))}><X size={16}/></button>}
              </div>;
            })}
            {repeated.includes(label) && <button onClick={()=>update(label,[...rows,""])}><Plus size={14}/> Add {label.startsWith("HR") ? label : label.toLowerCase()}</button>}
          </div>;
        })}
      </> : <>
        <p>Review each section. Invitations go out only after approval.</p>
        {summary.map(({title,fields},i)=><details key={title} open={!!preview}>
          <summary>{title}</summary>
          <button onClick={()=>move(i)}>Edit step {i+1}</button>
          <dl>{Object.entries(fields).map(([label,values])=><div key={label}><dt>{label}</dt><dd>{values.join(", ") || "None"}</dd></div>)}</dl>
        </details>)}
        <label>Additional instructions (optional)
          <textarea value={request} maxLength={12000} onChange={e=>change({request:e.target.value})}/>
        </label>
        <small>For new tables or employee fields. Preview sends these instructions and schema details to the model. Leave out sensitive data.</small>
        {preview && <p role="status">New invitations ({preview.invites.length}) · {preview.invites.join(", ") || "None"}</p>}
      </>}
      </fieldset>
    </div>
    <footer>
      {error && <p role="alert">{error}</p>}
      <small>{busy ? "Working…" : saved ? <><Check size={14}/> Saved in this tab</> : "In memory only"}</small>
      {!!page && <button disabled={busy} onClick={()=>move(page-1)}><ArrowLeft size={16}/> Back</button>}
      <button className="setup-next" disabled={busy} onClick={()=>{
        if (step) return move(page+1);
        if (preview) return send(preview.markdown,clear);
        check(serialize(steps),request.trim(), result=>{show(result); content.current.scrollTop=0;});
      }}>{step ? (page===4?"Review setup":"Next") : preview?"Approve and save":"Preview configuration"} <ArrowRight size={16}/></button>
    </footer>
  </section>;
}

/** Edit a person's name and email as separate inputs. */
function Person({caption,value,edit}) {
  const [name,email=""] = value.split(" | ");
  /** Join both inputs into one template row or clear an empty row. */
  const write = (a,b) => edit(a || b ? a+" | "+b : "");
  return <div className="setup-person"><strong>{caption}</strong>
    <input aria-label={caption+" name"} placeholder="Full name" value={name}
      onChange={e=>write(e.target.value.replaceAll("|",""),email)}/>
    <input type="email" aria-label={caption+" email"} placeholder="Email address" value={email}
      onChange={e=>write(name,e.target.value.replaceAll("|",""))}/>
  </div>;
}
