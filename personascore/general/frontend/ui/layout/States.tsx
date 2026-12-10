/**
 * The three placeholder states every screen uses while it has no content to show: loading, error and empty. Using
 * these everywhere keeps the wording and the look of waiting and failure consistent. Each fades in as it appears.
 */
import type { ReactNode } from "react";
import { errorMessage, transientReadFailure } from "@/general/frontend/backend_api/client";
import { Button } from "@/general/frontend/ui/controls/Button";
import { Grid, Stack, type GridProps } from "./Layout";
import { Panel } from "./Panel";
import "./States.css";

/**
 * The wait before a screen or panel has something to show: three ink dots rising in turn beside
 * the label, and on a page, three shimmering lines standing in for the content on its way. It stays invisible for
 * the first moment (`--ps-delay-patience`, in States.css) and then fades in, so an answer that comes quickly never
 * flashes a loading state; the text is in the page from the start, so screen readers hear it at once.
 *
 * `role="status"` makes screen readers announce it without moving focus. The dots and lines are decoration,
 * hidden from them, so only the label is read. `compact` is the one-line version for a wait inside a panel or
 * card, without the lines.
 */
export function Loading({
  label = "Loading",
  compact,
  layout,
  cover,
  min,
}: {
  label?: string;
  compact?: boolean;
  /** With `layout="grid"`: the cell width of the grid it stands in for (Grid's `min`), so the cards do not resize. */
  min?: GridProps["min"];
  /** Reserve the artwork at the top of a media card. Use "square" when it keeps its aspect ratio on phones. */
  cover?: boolean | "square";
  layout?: "list" | "grid" | "detail";
}) {
  if (layout) {
    const skeletons = (layout === "detail" ? ["header", "body"] : ["first", "second", "third"]).map((part) => (
      <Panel key={part} padding={cover && layout === "grid" ? "none" : layout === "list" ? "sm" : "lg"}>
        {cover && layout === "grid" && <div className="state-cover" data-square={cover === "square" || undefined} />}
        <div className="state-skeleton">
          <span className="state-skeleton-line" />
          {layout !== "list" && <span className="state-skeleton-line" />}
        </div>
      </Panel>
    ));
    return (
      <div role="status" className="state-region">
        <span className="state-region-label">{label}…</span>
        {layout === "grid" ? (
          <Grid aria-hidden="true" data-skeleton-layout={layout} min={min}>
            {skeletons}
          </Grid>
        ) : (
          <Stack aria-hidden="true" data-skeleton-layout={layout} gap={layout === "list" ? "xs" : "md"}>
            {skeletons}
          </Stack>
        )}
      </div>
    );
  }
  return (
    <div
      className={compact ? "state state-loading state-compact" : "state state-loading"}
      role="status"
      aria-live="polite"
    >
      <div className="state-loading-head">
        <span className="state-dots" aria-hidden="true">
          <span />
          <span />
          <span />
        </span>
        <span>{label}…</span>
      </div>
      {!compact && (
        <div className="state-skeleton" aria-hidden="true">
          <span className="state-skeleton-line" />
          <span className="state-skeleton-line" />
          <span className="state-skeleton-line" />
        </div>
      )}
    </div>
  );
}

/** Report an unsuccessful background refresh while preserving the mounted view and its focus. */
export function RefreshNotice({
  query,
}: {
  query: { data: unknown; error: unknown; refetch: () => Promise<unknown> };
}) {
  if (query.data === undefined || !transientReadFailure(query.error)) return null;
  return <ErrorState compact title="Could not refresh" error={query.error} onRetry={() => void query.refetch()} />;
}

/** `compact` is the smaller version for errors inside a panel or card rather than in place of a whole page. */
interface ErrorProps {
  /** The failure; its message (the server's `detail` when there is one) is the detail line. */
  error?: unknown;
  title?: string;
  onRetry?: () => void;
  compact?: boolean;
  /** Content of the screen's own in place of the error's message, such as a list of what failed. */
  children?: ReactNode;
  /** A way out that a retry will not give, such as a link back to the list an item was removed from. */
  action?: ReactNode;
  /**
   * `false` for a lasting state shown as part of the page (work that failed earlier), which is not news: it gets
   * `role="status"` instead of `alert`, so a screen reader does not interrupt with it on every visit.
   */
  announce?: boolean;
}

/**
 * Shows the server's `detail` text when there is one. `role="alert"` so assistive technology announces the failure
 * at once; `onRetry` adds a "Try again" button (usually the query's refetch).
 */
export function ErrorState({
  error,
  title = "This could not be loaded",
  onRetry,
  compact,
  children,
  action,
  announce = true,
}: ErrorProps) {
  return (
    <div
      className={compact ? "state state-error state-compact" : "state state-error"}
      role={announce ? "alert" : "status"}
    >
      <div>
        <p className="state-title">{title}</p>
        {/* A div, as in Empty, because the screen's own detail may hold lists and paragraphs. */}
        {children ? (
          <div className="state-detail">{children}</div>
        ) : (
          <p className="state-detail">{errorMessage(error)}</p>
        )}
      </div>
      {/* Retry and the way out sit together at the end, so neither floats alone in the middle of a wide card. */}
      {(onRetry !== undefined || action !== undefined) && (
        <div className="state-actions">
          {onRetry && (
            <Button variant="sec" size="sm" onPress={onRetry}>
              Try again
            </Button>
          )}
          {action}
        </div>
      )}
    </div>
  );
}

/** Nothing to show yet: a title, an optional explanation, and an optional action such as a link or button. */
export function Empty({ title, children, action }: { title: string; children?: ReactNode; action?: ReactNode }) {
  return (
    <div className="state state-empty">
      <div>
        <p className="state-title">{title}</p>
        {children && <div className="state-detail">{children}</div>}
      </div>
      {action}
    </div>
  );
}
