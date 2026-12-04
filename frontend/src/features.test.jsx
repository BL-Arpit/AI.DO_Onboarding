// @vitest-environment jsdom
import React from "react";
import { afterEach, beforeEach, describe, it, expect, vi } from "vitest";
import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { Offers, PendingOnboarding, CompanyConfig } from "./FeaturePanels";
const session = {
  csrf_token: "csrf",
  user: { id: "u", role: "employee", name: "Test Candidate", restricted: true },
};
const letter = {
  id: "offer",
  revision: 2,
  letter_version: 1,
  status: "sent",
  delivery: "gmail_accepted",
  reference: "REF1",
  valid_until: "2027-01-01",
  terms: {
    designation: "Engineer",
    department: "Engineering",
    work_location: "Remote",
  },
  files: [{ id: "f", category: "generated_pdf", mime: "application/pdf" }],
};
function mock(routes) {
  global.fetch = vi.fn(async (path, options = {}) => {
    const k = (options.method || "GET") + " " + path;
    const result = routes[k];
    if (result === undefined) throw new Error("Unexpected request " + k);
    return {
      ok: true,
      json: async () =>
        typeof result === "function" ? result(options) : result,
    };
  });
}
afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});
describe("offer workspace", () => {
  it("shows an employee only own signed-upload actions", async () => {
    mock({ "GET /api/offers/mine": [letter] });
    render(<Offers session={session} />);
    await screen.findByText("Offer v1");
    expect(screen.queryByText("Create offer version")).toBeNull();
    expect(screen.queryByText("Verify signed copy & activate")).toBeNull();
    expect(screen.getByText("generated pdf (PDF)").getAttribute("href")).toBe(
      "/api/offers/files/f",
    );
    expect(screen.getByLabelText("Signed offer")).toBeTruthy();
  });
  it("requires confirmation before attaching a signed copy and can cancel", async () => {
    mock({
      "GET /api/offers/mine": [letter],
      "POST /api/offers/offer/signed/preview": {
        confirmation_id: "c",
        operation: "offer.upload",
      },
      "DELETE /api/feature-actions/c": { cancelled: true },
    });
    render(<Offers session={session} />);
    const field = await screen.findByLabelText("Signed offer");
    fireEvent.change(field, {
      target: { files: [new File(["pdf"], "signed.pdf")] },
    });
    await screen.findByText("Review before confirming");
    expect(fetch.mock.calls.some(([p]) => p === "/api/offers/confirm")).toBe(
      false,
    );
    fireEvent.click(screen.getByText("Cancel"));
    await waitFor(() =>
      expect(screen.queryByText("Review before confirming")).toBeNull(),
    );
    expect(
      fetch.mock.calls.some(
        ([p, o]) => p === "/api/feature-actions/c" && o.method === "DELETE",
      ),
    ).toBe(true);
  });
  it("gives staff explicit legal review and human activation actions", async () => {
    mock({
      "GET /api/offers/employees": [
        {
          id: "e",
          name: "Candidate",
          email: "e@example.org",
          employment_status: "inactive",
          version: 1,
        },
      ],
      "GET /api/offers/employee/e": [
        { ...letter, status: "signed_copy_received" },
      ],
      "POST /api/offers/offer/transition/preview": {
        confirmation_id: "c",
        operation: "offer.change",
      },
    });
    render(
      <Offers
        session={{ ...session, user: { ...session.user, role: "hr_admin" } }}
      />,
    );
    await screen.findByText("Candidate · e@example.org");
    fireEvent.change(screen.getByLabelText("Offer employee"), {
      target: { value: "e" },
    });
    fireEvent.click(await screen.findByText("Verify signed copy & activate"));
    await screen.findByText(
      "Verify the signed copy and activate this employee.",
    );
    expect(fetch.mock.calls.some(([p]) => p === "/api/offers/confirm")).toBe(
      false,
    );
  });
  it("does not call conversation routes for restricted employees", async () => {
    mock({
      "GET /api/onboarding/me": {
        version: 1,
        status: "draft",
        documents: [],
        workflow: {
          allowed_government_types: ["PAN_CARD"],
          allowed_bank_types: [],
          missing: ["1 government document"],
        },
      },
    });
    render(
      <PendingOnboarding
        session={session}
        features={{}}
        refresh={vi.fn()}
        logout={vi.fn()}
      />,
    );
    await screen.findByText("1 government document");
    expect(screen.getByText(/Accepted documents:/).textContent).toContain(
      "PAN card",
    );
    expect(
      screen.queryByRole("option", { name: "Cancelled cheque" }),
    ).toBeNull();
    expect(
      fetch.mock.calls.some(([p]) => p.includes("/api/conversations")),
    ).toBe(false);
  });
  it("renders Markdown as plain text and confirms server proposal", async () => {
    mock({
      "GET /api/company-config/versions": [],
      "POST /api/company-config/preview": {
        confirmation_id: "c",
        diff: { field: "<script>alert(1)</script>" },
        company_name: "Example",
        owner_invitation: { email: "o@example.org" },
      },
    });
    render(<CompanyConfig session={session} onApplied={vi.fn()} />);
    fireEvent.change(screen.getByLabelText("Configuration Markdown"), {
      target: { value: "# Company" },
    });
    await waitFor(() =>
      expect(screen.getByText("Review changes").disabled).toBe(false),
    );
    fireEvent.click(screen.getByText("Review changes"));
    await screen.findByText("Review before confirming");
    expect(document.querySelector("script")).toBeNull();
    expect(screen.getByText(/alert\(1\)/)).toBeTruthy();
    expect(
      fetch.mock.calls.some(([p]) => p === "/api/company-config/apply"),
    ).toBe(false);
  });
});
