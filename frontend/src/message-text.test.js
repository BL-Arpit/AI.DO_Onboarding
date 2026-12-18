// Regression tests for message-text — Normalize assistant text for presentation.
import { expect, it } from "vitest";
import { plainAssistantText } from "./message-text";
it("shows older assistant markdown as normal prose without changing identity facts", () => {
  expect(
    plainAssistantText(
      "You are **Taylor Green**, with the **owner** role at **Example Company**.",
    ),
  ).toBe("You are Taylor Green, with the owner role at Example Company.");
});
it("preserves normal punctuation, email addresses and literal arithmetic", () => {
  expect(plainAssistantText("Contact taylor@example.com. 2 * 3 = 6.")).toBe(
    "Contact taylor@example.com. 2 * 3 = 6.",
  );
});
it("keeps useful links and code text without formatting delimiters", () => {
  expect(
    plainAssistantText(
      "## Details\nUse `invoice_id` from [the portal](https://example.com).",
    ),
  ).toBe("Details\nUse invoice_id from the portal (https://example.com).");
});
it("does not generate HTML from assistant content", () => {
  expect(plainAssistantText("<script>alert(1)</script>")).toBe(
    "<script>alert(1)</script>",
  );
});
it("removes stray SVG output from assistant prose without losing the answer", () => {
  expect(
    plainAssistantText(
      'The list is empty.\nsvg\n```svg\n<svg><path/></svg>\n```\n<svg viewBox="0 0 1 1"><path/></svg>',
    ),
  ).toBe("The list is empty.");
});
