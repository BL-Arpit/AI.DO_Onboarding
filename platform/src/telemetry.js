// Record request outcomes and latency without request bodies.
// Record allowlisted request categories and response latency without identifiers or payloads.
export function observeRequest(path, res) {
  if (["false", "0"].includes(process.env.TELEMETRY_ENABLED?.toLowerCase()))
    return;
  const action = path.endsWith("/turn")
    ? "turn"
    : path === "/api/uploads"
      ? "upload"
      : /^\/api\/(actions|proposals)\/[^/]+\/(confirm|cancel)$/.test(path)
        ? path.split("/").at(-1)
        : null;
  if (!action) return;
  const start = performance.now();
  res.once("finish", () =>
    console.log(
      JSON.stringify({
        event: "request",
        action,
        http_status: res.statusCode,
        duration_ms: Math.round(performance.now() - start),
      }),
    ),
  );
}
