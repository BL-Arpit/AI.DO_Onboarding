// Translate client requests into platform APIs and normalize responses.
/** Send a backend request and handle the response for the caller. */
export async function runtimeRequest(
  path,
  { method = "GET", body, csrf, signal } = {},
) {
  const headers = { Accept: "application/json" };
  if (csrf && method !== "GET") headers["X-CSRF-Token"] = csrf;
  if (body !== undefined) {
    headers["Content-Type"] = "application/json";
    body = JSON.stringify(body);
  }
  const response = await fetch(path, {
    method,
    headers,
    body,
    signal,
    credentials: "same-origin",
  });
  const data = await response.json().catch(() => ({}));
  if (!response.ok)
    throw Object.assign(
      new Error(
        data.detail || data.error || "Could not complete this request.",
      ),
      { status: response.status },
    );
  return data;
}

/** Load the workspace and group document types for the interface. */
export async function workspace(options) {
  const c = await runtimeRequest("/api/schema", options);
  /** Look up the available types for a document group. */
  const types = (id) => c.documents.find((g) => g.id === id)?.types || [];
  return {
    ...c.company,
    owner_hr: c.access?.owner_hr === true,
    model_providers: c.model_providers,
    government_types: types("government"),
    bank_types: types("bank"),
    capabilities: c.operations.map((o) => o.id),
  };
}

/** Send a selected file and its classification to the upload endpoint. */
export async function uploadFile(api, id, file, kind, provider) {
  const base64 = await new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result).split(",")[1]);
    reader.onerror = () => reject(Error("The file could not be read."));
    reader.readAsDataURL(file);
  });

  const staged = await api("/api/uploads", {
    method: "POST",
    body: { filename: file.name, base64, thread_id: id },
  });
  if (staged.mime === "application/vnd.ms-excel") return { sheet: staged };
  return api("/api/conversations/" + encodeURIComponent(id) + "/turn", {
    method: "POST",
    body: {
      ...(provider ? { provider } : {}),
      text:
        "Please review the file I uploaded: " +
        JSON.stringify({
          id: staged.id,
          filename: file.name,
          ...(kind ? { document_type: kind } : {}),
        }),
    },
  });
}
