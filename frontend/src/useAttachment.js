// Validate file selection and stage attachments in the active thread.
import { useState } from "react";
export function useAttachment({
  thread,
  perform,
  nearBottom,
  setPending,
  api,
  reveal,
  openSheet,
  setMenu,
  setError,
}) {
  const [file, setFile] = useState(null),
    [kind, setKind] = useState("");
  function chooseFile(selected) {
    if (!selected) return;
    if (!/\.(pdf|png|jpe?g|docx|xlsx?)$/i.test(selected.name)) {
      setError("Choose a PDF, PNG, JPEG, DOCX, XLS or XLSX file.");
      return;
    }
    if (!selected.size || selected.size > 10 * 1024 * 1024) {
      setError("Choose a non-empty file up to 10 MB.");
      return;
    }
    setError("");
    setFile(selected);
    setKind("");
    setMenu(false);
  }
  async function upload() {
    if (!file || !thread) return;
    const body = new FormData();
    body.set("file", file);
    if (kind) body.set("document_type", kind);
    await perform(async () => {
      setPending("Attached " + file.name);
      nearBottom.current = true;
      const current = await api(
        "/api/conversations/" + thread.id + "/attachment",
        { method: "POST", body },
      );
      if (current.sheet) {
        openSheet(current.sheet.id);
        reveal(await api("/api/conversations/" + thread.id));
      } else reveal(current);
      setFile(null);
    });
  }
  return { file, setFile, kind, setKind, chooseFile, upload };
}
