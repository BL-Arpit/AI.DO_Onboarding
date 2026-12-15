// @vitest-environment jsdom
import React from "react";
import { afterEach, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import ConfigStudio, { ActionProposal, companyMarkdown } from "./ConfigStudio";

afterEach(() => { cleanup(); vi.restoreAllMocks(); });
const session = { csrf_token: "csrf", user: { id: "sa", role: "super_admin" } };
const company = { name: "Test company", address: "", roles: ["super_admin", "owner", "hr_admin", "employee"], fields: [{ id: "name", key: "name", label: "Name", type: "text", required: true, private: false }, { id: "email", key: "email", label: "Email", type: "text", required: true, private: false }], documents: [], steps: [{ id: "draft", label: "Draft", owner: "employee" }], views: [{ id: "employees", label: "Employee list", entity: "employees", columns: ["name", "email"] }] };

it("starts guided and updates the live form when a suggested detail is added", async () => {
  const config = { version: 1, company, simple_company: company, rules: [], company_md: companyMarkdown(company), rules_md: "# Roles\n" };
  global.fetch = vi.fn(async path => ({ ok: true, json: async () => path.endsWith("versions") ? [] : config }));
  render(<ConfigStudio session={session} />);
  await screen.findByRole("heading", { name: "Company settings" });
  expect(screen.queryByLabelText("company.md")).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "Employee details" }));
  fireEvent.click(screen.getByRole("button", { name: "+ Emergency contact" }));
  const preview = screen.getByRole("complementary", { name: "Live employee preview" });
  expect(within(preview).getByText(/Emergency contact/)).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Raw Markdown" }));
  expect(screen.getByLabelText("company.md").value).toContain("Emergency contact");
});

it("generic proposal confirms only through the shared endpoint and carries CSRF", async () => {
  global.fetch = vi.fn(async () => ({ ok: true, json: async () => ({ status: "completed", completed: [] }) }));
  render(<ActionProposal session={session} proposal={{ token: "opaque", steps: [{ action: "employee.update" }], dry_run: [{ count: 1, sample: [{ name: "Test person" }] }], unchanged: ["Other tenants"] }} />);
  fireEvent.click(screen.getByRole("button", { name: "Confirm" }));
  await screen.findByText("Changes saved");
  expect(fetch.mock.calls[0][0]).toBe("/api/actions/opaque/confirm");
  expect(fetch.mock.calls[0][1].headers["X-CSRF-Token"]).toBe("csrf");
});

it("card-to-Markdown serialization retains one item per line and private/required hints", () => {
  const value = companyMarkdown({ ...company, fields: [...company.fields, { id: "emergency", key: "emergency", label: "Emergency contact", type: "phone", required: true, private: true }] });
  expect(value).toContain("- Emergency contact (phone; required; private)");
  expect(value).not.toContain("GSTIN");
});
