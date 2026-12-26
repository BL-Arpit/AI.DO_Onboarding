// Validate file selection and stage attachments in the active thread.
import { useState } from "react";
import { uploadFile } from "../shared/api";
/** Manage file selection and upload state for the composer. */
export function useAttachment({
  provider,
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
  /** Update the pending attachment from the file picker. */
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
  /** Submit the pending attachment with the selected options. */
  async function upload() {
    if (!file || !thread) return;
    await perform(async () => {
      setPending("Attached " + file.name);
      nearBottom.current = true;
      const current = await uploadFile(api, thread.id, file, kind, provider);
      if (current.sheet) {
        openSheet(current.sheet.id);
        reveal(await api("/api/chat?conversation_id=" + thread.id));
      } else reveal(current);
      setFile(null);
    });
  }
  return { file, setFile, kind, setKind, chooseFile, upload };
}
