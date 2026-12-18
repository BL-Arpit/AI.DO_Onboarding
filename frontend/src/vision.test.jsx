// Regression tests for vision — Check active chat controls, sign-in, uploads and focus retention.
// @vitest-environment jsdom
import React from "react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import {
  render,
  screen,
  fireEvent,
  cleanup,
  waitFor,
} from "@testing-library/react";
import { App } from "./main";
const session = {
  csrf_token: "csrf",
  user: {
    id: "u",
    tenant_id: "t",
    role: "owner",
    name: "Taylor",
    must_change: false,
  },
};
const schema = {
  company: { name: "Example Company" },
  fields: [{ key: "name", label: "Name", type: "string" }],
  documents: [],
  operations: [{ id: "invite.hr_approver" }],
};
const proposal = {
  type: "action_proposal",
  token: "opaque",
  steps: [{ action: "invite.hr_admin" }],
  dry_run: [{ sample: [] }],
  unchanged: [],
};
const ok = (data) => Promise.resolve({ ok: true, json: async () => data });
function mock() {
  let saved = false;
  const fetch = vi.fn((path, options = {}) => {
    if (path === "/api/uploads") return ok({ id: "doc" });
    if (path === "/api/auth/session") return ok(session);
    if (path === "/api/schema") return ok(schema);
    if (path === "/api/conversation-home")
      return ok({ id: "chat", title: "Onboarding conversation" });
    if (path === "/api/conversations")
      return ok({ conversations: [{ id: "chat", title: "Saved chat" }] });
    if (path === "/api/conversations/chat")
      return ok({
        id: "chat",
        has_more: false,
        messages: [
          {
            id: "answer",
            role: "assistant",
            text: "Hello **Taylor**.",
            data: null,
          },
          ...(saved
            ? [
                {
                  id: "proposal",
                  role: "assistant",
                  text: "Review the invitation.",
                  data: { type: "action_result", status: "completed" },
                },
              ]
            : []),
        ],
      });
    if (path === "/api/conversations/chat/turn")
      return ok({
        id: "chat",
        messages: [
          {
            id: "proposal",
            role: "assistant",
            text: "Review the invitation.",
            data: proposal,
          },
        ],
      });
    if (path === "/api/actions/opaque/confirm") {
      saved = true;
      return ok({ status: "completed" });
    }
    if (path === "/api/auth/logout") return ok({ ok: true });
    throw Error(path);
  });
  vi.stubGlobal("fetch", fetch);
  return fetch;
}
beforeEach(() => {
  vi.stubGlobal("matchMedia", () => ({ matches: true }));
  HTMLElement.prototype.scrollTo = vi.fn();
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});
it("uses the RBAC-vision continuous chat with identity and Sign out in the header", async () => {
  mock();
  render(<App />);
  await screen.findByText("Hello Taylor.");
  expect(screen.getByRole("button", { name: /Onboarding/ })).toBeTruthy();
  expect(
    screen.getByRole("textbox", { name: "Message Onboarding" }),
  ).toBeTruthy();
  expect(document.querySelector(".chat-shell")).toBeTruthy();
  expect(document.querySelector(".account-rail")).toBeNull();
  expect(document.querySelector(".agent-workspace-header")).toBeNull();
  expect(
    document.querySelector(".topbar .header-account").textContent,
  ).toContain("Taylor");
  expect(
    document.querySelector(".topbar .header-account").textContent,
  ).toContain("Sign out");
  expect(document.querySelector(".composer-note")).toBeNull();
  expect(document.querySelector(".composer-region .logout-button")).toBeNull();
  fireEvent.click(
    screen.getByRole("button", { name: "Actions and attachments" }),
  );
  expect(screen.getByRole("button", { name: "Appoint HR admin" })).toBeTruthy();
  expect(screen.getByRole("button", { name: "Invite approver" })).toBeTruthy();
});
it("keeps the original actions menu while sending tasks through the model and confirming through the protected API", async () => {
  const fetch = mock();
  render(<App />);
  await screen.findByText("Hello Taylor.");
  fireEvent.click(
    screen.getByRole("button", { name: "Actions and attachments" }),
  );
  fireEvent.click(screen.getByRole("button", { name: "Appoint HR admin" }));
  await screen.findByText("Review before confirming");
  const turn = fetch.mock.calls.find(([p]) => p.endsWith("/turn"));
  expect(JSON.parse(turn[1].body)).toEqual({
    text: "Appoint HR",
    action: "appoint",
  });
  fireEvent.click(screen.getByRole("button", { name: "Confirm", exact: true }));
  await screen.findByText("Changes saved");
  const call = fetch.mock.calls.find(
    ([p]) => p === "/api/actions/opaque/confirm",
  );
  expect(call[1].headers["X-CSRF-Token"]).toBe("csrf");
  expect(fetch.mock.calls.filter(([p]) => p.endsWith("/turn")).length).toBe(1);
});
it("signs out through the existing authenticated endpoint", async () => {
  const fetch = mock();
  render(<App />);
  await screen.findByText("Hello Taylor.");
  fireEvent.click(screen.getByRole("button", { name: "Sign out" }));
  await screen.findByLabelText("Email address");
  expect(
    fetch.mock.calls.find(([p]) => p === "/api/auth/logout")[1].headers[
      "X-CSRF-Token"
    ],
  ).toBe("csrf");
});
it("selects configured remote Ollama without sending endpoints or secrets from the browser", async () => {
  schema.model_providers = {
    options: [
      { id: "groq", label: "Groq" },
      { id: "ollama", label: "Local Ollama" },
    ],
    default: "groq",
  };
  try {
    const fetch = mock();
    render(<App />);
    await screen.findByText("Hello Taylor.");
    fireEvent.change(screen.getByLabelText("Model provider"), {
      target: { value: "ollama" },
    });
    fireEvent.change(
      screen.getByRole("textbox", { name: "Message Onboarding" }),
      { target: { value: "Who am I?" } },
    );
    fireEvent.click(screen.getByRole("button", { name: "Send message" }));
    await waitFor(() =>
      expect(fetch.mock.calls.some(([p]) => p.endsWith("/turn"))).toBe(true),
    );
    const call = fetch.mock.calls.find(([p]) => p.endsWith("/turn"));
    expect(JSON.parse(call[1].body)).toEqual({
      text: "Who am I?",
      provider: "ollama",
    });
  } finally {
    delete schema.model_providers;
  }
});
it("links to configured Google sign-in", async () => {
  vi.stubGlobal("fetch", (path) =>
    path === "/api/features"
      ? ok({ FEATURE_GOOGLE_LOGIN: true })
      : Promise.resolve({ ok: false, status: 401, json: async () => ({}) }),
  );
  render(<App />);
  expect(
    (await screen.findByText("Continue with Google"))
      .closest("a")
      .getAttribute("href"),
  ).toBe("/api/auth/google/start");
});
it("opens the picker and stages a document in the current chat", async () => {
  const fetch = mock();
  const { container } = render(<App />);
  await screen.findByText("Hello Taylor.");
  const input = container.querySelector("input[type=file]");
  const click = vi.spyOn(input, "click");
  fireEvent.click(screen.getByLabelText("Actions and attachments"));
  fireEvent.click(screen.getByText("Upload document"));
  expect(click).toHaveBeenCalled();
  fireEvent.change(input, {
    target: { files: [new File(["%PDF-"], "test.pdf")] },
  });
  fireEvent.click(screen.getByRole("button", { name: "Upload" }));
  await waitFor(() =>
    expect(fetch).toHaveBeenCalledWith(
      "/api/uploads",
      expect.objectContaining({
        body: JSON.stringify({
          filename: "test.pdf",
          base64: "JVBERi0=",
          thread_id: "chat",
        }),
      }),
    ),
  );
});
it.each(["Enter", "click"])(
  "keeps the next draft focused after %s",
  async (mode) => {
    mock();
    render(<App />);
    await screen.findByText("Hello Taylor.");
    const box = screen.getByLabelText("Message Onboarding");
    box.focus();
    fireEvent.change(box, { target: { value: "Hello" } });
    if (mode === "Enter") fireEvent.keyDown(box, { key: "Enter" });
    else {
      const button = screen.getByLabelText("Send message");
      button.focus();
      fireEvent.click(button);
    }
    expect(box.disabled).toBe(false);
    expect(document.activeElement).toBe(box);
    fireEvent.change(box, { target: { value: "Next draft" } });
    await waitFor(() =>
      expect(screen.getByLabelText("Send message").disabled).toBe(false),
    );
    expect(document.activeElement).toBe(box);
    expect(box.value).toBe("Next draft");
  },
);

it("reopens a closed employee drawer from its saved reply", async () => {
  const fetch = mock();
  const normal = fetch.getMockImplementation();
  fetch.mockImplementation((url, options) => {
    if (url === "/api/sheets/employees")
      return ok({ filename: "Employees", rows: [{ name: "Ada" }] });
    if (url === "/api/conversations/chat")
      return ok({
        id: "chat",
        messages: [
          {
            id: "r",
            role: "assistant",
            text: "Here it is.",
            data: [{ type: "employee_panel" }],
          },
        ],
      });
    return normal(url, options);
  });
  render(<App />);
  const button = await screen.findByRole("button", {
    name: /Open employee table/,
  });
  for (let i = 0; i < 2; i++) {
    fireEvent.click(button);
    await screen.findByText("Ada");
    fireEvent.click(screen.getByLabelText("Close spreadsheet"));
    expect(screen.queryByText("Ada")).toBeNull();
  }
});
