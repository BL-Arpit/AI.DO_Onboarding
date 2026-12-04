// @vitest-environment jsdom
import React from "react";
import { afterEach, beforeEach, it, expect, vi } from "vitest";
import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { App } from "./main";
import { CompanyConfig, CompanyHistory } from "./FeaturePanels";
const session = {
  csrf_token: "csrf",
  user: { id: "sa", role: "super_admin", tenant_id: "company", name: "Admin" },
};
const versions = [
  {
    version: 2,
    markdown: "# Company\ndisplay_name: Current Company",
    created: 1700000000,
  },
  {
    version: 1,
    markdown: "# Company\ndisplay_name: Past Company",
    created: 1690000000,
  },
];
const proposal = {
  confirmation_id: "p",
  company_name: "Current Company",
  owner_invitation: { email: "owner@example.org" },
  diff: {
    added_fields: ["department"],
    removed_fields: [],
    changed_fields: [],
    document_rules: {},
  },
};
afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});
beforeEach(() => {
  window.matchMedia = vi.fn(() => ({ matches: true }));
  HTMLElement.prototype.scrollTo = vi.fn();
  HTMLElement.prototype.scrollIntoView = vi.fn();
});
function server(
  initialMessages = [{ role: "assistant", text: "Your company is ready." }],
) {
  let messages = initialMessages;
  global.fetch = vi.fn(async (path, options = {}) => {
    const method = options.method || "GET";
    let data;
    if (path === "/api/auth/session") data = session;
    else if (path === "/api/conversations")
      data = { conversations: [{ id: "thread" }] };
    else if (path === "/api/conversations/thread")
      data = { id: "thread", offset: 0, messages };
    else if (path === "/api/conversations/thread/turn") {
      const body = JSON.parse(options.body);
      messages = [
        ...messages,
        { role: "user", text: body.text },
        { role: "assistant", text: "Reply to " + body.text },
      ];
      data = { id: "thread", offset: 0, messages };
    } else if (path === "/api/organizations/current") data = { fields: [] };
    else if (path === "/api/organizations/setup-state")
      data = { owner_assigned: true, company_registered: true };
    else if (path === "/api/company-config/versions") data = versions;
    else if (path === "/api/company-config/preview") data = proposal;
    else if (path === "/api/company-config/apply")
      data = { version: 3, invitations: [] };
    else if (path === "/api/feature-actions/p" && method === "DELETE")
      data = { cancelled: true };
    else if (path === "/api/company-config/rollback/1/preview")
      data = { ...proposal, company_name: "Past Company" };
    else throw new Error("Unexpected " + method + " " + path);
    return { ok: true, status: 200, json: async () => data };
  });
}
async function open(name) {
  fireEvent.click(
    screen.getByRole("button", { name: "Actions and attachments" }),
  );
  fireEvent.click(screen.getByRole("button", { name }));
}
async function send(text) {
  fireEvent.change(
    screen.getByRole("textbox", { name: "Message Onboarding" }),
    { target: { value: text } },
  );
  fireEvent.click(screen.getByRole("button", { name: "Send message" }));
  return screen.findByText("Reply to " + text);
}
it("anchors an open settings card before later chat messages instead of pinning it to the bottom", async () => {
  server();
  render(<App features={{ FEATURE_COMPANY_CONFIG_MD: true }} />);
  await screen.findByText("Your company is ready.");
  await open("Onboarding settings");
  await screen.findByLabelText("Settings file");
  const card = screen.getByRole("region", {
    name: "Onboarding settings in chat",
  });
  const reply = await send("Who is the owner?");
  expect(
    card.compareDocumentPosition(reply) & Node.DOCUMENT_POSITION_FOLLOWING,
  ).not.toBe(0);
  expect(screen.getByLabelText("Settings file").value).toContain(
    "Current Company",
  );
});
it("collapses saved settings and keeps the receipt before the next conversation turn", async () => {
  server();
  render(<App features={{ FEATURE_COMPANY_CONFIG_MD: true }} />);
  await screen.findByText("Your company is ready.");
  await open("Onboarding settings");
  await screen.findByLabelText("Settings file");
  await waitFor(() =>
    expect(screen.getByRole("button", { name: "Save settings" }).disabled).toBe(
      false,
    ),
  );
  fireEvent.click(screen.getByRole("button", { name: "Save settings" }));
  await screen.findByText("Save these settings?");
  expect(
    fetch.mock.calls.some(([p]) => p === "/api/company-config/apply"),
  ).toBe(false);
  fireEvent.click(screen.getByRole("button", { name: "Save", exact: true }));
  await screen.findByText("Settings saved.");
  expect(screen.queryByLabelText("Settings file")).toBeNull();
  const card = screen.getByRole("region", {
    name: "Onboarding settings in chat",
  });
  const reply = await send("List the HR team");
  expect(
    card.compareDocumentPosition(reply) & Node.DOCUMENT_POSITION_FOLLOWING,
  ).not.toBe(0);
  expect(screen.queryByText("Review rollback")).toBeNull();
});
it("exposes one settings entry and keeps past files in a separate read-only view", async () => {
  server();
  render(<App features={{ FEATURE_COMPANY_CONFIG_MD: true }} />);
  await screen.findByText("Your company is ready.");
  fireEvent.click(
    screen.getByRole("button", { name: "Actions and attachments" }),
  );
  expect(
    screen.getAllByRole("button", { name: "Onboarding settings" }),
  ).toHaveLength(1);
  expect(
    screen.queryByRole("button", { name: "Configure company" }),
  ).toBeNull();
  expect(
    screen.queryByRole("button", { name: "Configure onboarding" }),
  ).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "Past settings" }));
  await screen.findByText("Version 2 · Current");
  expect(screen.queryByLabelText("Settings file")).toBeNull();
  expect(screen.queryByRole("button", { name: "Validate" })).toBeNull();
  fireEvent.click(screen.getAllByRole("button", { name: "View file" })[1]);
  expect(screen.getByText(/display_name: Past Company/)).toBeTruthy();
  expect(
    fetch.mock.calls.some(([p]) => p === "/api/company-config/apply"),
  ).toBe(false);
});
it("using an older file still requires a server-owned save confirmation", async () => {
  server();
  const applied = vi.fn();
  render(<CompanyHistory session={session} onApplied={applied} />);
  await screen.findByText("Version 1");
  fireEvent.click(screen.getByRole("button", { name: "Use these settings" }));
  await screen.findByText("Use these past settings?");
  expect(
    fetch.mock.calls.some(([p]) => p === "/api/company-config/apply"),
  ).toBe(false);
  fireEvent.click(
    screen.getByRole("button", { name: "Use settings", exact: true }),
  );
  await waitFor(() =>
    expect(applied).toHaveBeenCalledWith({ version: 3, invitations: [] }),
  );
  const request = fetch.mock.calls.find(
    ([p]) => p === "/api/company-config/apply",
  );
  expect(JSON.parse(request[1].body)).toEqual({ confirmation_id: "p" });
});
it("loads the actual saved Markdown and lets the user keep editing without applying", async () => {
  server();
  render(<CompanyConfig session={session} onApplied={vi.fn()} />);
  await waitFor(() =>
    expect(screen.getByLabelText("Settings file").value).toBe(
      versions[0].markdown,
    ),
  );
  fireEvent.click(screen.getByRole("button", { name: "Save settings" }));
  await screen.findByText("Save these settings?");
  fireEvent.click(screen.getByRole("button", { name: "Keep editing" }));
  await waitFor(() =>
    expect(screen.queryByText("Save these settings?")).toBeNull(),
  );
  expect(
    fetch.mock.calls.some(
      ([p, o]) => p === "/api/feature-actions/p" && o.method === "DELETE",
    ),
  ).toBe(true);
  expect(
    fetch.mock.calls.some(([p]) => p === "/api/company-config/apply"),
  ).toBe(false);
  expect(screen.getByLabelText("Settings file").disabled).toBe(false);
});

it("keeps settings above the first new message in an initially empty chat", async () => {
  server([]);
  render(<App features={{ FEATURE_COMPANY_CONFIG_MD: true }} />);
  await screen.findByRole("button", { name: "Actions and attachments" });
  await open("Onboarding settings");
  await screen.findByLabelText("Settings file");
  const card = screen.getByRole("region", {
    name: "Onboarding settings in chat",
  });
  const reply = await send("Show company details");
  expect(
    card.compareDocumentPosition(reply) & Node.DOCUMENT_POSITION_FOLLOWING,
  ).not.toBe(0);
});
