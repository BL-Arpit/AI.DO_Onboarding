// One tab-scoped draft. Only a validated, unchanged preview can be submitted.
import React, { useEffect, useState } from "react";
import { Mark } from "./ui";
import "./first-run.css";

const people = ["Owner", "HR admin", "HR verifier"];
const repeated = [...people, "Table"];
const toggle = /^(Owners also|Use a custom|Require a different)/;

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

function serialize(steps) {
  return steps.map(({title,fields}, i) => [
    "## " + (i+1) + ". " + title,
    ...Object.entries(fields).flatMap(([label, rows]) => rows.map(value => {
      const blank = people.includes(label) || label === "Table" || /columns$|promoters$|services$/.test(label);
      return label + ": " + (value.trim() || (blank ? "None" : ""));
    })),
  ].join("\n")).join("\n\n");
}

export default function FirstRun(props) {
  if (props.template) return <Wizard key={props.draftKey} {...props}/>;
  return <main className="first-run"><section>
    <p>Your administrator needs to finish company setup.</p>
    <button onClick={() => window.location.reload()}>Check again</button>
    <button onClick={props.signOut}>Sign out</button>
  </section></main>;
}

function Wizard({template, draftKey, busy, error, check, send, signOut, close}) {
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
  function clear() { try { sessionStorage.removeItem(draftKey); } catch {} }
  function change(values) { show(null); setDraft({...draft,...values}); }
  function go(page) {
    change({page});
    document.querySelector(".first-run")?.scrollTo?.(0,0);
  }
  function update(label, rows) {
    change({steps:steps.map((s,i) => i === page ? {...s, fields:{...s.fields,[label]:rows}} : s)});
  }
  const step = steps[page];
  const summary = preview ? sections(preview.markdown) : steps;
  const departments = steps[0].fields.Departments[0];
  return <main className="first-run"><section aria-labelledby="setup-title">
    <header><Mark/><strong>AI.DO</strong>
      <button disabled={busy} onClick={close || (() => {clear(); signOut();})}>{close ? "Back to chat" : "Sign out"}</button>
    </header>
    <h1 id="setup-title">Company setup</h1>
    <small>{saved ? "Draft saved in this tab" : "Draft in memory only"} · No invitations until approval</small>
    <nav aria-label="Setup steps">{[...steps.map(s=>s.title),"Review"].map((title,i)=>
      <button key={title} disabled={busy} aria-current={page===i ? "step" : undefined}
        onClick={()=>go(i)}>{i<5 ? (i+1)+". " : ""}{title}</button>)}</nav>
    <fieldset disabled={busy}>
      {step ? <>
        <h2>{step.title}</h2><p>{step.hint}</p>
        {page===2 && <p>Departments from step 1 · {departments || "Not set"}</p>}
        {page===4 && <p>HR admin · {steps[1].fields["HR admin"].join(", ") || "None"}<br/>
          Verifier · {steps[1].fields["HR verifier"].join(", ") || "Combined with HR"}</p>}
        {Object.entries(step.fields).map(([label,rows])=>
          <div className="setup-field" key={label}>
            {rows.map((v,i)=>{
              const edit = value => update(label, rows.map((r,j)=>i===j ? value : r));
              return <div key={i}><label>{label}{i ? " "+(i+1) : ""}
                {toggle.test(label) ? <input type="checkbox" checked={v==="Yes"}
                  onChange={e=>edit(e.target.checked?"Yes":"No")}/> :
                  <input type="text" value={v} onChange={e=>edit(e.target.value)}
                    placeholder={people.includes(label) ? "Full name | Email address" : ""}
                    maxLength={label.endsWith("letter text") ? 6000 : label==="Table" ? 16000 : 500}/>}
              </label>
              {rows.length>1 && <button onClick={()=>update(label,rows.filter((_,j)=>j!==i))}>Remove</button>}</div>;
            })}
            {repeated.includes(label) && <button onClick={()=>update(label,[...rows,""])}>+ Add {label}</button>}
          </div>)}
      </> : <>
        <h2>{preview ? "Confirm configuration" : "Review your setup"}</h2>
        {summary.map(({title,fields},i)=><article key={title}>
          <button onClick={()=>go(i)}>Edit step {i+1}</button><h3>{title}</h3>
          {Object.entries(fields).map(([label,values])=><div key={label}><b>{label}</b> · {values.join(", ") || "None"}</div>)}
        </article>)}
        <label>Additional instructions (optional)
          <textarea value={request} maxLength={12000} onChange={e=>change({request:e.target.value})}/>
        </label>
        <small>For new tables and employee fields only. Preview sends these instructions and schema details to the configured model. Leave out sensitive data.</small>
        {preview && <p role="status">New invitations ({preview.invites.length}) · {preview.invites.join(", ") || "None"}</p>}
      </>}
      {error && <p role="alert">{error}</p>}
      <footer>
        <button disabled={!page} onClick={()=>go(page-1)}>Back</button>
        {step ? <button onClick={()=>go(page+1)}>{page===4 ? "Review setup" : "Next"}</button> :
          preview ? <button onClick={()=>send(preview.markdown,clear)}>Approve and save</button> :
          <button onClick={()=>check(serialize(steps),request.trim(),show)}>Preview configuration</button>}
      </footer>
    </fieldset>
  </section></main>;
}
