// @vitest-environment jsdom
// @module-tag unit
// @module-tag dom
import { afterEach, expect, it, vi } from "vitest";
import { api, configureAuth } from "@/general/frontend/backend_api/client";
import { uploadDocument } from "./documentTransfer";

afterEach(() => {
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
  configureAuth(() => Promise.resolve(null));
});

it.each([true, false])(
  "transfers the reserved file with credentials only for a local reservation (%s)",
  async (local) => {
    const file = new File(["draft"], "draft.md");
    Object.defineProperty(file, "arrayBuffer", {
      value: () => Promise.resolve(new TextEncoder().encode("draft").buffer),
    });
    configureAuth(() => Promise.resolve("private"));
    const session = { document_id: "doc_123", upload_url: local ? null : "https://storage.example/reservation" };
    const begin = vi.spyOn(api, "beginDocument").mockResolvedValue(session);
    const resume = vi.spyOn(api, "resumeDocument").mockResolvedValue(session);
    vi.spyOn(api, "completeDocument").mockResolvedValue({
      document_id: session.document_id,
      evidence_id: null,
      filename: file.name,
      state: "preparing",
      page_count: 0,
      detail: null,
    });
    const headers = new Map<string, string>();
    const progress = vi.fn<(percent: number) => void>();
    class Transfer extends EventTarget {
      upload = new EventTarget();
      status = 200;
      open(method: string, url: string) {
        expect(method).toBe("PUT");
        expect(url).toBe(local ? "/api/projects/p/documents/doc_123/content" : session.upload_url);
      }
      setRequestHeader(name: string, value: string) {
        headers.set(name, value);
      }
      send(body: File) {
        expect(body).toBe(file);
        this.upload.dispatchEvent(new ProgressEvent("progress", { loaded: 5 }));
        this.dispatchEvent(new Event("load"));
        this.dispatchEvent(new Event("loadend"));
      }
    }
    vi.stubGlobal("XMLHttpRequest", Transfer);
    await uploadDocument("p", file, new AbortController().signal, progress, local ? session.document_id : null);
    expect(progress).toHaveBeenCalledWith(100);
    expect(headers.get("Authorization")).toBe(local ? "Bearer private" : undefined);
    expect(local ? resume : begin).toHaveBeenCalled();
  },
);

it("resumes an interrupted storage PUT from the committed offset", async () => {
  const file = new File(["draft"], "draft.md");
  Object.defineProperty(file, "arrayBuffer", {
    value: () => Promise.resolve(new TextEncoder().encode("draft").buffer),
  });
  const url = "https://storage.example/session";
  vi.spyOn(api, "beginDocument").mockResolvedValue({ document_id: "doc_draft", upload_url: url });
  const done = vi.spyOn(api, "completeDocument").mockResolvedValue({
    document_id: "doc_draft",
    evidence_id: null,
    filename: file.name,
    state: "preparing",
    page_count: 0,
    detail: null,
  });
  const probe = vi
    .fn<typeof fetch>()
    .mockResolvedValue(new Response(null, { status: 308, headers: { Range: "bytes=0-1" } }));
  vi.stubGlobal("fetch", probe);
  const sent: number[] = [];
  const headers = new Map<string, string>();
  class Transfer extends EventTarget {
    upload = new EventTarget();
    status = 200;
    open() {
      /* No real connection in this test. */
    }
    setRequestHeader(name: string, value: string) {
      headers.set(name, value);
    }
    send(body: Blob) {
      sent.push(body.size);
      this.dispatchEvent(new Event(sent.length === 1 ? "error" : "load"));
      this.dispatchEvent(new Event("loadend"));
    }
  }
  vi.stubGlobal("XMLHttpRequest", Transfer);
  await uploadDocument("project", file, new AbortController().signal, vi.fn<(percent: number) => void>());
  expect(sent).toEqual([5, 3]);
  expect(headers.get("Content-Range")).toBe("bytes 2-4/5");
  expect(probe.mock.calls[0]?.[0]).toBe(url);
  expect(done).toHaveBeenCalledOnce();
});

it("refuses empty files before reserving storage", async () => {
  const begin = vi.spyOn(api, "beginDocument");
  await expect(
    uploadDocument("p", new File([], "draft.txt"), new AbortController().signal, vi.fn<(percent: number) => void>()),
  ).rejects.toThrow("nonempty document");
  expect(begin).not.toHaveBeenCalled();
});

it("honors cancellation during hashing before it sends metadata", async () => {
  const controller = new AbortController();
  const file = new File(["x"], "draft.txt");
  Object.defineProperty(file, "arrayBuffer", {
    value: () => {
      controller.abort();
      return Promise.resolve(new TextEncoder().encode("x").buffer);
    },
  });
  const begin = vi.spyOn(api, "beginDocument");
  await expect(uploadDocument("p", file, controller.signal, vi.fn<(percent: number) => void>())).rejects.toMatchObject({
    name: "AbortError",
  });
  expect(begin).not.toHaveBeenCalled();
});
