/** What the Judges page and the Judge editor share: the library's query, and a price per card. */
import { queryOptions } from "@tanstack/react-query";
import { api } from "@/general/frontend/backend_api/client";
import type { JudgeView } from "@/general/frontend/backend_api/types";
import "./Judges.css";

/** The workspace's Judges, the models it can choose from, and whether this member can manage them. */
export const judgesQuery = (workspace: string) =>
  queryOptions({ queryKey: ["workspace", workspace, "judges"], queryFn: () => api.judges(workspace) });

/** The Judges every workspace has, which nobody can edit. */
export const isBuiltIn = (item: JudgeView) => item.id === "standard" || item.id === "premium";

/** "credit" or "credits" after an amount the server sent as text. */
export const creditWord = (amount: string) => (amount === "1" ? "credit" : "credits");

/** What one completed card costs, beside a coin. */
export function CardPrice({ credits, large }: { credits: string; large?: boolean }) {
  return (
    <span className="judge-price" data-large={large ? "" : undefined}>
      <svg viewBox="0 0 24 24" aria-hidden="true">
        <circle cx="12" cy="12" r="10" />
        <path d="M12 7v10M9 9.5h4.5M10.5 14.5H15" />
      </svg>
      <span>
        <strong>{credits}</strong> <span className="judge-price-unit">{creditWord(credits)} per card</span>
      </span>
    </span>
  );
}
