// @vitest-environment jsdom
// @module-tag component
// @module-tag dom
import { screen, waitFor } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { api } from "@/general/frontend/backend_api/client";
import { renderWithProviders } from "@/general/frontend/ui/testing";
import { DocumentPicker } from "./DocumentPicker";
import * as transfers from "./documentTransfer";
import { RunCover } from "./RunCover";

afterEach(() => {
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

it("binds a selected draft to the reserved version and releases the preview on removal", async () => {
  const state = {
    document_id: "doc_draft",
    evidence_id: "evd_draft",
    filename: "Draft.txt",
    state: "ready",
    page_count: 1,
    detail: null,
  };
  const upload = vi.spyOn(transfers, "uploadDocument").mockResolvedValue(state);
  vi.spyOn(api, "documentStatus").mockResolvedValue(state);
  vi.spyOn(api, "documentCover").mockResolvedValue(new Blob(["cover"]));
  const revoke = vi.fn<(url: string) => void>();
  class BlobUrls extends URL {
    static override createObjectURL = () => "blob:cover";
    static override revokeObjectURL = revoke;
  }
  vi.stubGlobal("URL", BlobUrls);
  const ready = vi.fn<(id: string | null) => void>();
  const view = renderWithProviders(
    <DocumentPicker project="project" reservation="doc_draft" initial={null} onReady={ready} />,
  );
  const file = new File(["contents"], state.filename, { type: "text/plain" });
  await view.user.upload(view.container.querySelector<HTMLInputElement>("input[type=file]")!, file);
  expect(await screen.findByText("1 page ready")).toBeTruthy();
  await waitFor(() => expect(view.container.querySelector("img")?.src).toBe("blob:cover"));
  expect(upload.mock.calls[0]?.[4]).toBe(state.document_id);
  expect(ready).toHaveBeenCalledWith(state.document_id);
  await view.user.click(screen.getByRole("button", { name: "Remove" }));
  expect(revoke).toHaveBeenCalledWith("blob:cover");
  expect(ready).toHaveBeenLastCalledWith(null);
});

it("reports a refused upload and allows a new choice", async () => {
  vi.spyOn(transfers, "uploadDocument").mockRejectedValue(new Error("Transfer refused."));
  const view = renderWithProviders(
    <DocumentPicker project="p" initial={null} onReady={vi.fn<(id: string | null) => void>()} />,
  );
  await view.user.upload(
    view.container.querySelector<HTMLInputElement>("input[type=file]")!,
    new File(["x"], "x.txt", { type: "text/plain" }),
  );
  expect((await screen.findByRole("alert")).textContent).toBe("Transfer refused.");
  await view.user.click(screen.getByRole("button", { name: "Remove" }));
  expect(screen.queryByRole("alert")).toBeNull();
});

it("loads and releases the authenticated history cover", async () => {
  const fetch = vi.spyOn(api, "runCover").mockResolvedValue(new Blob(["thumb"]));
  const revoke = vi.fn<(url: string) => void>();
  class BlobUrls extends URL {
    static override createObjectURL = () => "blob:history";
    static override revokeObjectURL = revoke;
  }
  vi.stubGlobal("URL", BlobUrls);

  const view = renderWithProviders(<RunCover project="project" run="run" />);
  await waitFor(() => expect(view.container.querySelector("img")?.src).toBe("blob:history"));
  expect(fetch).toHaveBeenCalledWith("project", "run");
  view.unmount();
  expect(revoke).toHaveBeenCalledWith("blob:history");
});

it("defers history preview reads until a row approaches the viewport", async () => {
  const fetch = vi.spyOn(api, "runCover").mockRejectedValue(new Error("Legacy preview unavailable"));
  let notify: (entries: { isIntersecting: boolean }[]) => void = () => {};
  const disconnect = vi.fn<() => void>();
  const observe = vi.fn<(row: Element) => void>();
  class Observer {
    constructor(callback: typeof notify) {
      notify = callback;
    }
    observe = observe;
    disconnect = disconnect;
  }
  vi.stubGlobal("IntersectionObserver", Observer);
  const view = renderWithProviders(<RunCover project="p" run="r" />);
  expect(observe).toHaveBeenCalledOnce();
  notify([{ isIntersecting: false }]);
  expect(fetch).not.toHaveBeenCalled();
  notify([{ isIntersecting: true }]);
  await waitFor(() => expect(fetch).toHaveBeenCalledWith("p", "r"));
  expect(disconnect).toHaveBeenCalled();
  expect(view.container.querySelector("img")).toBeNull();
});
