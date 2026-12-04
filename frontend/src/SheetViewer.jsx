import React, { useEffect, useMemo, useRef, useState } from "react";
import {
  flexRender,
  getCoreRowModel,
  useReactTable,
} from "@tanstack/react-table";
import { useVirtualizer } from "@tanstack/react-virtual";
import { call } from "./FeaturePanels";
export default function SheetViewer({ id, session, close, full = false }) {
  const [data, setData] = useState(null),
    [error, setError] = useState(""),
    [busy, setBusy] = useState(false),
    [search, setSearch] = useState(""),
    [sort, setSort] = useState(""),
    [direction, setDirection] = useState("asc"),
    [offset, setOffset] = useState(0),
    [filter, setFilter] = useState(""),
    [value, setValue] = useState("");
  const scroller = useRef();
  const params = new URLSearchParams({
    offset: String(offset),
    limit: "500",
    search,
    direction,
    ...(sort ? { sort } : {}),
    ...(filter ? { filter_column: filter, filter_value: value } : {}),
  }).toString();
  useEffect(() => {
    let live = true;
    setBusy(true);
    setError("");
    const timer = setTimeout(
      () =>
        call("/api/sheets/" + id + "?" + params, session)
          .then((d) => {
            if (live) setData(d);
          })
          .catch((e) => {
            if (live) setError(e.message);
          })
          .finally(() => {
            if (live) setBusy(false);
          }),
      180,
    );
    return () => {
      live = false;
      clearTimeout(timer);
    };
  }, [id, params]);
  const columns = useMemo(
    () =>
      (data?.columns || []).map((c) => ({
        accessorKey: c.key,
        header: c.label,
        size: 190,
        minSize: 90,
      })),
    [data?.columns],
  );
  const table = useReactTable({
    data: data?.rows || [],
    columns,
    getCoreRowModel: getCoreRowModel(),
    columnResizeMode: "onChange",
  });
  const rows = table.getRowModel().rows;
  const virtual = useVirtualizer({
    count: rows.length,
    getScrollElement: () => scroller.current,
    estimateSize: () => 42,
    overscan: 12,
  });
  const change = (setter) => (e) => {
    setter(e.target.value);
    setOffset(0);
  };
  return (
    <section
      className={"sheet-panel " + (full ? "sheet-full" : "")}
      aria-label="Spreadsheet"
    >
      <div className="feature-buttons">
        <h2>{data?.title || "Spreadsheet"}</h2>
        {!full && (
          <>
            <a href={"/sheets/" + id} target="_blank" rel="noopener noreferrer">
              Full window
            </a>
            <button onClick={close}>Close</button>
          </>
        )}
      </div>
      {error && (
        <p role="alert" className="feature-error">
          {error}
        </p>
      )}
      <div className="feature-buttons">
        <input
          aria-label="Search sheet"
          placeholder="Search visible values"
          value={search}
          onChange={change(setSearch)}
        />
        <select
          aria-label="Filter column"
          value={filter}
          onChange={change(setFilter)}
        >
          <option value="">All columns</option>
          {data?.columns.map((c) => (
            <option key={c.key} value={c.key}>
              {c.label}
            </option>
          ))}
        </select>
        {filter && (
          <input
            aria-label="Filter value"
            value={value}
            onChange={change(setValue)}
            placeholder="Contains…"
          />
        )}
        {["xlsx", "csv"].map((format) => (
          <a
            key={format}
            href={
              "/api/sheets/" +
              id +
              "/download?" +
              new URLSearchParams({
                format,
                search,
                direction,
                ...(sort ? { sort } : {}),
                ...(filter
                  ? { filter_column: filter, filter_value: value }
                  : {}),
              })
            }
          >
            Download {format.toUpperCase()}
          </a>
        ))}
      </div>
      <p>
        {busy
          ? "Loading…"
          : `${data?.total || 0} rows · expires ${data ? new Date(data.expires_at * 1000).toLocaleString() : ""}`}
      </p>
      <div className="sheet-scroll" ref={scroller}>
        <div role="table" style={{ width: table.getTotalSize() }}>
          <div role="row" className="sheet-header">
            {table.getHeaderGroups()[0]?.headers.map((h) => (
              <div
                role="columnheader"
                className="sheet-cell"
                key={h.id}
                style={{ width: h.getSize() }}
              >
                <button
                  onClick={() => {
                    setSort(h.id);
                    setDirection(
                      sort === h.id && direction === "asc" ? "desc" : "asc",
                    );
                    setOffset(0);
                  }}
                >
                  {flexRender(h.column.columnDef.header, h.getContext())}
                  {sort === h.id ? (direction === "asc" ? " ↑" : " ↓") : ""}
                </button>
                <span
                  className="sheet-resize"
                  onMouseDown={h.getResizeHandler()}
                  onTouchStart={h.getResizeHandler()}
                />
              </div>
            ))}
          </div>
          <div style={{ height: virtual.getTotalSize(), position: "relative" }}>
            {virtual.getVirtualItems().map((v) => (
              <div
                role="row"
                key={rows[v.index].id}
                className="sheet-row"
                style={{
                  position: "absolute",
                  top: 0,
                  left: 0,
                  height: v.size,
                  transform: `translateY(${v.start}px)`,
                }}
              >
                {rows[v.index].getVisibleCells().map((c) => (
                  <div
                    role="cell"
                    className="sheet-cell"
                    key={c.id}
                    style={{ width: c.column.getSize() }}
                  >
                    {flexRender(c.column.columnDef.cell, c.getContext())}
                  </div>
                ))}
              </div>
            ))}
          </div>
        </div>
      </div>
      <div className="feature-buttons">
        <button
          disabled={busy || offset === 0}
          onClick={() => setOffset(Math.max(0, offset - 500))}
        >
          Previous
        </button>
        <span>
          Rows {data?.total ? offset + 1 : 0}–
          {Math.min(offset + 500, data?.total || 0)}
        </span>
        <button
          disabled={busy || offset + 500 >= (data?.total || 0)}
          onClick={() => setOffset(offset + 500)}
        >
          Next
        </button>
      </div>
    </section>
  );
}
