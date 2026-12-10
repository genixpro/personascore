import { api, authHeaders } from "@/general/frontend/backend_api/client";
import type { UploadSession } from "@/general/frontend/backend_api/types";

/** Stream the selected file straight to its reserved object. App credentials are local-transfer only. */
async function transfer(
  project: string,
  file: File,
  session: UploadSession,
  signal: AbortSignal,
  progress: (n: number) => void,
  offset = 0,
) {
  const local = !session.upload_url;
  const url =
    session.upload_url ??
    `/api/projects/${encodeURIComponent(project)}/documents/${encodeURIComponent(session.document_id)}/content`;
  const headers = local ? await authHeaders() : {};
  signal.throwIfAborted();
  return new Promise<void>((resolve, reject) => {
    // XHR reports upload progress even for a direct-to-storage request.
    const xhr = new XMLHttpRequest();
    xhr.open("PUT", url);
    xhr.setRequestHeader("Content-Type", "application/octet-stream");
    if (offset) xhr.setRequestHeader("Content-Range", `bytes ${offset}-${file.size - 1}/${file.size}`);
    for (const [name, value] of Object.entries(headers)) xhr.setRequestHeader(name, value);
    xhr.upload.addEventListener("progress", (event) =>
      progress(Math.round((100 * (offset + event.loaded)) / file.size)),
    );
    // Detach the listener even when the server refuses the transfer.
    const abort = () => xhr.abort();
    signal.addEventListener("abort", abort, { once: true });
    xhr.addEventListener("loadend", () => signal.removeEventListener("abort", abort));
    xhr.addEventListener("abort", () => reject(new Error("Upload cancelled.")));
    xhr.addEventListener("error", () => reject(new Error("Transfer interrupted. Choose the file to retry.")));
    // A completed HTTP transfer can still be rejected by storage.
    xhr.addEventListener("load", () =>
      xhr.status >= 200 && xhr.status < 300
        ? resolve()
        : reject(new Error("Transfer failed. Choose the file to retry.")),
    );
    // The body is streamed by the browser from the selected file.
    xhr.send(offset ? file.slice(offset) : file);
  });
}

export async function uploadDocument(
  project: string,
  file: File,
  signal: AbortSignal,
  progress: (n: number) => void,
  reservation?: string | null,
) {
  if (file.size === 0 || file.size > 20 * 1024 * 1024) throw new Error("Choose a nonempty document of at most 20 MiB.");
  const digest = await crypto.subtle.digest("SHA-256", await file.arrayBuffer());
  const sha256 = Array.from(new Uint8Array(digest), (b) => b.toString(16).padStart(2, "0")).join("");
  signal.throwIfAborted();
  const spec = { filename: file.name, size: file.size, sha256 };
  // A browser handoff must finish the version already reserved by the connected agent.
  const session = reservation
    ? await api.resumeDocument(project, reservation, spec)
    : await api.beginDocument(project, spec);
  try {
    await transfer(project, file, session, signal, progress);
  } catch (error) {
    if (!session.upload_url || signal.aborted) throw error;
    // A lost response can mean either a partial PUT or an already-finalized object.
    const response = await fetch(session.upload_url, {
      method: "PUT",
      headers: { "Content-Range": `bytes */${file.size}` },
      body: new Blob([]),
      credentials: "omit",
      redirect: "error",
      signal,
    });
    // GCS returns the inclusive committed byte range for an incomplete upload.
    if (response.status === 308) {
      const range = response.headers.get("Range");
      const match = range?.match(/^bytes=0-(\d+)$/);
      if (range && !match) throw error;
      const offset = match ? Number(match[1]) + 1 : 0;
      if (offset >= file.size) throw error;
      await transfer(project, file, session, signal, progress, offset);
    } else if (!response.ok) {
      throw error;
    }
  }
  // Completion can queue preparation, so honor cancellation before submitting it.
  signal.throwIfAborted();
  return api.completeDocument(project, session.document_id);
}
