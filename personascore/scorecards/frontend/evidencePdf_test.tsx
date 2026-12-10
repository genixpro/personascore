// @vitest-environment jsdom
// @module-tag component
// @module-tag dom
/**
 * Opening a capture's PDF: the tab is opened during the click and pointed at the downloaded file at the page asked
 * for, one download serves several pages, the copy is released on leaving, and a blocked tab or a failed download
 * is reported in words, beside the button that was pressed. The API is a fake (api_testing.ts); the browser's tab
 * and object URLs are stand-ins, as jsdom has neither.
 */
import { act, renderHook, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it } from "vitest";
import { failure, fakeApi } from "@/general/frontend/backend_api/api_testing";
import { renderWithProviders } from "@/general/frontend/ui/testing";
import { OpenEvidenceButton, POPUP_BLOCKED, useEvidencePdf } from "./evidencePdf";
import { stubCaptureTab } from "./scorecards_testing";

const PDF = "GET /api/projects/proj_1/scoring-evidence/evd_1/pdf";
const PDF_PATH = "/api/projects/proj_1/scoring-evidence/evd_1/pdf";
const pdfAnswer = () => new Response(new Blob(["%PDF-1.7"]), { headers: { "Content-Type": "application/pdf" } });

let browser: ReturnType<typeof stubCaptureTab>;
beforeEach(() => {
  browser = stubCaptureTab();
});

describe("useEvidencePdf", () => {
  it("opens a tab during the click, then points it at the downloaded PDF at the page asked for", async () => {
    const api = fakeApi({ [PDF]: pdfAnswer });
    const { result } = renderHook(() => useEvidencePdf("proj_1", "evd_1"));
    act(() => result.current.open(3));
    expect(
      browser.open,
      "the tab is opened at once, before the download, so it is not a blocked pop-up",
    ).toHaveBeenCalledWith("", "_blank");
    expect(result.current.opening, "the wait is reported while the PDF downloads").toBe(true);

    await waitFor(() => expect(browser.tab.location.replace, "the tab was sent to the PDF").toHaveBeenCalledOnce());
    expect(browser.tab.location.replace, "at the page asked for").toHaveBeenCalledWith("blob:capture-1#page=3");
    expect(browser.tab.opener, "the new tab is given no way back to the app").toBeNull();
    expect(api.sent("GET", PDF_PATH), "the PDF was asked for once").toHaveLength(1);
    await waitFor(() => expect(result.current.opening, "nothing is under way afterwards").toBe(false));
    expect(result.current.error, "and nothing went wrong").toBeNull();
  });

  it("downloads the PDF once however many pages are opened", async () => {
    const api = fakeApi({ [PDF]: pdfAnswer });
    const { result } = renderHook(() => useEvidencePdf("proj_1", "evd_1"));
    act(() => result.current.open(1));
    await waitFor(() => expect(browser.tab.location.replace, "the first page opened").toHaveBeenCalledTimes(1));
    act(() => result.current.open(2));
    await waitFor(() => expect(browser.tab.location.replace, "the second page opened").toHaveBeenCalledTimes(2));
    expect(browser.tab.location.replace, "from the same copy of the file").toHaveBeenLastCalledWith(
      "blob:capture-1#page=2",
    );
    expect(api.sent("GET", PDF_PATH), "one download served both").toHaveLength(1);
  });

  it("releases its copy of the PDF when the screen is left", async () => {
    fakeApi({ [PDF]: pdfAnswer });
    const { result, unmount } = renderHook(() => useEvidencePdf("proj_1", "evd_1"));
    act(() => result.current.open(1));
    await waitFor(() => expect(browser.tab.location.replace, "the PDF opened").toHaveBeenCalledOnce());
    expect(browser.revoke, "the copy is kept while the screen is open").not.toHaveBeenCalled();
    unmount();
    await waitFor(() => expect(browser.revoke, "and released on leaving").toHaveBeenCalledWith("blob:capture-1"));
  });

  it("says why the PDF could not be fetched, closes the empty tab, and tries again on the next click", async () => {
    let attempts = 0;
    const api = fakeApi({
      [PDF]: () => (++attempts === 1 ? failure(404, "That capture was not found.") : pdfAnswer()),
    });
    const { result } = renderHook(() => useEvidencePdf("proj_1", "evd_1"));
    act(() => result.current.open(2));
    await waitFor(() =>
      expect(result.current.error, "the server's reason is reported").toBe("That capture was not found."),
    );
    expect(browser.tab.close, "the tab opened for it is not left empty").toHaveBeenCalledOnce();
    expect(browser.tab.location.replace, "and was never sent anywhere").not.toHaveBeenCalled();

    act(() => result.current.open(2));
    expect(result.current.error, "a new attempt clears the old reason").toBeNull();
    await waitFor(() =>
      expect(browser.tab.location.replace, "the second attempt opened the PDF").toHaveBeenCalledOnce(),
    );
    expect(api.sent("GET", PDF_PATH), "it asked the server again").toHaveLength(2);
  });

  it("says the browser blocked the tab, without downloading a file it could not show", () => {
    const api = fakeApi({ [PDF]: pdfAnswer });
    browser.open.mockReturnValue(null);
    const { result } = renderHook(() => useEvidencePdf("proj_1", "evd_1"));
    act(() => result.current.open(1));
    expect(result.current.error, "the person is told what to allow").toBe(POPUP_BLOCKED);
    expect(api.calls, "nothing was downloaded").toHaveLength(0);
  });

  it("does nothing when there is no capture to open", () => {
    fakeApi({});
    const { result } = renderHook(() => useEvidencePdf("proj_1", null));
    act(() => result.current.open(1));
    expect(browser.open, "no tab is opened for a capture that does not exist").not.toHaveBeenCalled();
  });
});

/** Two buttons sharing one opener, as a run's screen has: one for the whole capture, one for page 3. */
function TwoButtons() {
  const pdf = useEvidencePdf("proj_1", "evd_1");
  return (
    <>
      <div data-testid="whole">
        <OpenEvidenceButton pdf={pdf} page={1} />
      </div>
      <div data-testid="page-3">
        <OpenEvidenceButton pdf={pdf} page={3} variant="link" />
      </div>
    </>
  );
}

describe("OpenEvidenceButton", () => {
  it("opens the capture at its own page, and names that page when it sits beside a judgment", async () => {
    fakeApi({ [PDF]: pdfAnswer });
    const { user } = renderWithProviders(<TwoButtons />);
    expect(
      screen.getByRole("button", { name: "Open evidence PDF" }),
      "the capture's own button is plainly named",
    ).toBeTruthy();
    await user.click(screen.getByRole("button", { name: "Open evidence PDF at page 3" }));
    await waitFor(() =>
      expect(browser.tab.location.replace, "the button's page is the one opened").toHaveBeenCalledExactlyOnceWith(
        "blob:capture-1#page=3",
      ),
    );
  });

  it("reports a failure beside the button that was pressed, and not beside the others", async () => {
    fakeApi({ [PDF]: () => failure(404, "That capture was not found.") });
    const { user } = renderWithProviders(<TwoButtons />);
    await user.click(screen.getByRole("button", { name: "Open evidence PDF at page 3" }));
    const alert = await screen.findByRole("alert");
    expect(alert.textContent, "the server's reason is shown").toBe("That capture was not found.");
    expect(screen.getByTestId("page-3").contains(alert), "where the person pressed").toBe(true);
    expect(screen.getAllByRole("alert"), "and only there").toHaveLength(1);
  });
});
