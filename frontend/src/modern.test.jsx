// @vitest-environment jsdom
import React from "react";
import { afterEach, beforeEach, it, expect, vi } from "vitest";
import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import AuthScreen from "./AuthScreen";
import DirectoryTable from "./DirectoryTable";
import { App } from "./main";
function roleplayServer(data, features = {}) {
  const session = { csrf_token: "csrf", user: { id: "hr", role: "hr_admin", tenant_id: "company", name: "HR" } };
  const routes = {
    "/api/auth/session": session,
    "/api/conversations": { conversations: [{ id: "thread" }] },
    "/api/conversations/thread": { id: "thread", messages: [{ role: "assistant", text: "Recorded reply", data }], offset: 0 },
    "/api/organizations/current": { fields: [] },
    "/api/organizations/setup-state": { owner_assigned: true, company_registered: true },
    "/api/onboarding/employees": { employees: [] },
    "/api/offers/signatories": [],
    "/api/offers/defaults": { validity_days: 14 },
  };
  global.fetch = vi.fn(async path => ({ ok: true, status: 200, json: async () => routes[path] || [] }));
  return render(<App features={features} />);
}
it("shows provider blocking as a waiting state without a confirmation button", async () => {
  roleplayServer({ type: "provider_blocked", status: "blocked", retry_after: "2" });
  await screen.findByText(/Try again after 2 seconds/);
  expect(screen.queryByRole("button", { name: "Confirm change" })).toBeNull();
  expect(screen.getByRole("textbox", { name: "Message Onboarding" })).toBeTruthy();
});
it("opens the actual offer workspace from a chat explanation", async () => {
  roleplayServer({ type: "offer_workspace" }, { FEATURE_OFFER_LETTER: true });
  fireEvent.click(await screen.findByRole("button", { name: "Open offer letters" }));
  await screen.findByRole("button", { name: "← Back to chat" });
  await screen.findByText(/Generate an offer, review the terms/);
});
afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});
beforeEach(() => {
  window.matchMedia = vi.fn(() => ({
    matches: true,
    addListener() {},
    removeListener() {},
  }));
  HTMLElement.prototype.scrollTo = vi.fn();
});
it("places Google sign-in inside the login form area and preserves email login payload", () => {
  const submit = vi.fn();
  render(<AuthScreen googleEnabled onSubmit={submit} />);
  expect(
    screen
      .getByRole("link", { name: "Continue with Google" })
      .getAttribute("href"),
  ).toBe("/api/auth/google/start");
  fireEvent.change(screen.getByLabelText("Work email"), {
    target: { value: "hr@example.org" },
  });
  fireEvent.change(screen.getByLabelText("Password"), {
    target: { value: "test-password" },
  });
  fireEvent.click(screen.getByRole("button", { name: "Show password" }));
  expect(screen.getByLabelText("Password").type).toBe("text");
  fireEvent.click(screen.getByRole("button", { name: "Sign in" }));
  expect(submit).toHaveBeenCalledWith({
    email: "hr@example.org",
    password: "test-password",
  });
});
it("hides Google when disabled and preserves temporary password fields", () => {
  const submit = vi.fn();
  render(<AuthScreen change onSubmit={submit} />);
  expect(
    screen.queryByRole("link", { name: "Continue with Google" }),
  ).toBeNull();
  fireEvent.change(screen.getByLabelText("Temporary password"), {
    target: { value: "temporary" },
  });
  fireEvent.change(screen.getByLabelText("New password"), {
    target: { value: "new-password" },
  });
  fireEvent.click(screen.getByRole("button", { name: "Set password" }));
  expect(submit).toHaveBeenCalledWith({
    old_password: "temporary",
    new_password: "new-password",
  });
});
it("renders separate semantic HR and employee tables with only the supplied records", () => {
  const open = vi.fn();
  render(
    <>
      <DirectoryTable
        kind="hr"
        rows={[
          {
            id: "h",
            name: "HR One",
            email: "hr@example.org",
            status: "invited",
          },
        ]}
      />
      <DirectoryTable
        rows={[
          {
            id: "e",
            name: "Employee One",
            email: "e@example.org",
            phone: "9876543210",
            status: "submitted",
          },
        ]}
        onOpen={open}
      />
    </>,
  );
  const hr = screen.getByRole("table", { name: "HR administrator directory" }),
    employee = screen.getByRole("table", { name: "Employee directory" });
  expect(within(hr).getByText("HR One")).toBeTruthy();
  expect(within(hr).queryByText("Employee One")).toBeNull();
  expect(within(employee).getByText("9876543210")).toBeTruthy();
  fireEvent.click(
    within(employee).getByRole("button", { name: "View Employee One" }),
  );
  expect(open.mock.calls[0][0].id).toBe("e");
});
it("keeps an empty directory informative and disables employee actions while busy", () => {
  const open = vi.fn();
  const { rerender } = render(<DirectoryTable kind="hr" />);
  expect(screen.getByText(/No HR administrators yet/)).toBeTruthy();
  rerender(
    <DirectoryTable
      busy
      rows={[{ id: "e", name: "Employee", email: "e@example.org" }]}
      onOpen={open}
    />,
  );
  fireEvent.click(screen.getByRole("button", { name: "View Employee" }));
  expect(open).not.toHaveBeenCalled();
});
it("opens company configuration inline while retaining messages and composer", async () => {
  const session = {
    csrf_token: "csrf",
    user: {
      id: "sa",
      role: "super_admin",
      tenant_id: "company",
      name: "Admin",
    },
  };
  const responses = {
    "/api/auth/session": session,
    "/api/conversations": { conversations: [{ id: "thread" }] },
    "/api/conversations/thread": {
      id: "thread",
      messages: [{ role: "assistant", text: "Your company is ready." }],
      offset: 0,
    },
    "/api/organizations/current": { fields: [] },
    "/api/organizations/setup-state": {
      owner_assigned: true,
      company_registered: true,
    },
    "/api/company-config/versions": [],
  };
  global.fetch = vi.fn(async (path) => ({
    ok: true,
    status: 200,
    json: async () => {
      if (!(path in responses)) throw new Error("Unexpected " + path);
      return responses[path];
    },
  }));
  render(<App features={{ FEATURE_COMPANY_CONFIG_MD: true }} />);
  await screen.findByText("Your company is ready.");
  fireEvent.click(
    screen.getByRole("button", { name: "Actions and attachments" }),
  );
  fireEvent.click(screen.getByRole("button", { name: "Onboarding settings" }));
  await screen.findByLabelText("Settings file");
  expect(screen.getByText("Your company is ready.")).toBeTruthy();
  expect(
    screen.getByRole("textbox", { name: "Message Onboarding" }),
  ).toBeTruthy();
  expect(
    screen.getByRole("region", { name: "Onboarding settings in chat" }),
  ).toBeTruthy();
  expect(screen.queryByRole("dialog")).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "Close settings" }));
  await waitFor(() =>
    expect(screen.queryByLabelText("Settings file")).toBeNull(),
  );
  expect(screen.getByText("Your company is ready.")).toBeTruthy();
});
