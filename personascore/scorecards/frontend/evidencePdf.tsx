/**
 * Opening a capture's PDF (the screenshots a run was graded on) in a new browser tab, at a given page: the hook
 * that does it and the "Open evidence PDF" button that asks for it.
 *
 * The PDF sits behind sign-in, and a plain link cannot carry the Authorization header, so it is downloaded through
 * the API client and handed to the browser as an object URL. Two things follow from that, and the hook hides
 * both: the tab must be opened during the click, before the download, or the browser blocks it as a pop-up; and
 * the object URL holds the file in memory until it is revoked, which happens when the screen is left.
 */
import { useCallback, useEffect, useId, useRef, useState } from "react";
import { api, errorMessage } from "@/general/frontend/backend_api/client";
import { UiGlyph } from "@/general/frontend/ui/display/UiGlyph";
import { Button } from "@/general/frontend/ui/controls/Button";

/** What is said when the browser refuses the new tab. The download is not attempted: there is nowhere to show it. */
export const POPUP_BLOCKED = "Your browser blocked the new tab. Allow pop-ups for this site, then try again.";

/** What a screen needs to offer "Open evidence PDF" buttons; made by `useEvidencePdf`, drawn by `OpenEvidenceButton`. */
export interface EvidencePdf {
  /**
   * Open the PDF in a new tab at this one-based page. Call it from a click, so the browser allows the tab. `from`
   * names the control that asked, and comes back as `from` below.
   */
  open: (page: number, from?: string) => void;
  /** Whether the PDF is being downloaded for a tab that is waiting for it. */
  opening: boolean;
  /** Why the last attempt failed, in words to show; null when it worked or none was made. */
  error: string | null;
  /**
   * The control that asked last. A screen has many "Open evidence PDF" buttons; this is how the one that was pressed
   * shows the wait and any failure beside itself, where the person is looking.
   */
  from: string | null;
}

/**
 * The opener for one capture's PDF. The file is downloaded on the first `open` and reused by later ones, so
 * jumping to several pages costs one download; the copy is released when the screen is left or shows another
 * capture. Pass null for a capture that has no PDF: `open` then does nothing.
 */
export function useEvidencePdf(projectId: string, captureId: string | null): EvidencePdf {
  const [opening, setOpening] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [from, setFrom] = useState<string | null>(null);
  // The download, as the object URL it ends in. A ref, not state: nothing is drawn from it, and every `open` must
  // see the one in flight so that two quick clicks share a download.
  const download = useRef<Promise<string> | null>(null);

  useEffect(
    () => () => {
      // On leaving, or on a change of capture: forget the copy and release it once (or if) its download has ended.
      // A tab that already shows the PDF keeps showing it; only the address stops working.
      const ended = download.current;
      download.current = null;
      ended?.then(
        (url) => URL.revokeObjectURL(url),
        () => {}, // the download failed: there is nothing to release
      );
    },
    [projectId, captureId],
  );

  const open = useCallback(
    (page: number, asker?: string) => {
      if (captureId === null) return; // nothing was captured, so there is nothing to open
      setError(null);
      setFrom(asker ?? null);
      // Opened now, empty, and pointed at the PDF once it has arrived. A tab opened after the awaited download
      // would no longer count as the click's own, and browsers block those as pop-ups.
      const tab = window.open("", "_blank");
      if (!tab) {
        setError(POPUP_BLOCKED);
        return;
      }
      // The new tab needs no way back to this one.
      tab.opener = null;
      setOpening(true);
      download.current ??= api.scoringEvidencePdf(projectId, captureId).then((pdf) => URL.createObjectURL(pdf));
      const current = download.current;
      void current
        .then(
          // `#page=` is the PDF viewers' own way to open at a page (the capture has one screenshot per page).
          (url) => tab.location.replace(`${url}#page=${page}`),
          (failure: unknown) => {
            // Forget the failed download, so the next click tries again instead of failing from memory.
            if (download.current === current) download.current = null;
            tab.close(); // do not leave an empty tab behind
            setError(errorMessage(failure));
          },
        )
        .finally(() => setOpening(false));
    },
    [projectId, captureId],
  );

  return { open, opening, error, from };
}

export interface OpenEvidenceButtonProps {
  /** The screen's opener, from `useEvidencePdf`. */
  pdf: EvidencePdf;
  /** The one-based page to open at. */
  page: number;
  /**
   * `link` for a button inside a line of text, beside the page it opens; it then names its page to screen
   * readers, so a list of these buttons can be told apart. The default is a small framed button for the capture
   * as a whole.
   */
  variant?: "sec" | "link";
  label?: string;
}

/**
 * An "Open evidence PDF" button. It shows the wait while the PDF downloads for it, stands back while it downloads for
 * another button, and reports a failure beside itself, as an alert.
 */
export function OpenEvidenceButton({
  pdf,
  page,
  variant = "sec",
  label = "Open evidence PDF",
}: OpenEvidenceButtonProps) {
  // Tells this button's own attempts from the other buttons' (see `EvidencePdf.from`).
  const id = useId();
  const mine = pdf.from === id;
  return (
    <>
      <Button
        variant={variant}
        size={variant === "sec" ? "sm" : undefined}
        aria-label={variant === "link" ? `${label} at page ${page}` : undefined}
        isPending={mine && pdf.opening}
        isDisabled={!mine && pdf.opening}
        onPress={() => pdf.open(page, id)}
      >
        {label}
        {/* The capture opens in a new tab. A framed button says so by its place; the link look needs the glyph. */}
        {variant === "link" && <UiGlyph name="external" />}
      </Button>
      {mine && pdf.error && (
        <p className="form-error" role="alert">
          {pdf.error}
        </p>
      )}
    </>
  );
}
