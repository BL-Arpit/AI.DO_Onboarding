// HR review drawer. Display only the server-rendered page, never the source file.
import React, {useEffect, useRef, useState} from "react";
import {ArrowLeft, ChevronLeft, ChevronRight, Maximize2, Minimize2, X, FileText} from "lucide-react";
import "./document-panel.css";

/** Display one document page on a canvas and report the page count. */
function Page({id, number, onCount}) {
  const canvas = useRef(null);
  const [status, setStatus] = useState("Loading page…");
  useEffect(() => {
    const ctrl = new AbortController();
    /** Fetch the page image and paint it only while the request is active. */
    async function load() {
      const res = await fetch("/api/hr/documents/" + encodeURIComponent(id) + "?page=" + number,
        {signal:ctrl.signal, cache:"no-store", credentials:"same-origin"});
      if (!res.ok) throw new Error();
      const image = await createImageBitmap(await res.blob());
      if (!ctrl.signal.aborted) {
        const el = canvas.current;
        el.width = image.width;
        el.height = image.height;
        el.getContext("2d").drawImage(image, 0, 0);
        onCount(Number(res.headers.get("X-Page-Count")) || 1);
        setStatus("");
      }
      image.close();
    }
    load().catch(() => {
      if (!ctrl.signal.aborted) setStatus("Page unavailable. Reopen the document to check access.");
    });
    return () => ctrl.abort();
  }, [id, number, onCount]);
  return <div className="doc-page">{status && <p role="status">{status}</p>}
    <canvas ref={canvas} hidden={!!status} aria-label={"Document page " + number}
      onContextMenu={e => e.preventDefault()} /></div>;
}

/** Let HR select and preview uploaded documents. */
export default function DocumentPanel({api, close}) {
  const [docs, setDocs] = useState([]);
  const [status, setStatus] = useState("Loading documents…");
  const [query, search] = useState("");
  const [selected, select] = useState(null);
  const [expanded, expand] = useState(false);
  const [page, move] = useState(1);
  const [count, setCount] = useState(1);
  useEffect(() => {
    const ctrl = new AbortController();
    api("/api/hr/documents", {signal: ctrl.signal}).then(rows => {
      setDocs(rows);
      setStatus(rows.length ? "" : "No submitted PDFs or images yet.");
    }).catch(e => {if (!ctrl.signal.aborted) setStatus(e.message);});
    return () => ctrl.abort();
  }, []);
  const matches = docs.filter(d => (d.name + " " + d.kind.replaceAll("_"," ")).toLowerCase().includes(query.trim().toLowerCase()));
  return <aside className={"sheet-panel doc-panel" + (expanded ? " expanded" : "")}
    aria-label="Submitted documents" onKeyDown={e => {if (e.key === "Escape") close();}}>
    <header>
      {selected && <button aria-label="All documents" onClick={() => select(null)}><ArrowLeft /></button>}
      <div className="sheet-name"><b>{selected?.name || "Submitted documents"}</b>
        <small>{selected ? selected.kind.replaceAll("_"," ") : "PDF and images · Read only"}</small></div>
      <button aria-label={expanded ? "Restore panel" : "Expand panel"} onClick={() => expand(!expanded)}>
        {expanded ? <Minimize2/> : <Maximize2/>}</button>
      <button aria-label="Close documents" onClick={close}><X/></button>
    </header>
    {selected ? <>
      <Page key={selected.id + ":" + page} id={selected.id} number={page} onCount={setCount}/>
      <footer><button disabled={page === 1} aria-label="Previous page" onClick={() => move(page-1)}><ChevronLeft/></button>
        <span>Page {page} of {count}</span>
        <button disabled={page >= count} aria-label="Next page" onClick={() => move(page+1)}><ChevronRight/></button></footer>
    </> : <div className="doc-list">
      <input autoFocus type="search" aria-label="Search submitted documents" placeholder="Search by employee or document" value={query} onChange={e=>search(e.target.value)}/>
      {(status || !matches.length) && <p role="status">{status || "No matching documents."}</p>}
      {matches.map(d => <button key={d.id} onClick={()=>{move(1); setCount(1); select(d);}}>
        <FileText/><span><b>{d.name}</b><small>{d.kind.replaceAll("_"," ")} · {d.status}</small></span><ChevronRight/></button>)}
    </div>}
  </aside>;
}
