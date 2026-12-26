// Regression tests for vision-results — Render runtime cards and submit explicit review decisions.
// @vitest-environment jsdom
import React from "react";
import { it, expect, afterEach } from "vitest";
import { render, screen, cleanup } from "@testing-library/react";
import { RuntimeResult } from "./vision-results";
afterEach(cleanup);
it("omits empty result tables and their headings, including historical results", () => {
  const { container } = render(
    <RuntimeResult
      data={[
        { type: "runtime_table", title: "Employees", rows: [] },
        { type: "runtime_table", title: "Workflows", rows: [] },
      ]}
    />,
  );
  expect(container.textContent).toBe("");
  expect(container.querySelector("table")).toBeNull();
});
it("shows actual approver accounts in a populated result", () => {
  render(
    <RuntimeResult
      data={{
        type: "runtime_table",
        title: "HR approvers",
        columns: ["name", "email", "role"],
        rows: [
          {
            name: "Reviewer",
            email: "reviewer@example.com",
            role: "hr_approver",
          },
        ],
      }}
    />,
  );
  expect(screen.getByText("Reviewer")).toBeTruthy();
  expect(screen.getByRole("table")).toBeTruthy();
});
