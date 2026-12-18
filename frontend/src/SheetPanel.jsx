// Edit a paginated snapshot beside chat. Only saved revisions reach the assistant.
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
export default function SheetPanel({
  id,
  thread,
  api,
  busy,
  dirty,
  close,
  saved,
  review,
}) {
  const [sheet, setSheet] = useState(null),
    [error, setError] = useState(""),
    [saving, setSaving] = useState(false);
  const [expanded, expand] = useState(
      () => new URLSearchParams(location.search).get("sheet") === id,
    ),
    [filter, search] = useState(""),
    [page, move] = useState(0);
  const [changes, update] = useState(new Map()),
    grid = useRef(null);
  const directory = id === "employees";
  const path = "/api/sheets/" + encodeURIComponent(id);
  useEffect(() => {
    const controller = new AbortController();
    api(path, { signal: controller.signal })
      .then(setSheet)
      .catch((e) => {
        if (!controller.signal.aborted) setError(e.message);
      });
    function guard(e) {
      if (dirty.current) {
        e.preventDefault();
        e.returnValue = "";
      }
    }
    window.addEventListener("beforeunload", guard);
    return () => {
      controller.abort();
      window.removeEventListener("beforeunload", guard);
    };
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
  function edit(i, key, value) {
    const next = new Map(changes),
      cell = i + ":" + key;
    if (value === String(rows[i][key] ?? "")) next.delete(cell);
    else next.set(cell, { row: i, column: key, value });
    dirty.current = next.size > 0;
    update(next);
    setError("");
  }
  async function save() {
    setSaving(true);
    setError("");
    try {
      const revision = await api(path + "/revisions", {
        method: "POST",
        body: { thread_id: thread, edits: Array.from(changes.values()) },
      });
      dirty.current = false;
      update(new Map());
      await saved(revision.id);
    } catch (e) {
      setError(e.message);
    } finally {
      setSaving(false);
    }
  }
  function navigate(e) {
    if (e.key !== "Enter" || e.nativeEvent.isComposing) return;
    e.preventDefault();
    const cell = e.target.closest("td");
    const row = e.shiftKey
      ? cell.parentElement.previousElementSibling
      : cell.parentElement.nextElementSibling;
    row?.cells[cell.cellIndex]?.querySelector("input")?.focus();
  }
  function changePage(n) {
    move(n);
    grid.current.scrollTop = 0;
  }
  return (
    <aside
      className={"sheet-panel" + (expanded ? " expanded" : "")}
      aria-label="Spreadsheet editor"
      onKeyDown={(e) => {
        if (e.key === "Escape" && !saving) expanded ? expand(false) : close();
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
        {!changes.size && sheet && (
          <a
            className="new-sheet"
            href={"/?sheet=" + encodeURIComponent(id)}
            aria-label="Open saved spreadsheet in new tab"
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
        <button
          aria-label="Close spreadsheet"
          disabled={saving}
          onClick={close}
        >
          <X />
        </button>
      </header>
      <div className="sheet-tools">
        <label>
          <Search size={16} />
          <input
            type="search"
            placeholder="Find in saved rows"
            aria-label="Find in saved rows"
            value={filter}
            onChange={(e) => {
              search(e.target.value);
              changePage(0);
            }}
          />
        </label>
        <span role="status">
          {directory
            ? "Read only"
            : saving
              ? "Saving…"
              : changes.size
                ? changes.size + " edited"
                : "Saved"}
        </span>
      </div>
      <div className="sheet-grid" ref={grid}>
        {sheet ? (
          <table aria-label={directory ? "Employees" : "Editable data"}>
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
            <tbody onKeyDown={navigate}>
              {indices.slice(page * size, (page + 1) * size).map((i) => (
                <tr key={i}>
                  <th scope="row">{i + 1}</th>
                  {columns.map((k) => {
                    if (directory)
                      return (
                        <td key={k} className="employee-value">
                          {String(rows[i][k] ?? "—")}
                        </td>
                      );
                    const change = changes.get(i + ":" + k);
                    return (
                      <td key={k} className={change ? "edited" : ""}>
                        <input
                          aria-label={k + " row " + (i + 1)}
                          value={change?.value ?? rows[i][k] ?? ""}
                          disabled={saving}
                          maxLength={32767}
                          onChange={(e) => edit(i, k, e.target.value)}
                        />
                      </td>
                    );
                  })}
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
          <small>
            {changes.size
              ? "Save edits before AI review."
              : "AI reviews this saved version."}
          </small>
          {changes.size > 0 ? (
            <>
              <button
                disabled={saving}
                onClick={() => {
                  dirty.current = false;
                  update(new Map());
                  setError("");
                }}
              >
                Reset
              </button>
              <button
                className="accent"
                disabled={saving || busy}
                onClick={save}
              >
                Save edits
              </button>
            </>
          ) : (
            <button
              className="accent"
              disabled={!sheet || saving || busy}
              onClick={() => {
                expand(false);
                review(id);
              }}
            >
              <Sparkles />
              Review with AI
            </button>
          )}
        </footer>
      )}
    </aside>
  );
}
