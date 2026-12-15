import React, {useEffect, useState} from "react";
import {ActionProposal, studioCall} from "./ConfigStudio";

export function CatalogSheet({data, session}) {
  const [page, setPage] = useState(0), [records, setRecords] = useState(null), [error, setError] = useState("");
  useEffect(() => {
    const controller = new AbortController();
    studioCall(`/api/agent/views/${data.id}?limit=100&offset=${page * 100}`, session, "GET", undefined, controller.signal)
      .then(setRecords).catch(e => {if (e.name !== "AbortError") setError(e.message);});
    return () => controller.abort();
  }, [data.id, page]);
  return <section className="config-studio"><h2>{data.title || "Records"}</h2>{error && <p role="alert">{error}</p>}
    <p><a href={`/api/agent/views/${data.id}/download/csv`}>Download CSV</a> · <a href={`/api/agent/views/${data.id}/download/xlsx`}>Download Excel</a></p>
    {records && <><div style={{overflowX:"auto"}}><table><thead><tr>{records.columns.map(c => <th key={c.key}>{c.label || c.key}</th>)}</tr></thead><tbody>{records.rows.map((r, i) => <tr key={i}>{records.columns.map(c => <td key={c.key}>{String(r[c.key] ?? "")}</td>)}</tr>)}</tbody></table></div><button disabled={!page} onClick={() => setPage(page - 1)}>Previous page</button><span> Page {page + 1} </span><button disabled={records.count < 100} onClick={() => setPage(page + 1)}>Next page</button></>}
  </section>;
}

export default function CatalogWorkspace({session}) {
  const [schema, setSchema] = useState(null), [values, setValues] = useState({}), [proposal, setProposal] = useState(null), [sheet, setSheet] = useState(null), [error, setError] = useState("");
  useEffect(() => {studioCall("/api/agent/schema", session).then(setSchema).catch(e => setError(e.message));}, []);
  async function create(e) {
    e.preventDefault(); setError("");
    try {setProposal(await studioCall("/api/actions/propose", session, "POST", {steps:[{action:"employee.create", arguments:{values}}]}));}
    catch (e) {setError(e.message);}
  }
  async function open(view) {
    try {setSheet(await studioCall(`/api/agent/views/open/${view.id}`, session, "POST"));}
    catch(e) {setError(e.message);}
  }
  return <section className="config-studio"><h2>Employee records</h2>{schema?.can_export_master && <p><a href="/api/agent/master.xlsx">Download master Excel</a></p>}{error && <p role="alert">{error}</p>}
    {schema?.actions.includes("employee.create") && <form className="studio-editor" onSubmit={create}><h3>Add employee</h3>{schema.fields.map(field => <label key={field.id}>{field.label}{field.required ? " *" : ""}{field.type === "choice" || field.type === "boolean" ? <select required={field.required} value={String(values[field.key] ?? "")} onChange={e => setValues({...values, [field.key]: field.type === "boolean" ? e.target.value === "true" : e.target.value})}><option value="">Choose</option>{(field.type === "boolean" ? ["true", "false"] : field.enum || []).map(v => <option key={v} value={v}>{v}</option>)}</select> : <input required={field.required} type={({number:"number", date:"date", email:"email", phone:"tel"})[field.type] || "text"} value={values[field.key] ?? ""} onChange={e => setValues({...values, [field.key]: field.type === "number" && e.target.value !== "" ? Number(e.target.value) : e.target.value})}/>}</label>)}<button>Review employee</button></form>}
    <div className="feature-buttons">{schema?.views.filter(v => v.columns.length).map(v => <button key={v.id} onClick={() => open(v)}>Open {v.label}</button>)}</div>
    {proposal && <ActionProposal key={proposal.token} proposal={proposal} session={session} onComplete={r => {if(r.status === "completed") setValues({});}}/>}
    {sheet && <CatalogSheet key={sheet.id} data={sheet} session={session}/>}
  </section>;
}
