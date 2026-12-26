// Read-only, paginated preview for employees and uploaded workbooks.
import React, { useState, useEffect, useRef } from "react";
import {
  FileSpreadsheet,
  ExternalLink,
  Maximize2,
  Minimize2,
  X,
  Search,
  ChevronLeft,
  ChevronRight,
  Sparkles,
} from "lucide-react";

const size = 30;
/** Show a paginated spreadsheet preview alongside the conversation. */
export default function SheetPanel({ id, api, busy, close, review }) {
  const [sheet, setSheet] = useState(null),
    [error, setError] = useState("");
  const [expanded, expand] = useState(
      () => new URLSearchParams(location.search).get("sheet") === id,
    ),
    [filter, search] = useState(""),
    [page, move] = useState(0);
  const grid = useRef(null);
  const directory = id === "employees";
  const path = "/api/sheets/" + encodeURIComponent(id);
  useEffect(() => {
    const controller = new AbortController();
    api(path, { signal: controller.signal })
      .then(setSheet)
      .catch((e) => {
        if (!controller.signal.aborted) setError(e.message);
      });
    return () => controller.abort();
  }, [id]);
  const rows = sheet?.rows || [],
    columns = sheet?.columns || Object.keys(rows[0] || {});
  const indices = React.useMemo(
    () =>
      rows
        .map((_, i) => i)
        .filter(
          (i) =>
            !filter ||
            Object.values(rows[i]).some((v) =>
              String(v ?? "")
                .toLowerCase()
                .includes(filter.toLowerCase()),
            ),
        ),
    [sheet, filter],
  );
  const pages = Math.max(1, Math.ceil(indices.length / size));
  /** Scroll the grid to the top when switching pages. */
  function changePage(n) {
    move(n);
    grid.current.scrollTop = 0;
  }
  return (
    <aside
      className={"sheet-panel" + (expanded ? " expanded" : "")}
      aria-label="Spreadsheet editor"
      onKeyDown={(e) => {
        if (e.key === "Escape") expanded ? expand(false) : close();
      }}
    >
      <header>
        <span className="file-symbol">
          <FileSpreadsheet size={21} />
        </span>
        <div className="sheet-name">
          <b title={sheet?.filename}>{sheet?.filename || "Spreadsheet"}</b>
          <small>
            {rows.length} {rows.length === 1 ? "row" : "rows"} ·{" "}
            {columns.length} {columns.length === 1 ? "column" : "columns"} ·
            {directory ? "Directory" : "Import preview"}
          </small>
        </div>
        {sheet && (
          <a
            className="new-sheet"
            href={"/?sheet=" + encodeURIComponent(id)}
            aria-label="Open preview in new tab"
            target="_blank"
            rel="noopener noreferrer"
          >
            <ExternalLink size={17} />
          </a>
        )}
        <button
          aria-label={expanded ? "Restore split view" : "Expand spreadsheet"}
          onClick={() => expand(!expanded)}
        >
          {expanded ? <Minimize2 /> : <Maximize2 />}
        </button>
        <button aria-label="Close spreadsheet" onClick={close}>
          <X />
        </button>
      </header>
      <div className="sheet-tools">
        <label>
          <Search size={16} />
          <input
            type="search"
            placeholder="Search rows"
            aria-label="Search rows"
            value={filter}
            onChange={(e) => {
              search(e.target.value);
              changePage(0);
            }}
          />
        </label>
        <span role="status">Read only</span>
      </div>
      <div className="sheet-grid" ref={grid}>
        {sheet ? (
          <table aria-label={directory ? "Employees" : "Excel preview"}>
            <thead>
              <tr>
                <th>#</th>
                {columns.map((k) => (
                  <th key={k} scope="col">
                    {k.replaceAll("_", " ")}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {indices.slice(page * size, (page + 1) * size).map((i) => (
                <tr key={i}>
                  <th scope="row">{i + 1}</th>
                  {columns.map((k) => (
                    <td key={k}>{String(rows[i][k] ?? "—")}</td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        ) : (
          !error && <p>Opening spreadsheet…</p>
        )}
        {sheet && !indices.length && <p>No matching rows.</p>}
      </div>
      <div className="sheet-pages">
        <span>
          Page {page + 1} of {pages}
        </span>
        <button
          aria-label="Previous rows"
          disabled={!page}
          onClick={() => changePage(page - 1)}
        >
          <ChevronLeft />
        </button>
        <button
          aria-label="Next rows"
          disabled={page + 1 >= pages}
          onClick={() => changePage(page + 1)}
        >
          <ChevronRight />
        </button>
      </div>
      {error && <p role="alert">{error}</p>}
      {!directory && (
        <footer>
          <button
            className="accent"
            disabled={!sheet || busy}
            onClick={() => {
              expand(false);
              review(id);
            }}
          >
            <Sparkles />
            Review with AI
          </button>
        </footer>
      )}
    </aside>
  );
}
