// Rehydrate actor-scoped approval checkpoints for chat and model context.
// Rehydrate review checkpoints from durable actor-scoped proposals for both chat and model context.
export async function restoreReviews(store, actor, messages) {
  const ids = [
    ...new Set(
      messages.flatMap((m) =>
        (m.cards || []).filter((c) => c.kind === "proposal").map((c) => c.id),
      ),
    ),
  ];
  if (!ids.length) return messages;
  const rows = await store.all(
    "SELECT id,used,result,expires FROM proposals WHERE tenant=? AND actor=? AND id IN (" +
      ids.map(() => "?").join(",") +
      ")",
    actor.tenant,
    actor.id,
    ...ids,
  );
  const byId = new Map(rows.map((row) => [row.id, row]));
  return messages.map((m) => ({
    ...m,
    cards: (m.cards || []).map((card) => {
      if (card.kind !== "proposal") return card;
      const saved = byId.get(card.id);
      if (saved?.used)
        return saved.result
          ? {
              ...card,
              result: "confirm",
              changes: JSON.parse(saved.result).changes,
            }
          : { ...card, result: "cancel" };
      if (!saved || Number(saved.expires) < Date.now())
        return { ...card, result: "expired" };
      return card;
    }),
  }));
}
export async function workflowHistory(store, actor, messages) {
  const recent = await restoreReviews(store, actor, messages.slice(-12));
  return recent.map((m) => {
    const reviews = (m.cards || [])
      .filter((c) => c.kind === "proposal")
      .map((c) => ({
        operation: c.title,
        status:
          { confirm: "completed", cancel: "cancelled", expired: "expired" }[
            c.result
          ] || "awaiting_review",
      }));
    return {
      role: m.role,
      content: reviews.length ? JSON.stringify({ reviews }) : m.content,
    };
  });
}
