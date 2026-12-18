// Regression tests for workflow — Verify persisted approval states and actor isolation.
// Verify that durable reviews survive reloads and actor scope is preserved.
import test from "node:test";
import assert from "node:assert/strict";
import { workflowHistory, restoreReviews } from "../src/workflow-history.js";
test("review checkpoints distinguish pending, expired, cancelled and completed", async () => {
  const actor = { tenant: "t", id: "a" };
  const rows = [
    { id: "1", expires: Date.now() + 50000 },
    { id: "2", expires: 0 },
    { id: "3", used: 1 },
    { id: "4", used: 1, result: '{"changes":[]}' },
  ];
  const db = {
    async all(sql, ...args) {
      assert.deepEqual(args, ["t", "a", "1", "2", "3", "4"]);
      return rows;
    },
  };
  const messages = [
    {
      role: "assistant",
      cards: rows.map((row) => ({ kind: "proposal", id: row.id })),
    },
  ];
  assert.deepEqual(
    (await restoreReviews(db, actor, messages))[0].cards.map((c) => c.result),
    [undefined, "expired", "cancel", "confirm"],
  );
  assert.deepEqual(
    JSON.parse(
      (await workflowHistory(db, actor, messages))[0].content,
    ).reviews.map((c) => c.status),
    ["awaiting_review", "expired", "cancelled", "completed"],
  );
});
