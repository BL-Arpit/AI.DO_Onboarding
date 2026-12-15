// @vitest-environment jsdom
import React from "react";
import { afterEach, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { Card, SchemaInput, parseInput, App } from "./main.jsx";
afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});
it("renders a new schema field without adding a feature component", () => {
  const changed = vi.fn();
  render(
    <SchemaInput
      name="Office code"
      schema={{ type: "string" }}
      value=""
      onChange={changed}
    />,
  );
  fireEvent.change(screen.getByLabelText("Office code"), {
    target: { value: "OD-01" },
  });
  expect(changed).toHaveBeenCalledWith("OD-01");
});
it("proposals require an explicit Confirm action", () => {
  const decide = vi.fn();
  render(
    <Card
      card={{
        kind: "proposal",
        id: "p",
        title: "Add record",
        changes: [{ name: "Synthetic" }],
      }}
      onDecide={decide}
    />,
  );
  expect(decide).not.toHaveBeenCalled();
  fireEvent.click(screen.getByRole("button", { name: "Confirm" }));
  expect(decide).toHaveBeenCalledWith(
    expect.objectContaining({ id: "p" }),
    "confirm",
  );
});
it("table cards open generic records without domain panels", () => {
  const open = vi.fn();
  render(
    <Card
      card={{
        kind: "table",
        title: "Custom records",
        entity: "employees",
        rows: [{ id: "r", name: "Synthetic" }],
      }}
      onOpen={open}
    />,
  );
  fireEvent.click(screen.getByRole("button", { name: "Open" }));
  expect(open).toHaveBeenCalledWith("employees", "r");
});
it("parses nested array input using the operation schema", () => {
  expect(
    parseInput(
      { values: '[{"label":"base","annual_amount":1}]' },
      { type: "object", properties: { values: { type: "array" } } },
    ),
  ).toEqual({ values: [{ label: "base", annual_amount: 1 }] });
});
it("shows login when no server session exists", async () => {
  vi.spyOn(globalThis, "fetch").mockResolvedValue({
    ok: false,
    status: 401,
    json: async () => ({ error: "Please sign in." }),
  });
  render(<App />);
  expect(await screen.findByRole("button", { name: "Sign in" })).toBeTruthy();
});
