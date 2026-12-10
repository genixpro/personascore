/**
 * Quote-first paid work: every action that spends a workspace's scores (research, scoring) first asks the server
 * for a quote, shows its price, and starts only when that exact quote is confirmed. A changed target starts a new
 * confirmation.
 */
import { useMutation } from "@tanstack/react-query";
import type { ReactNode } from "react";
import { api, errorMessage } from "@/general/frontend/backend_api/client";
import type { QuoteRequest } from "@/general/frontend/backend_api/types";
import { Button } from "@/general/frontend/ui/controls/Button";
import { Link } from "@/general/frontend/ui/controls/Link";
import { Text } from "@/general/frontend/ui/layout/Text";

interface Props {
  project: string;
  request: QuoteRequest;
  label: string;
  /** Use the secondary treatment when the surrounding screen already has its own primary action. */
  variant?: "pri" | "sec";
  /** The action the user confirms, when the default confirmation wording is too general. */
  confirmLabel?: string;
  onConfirm: (quote: string) => Promise<void>;
  /** Words or a link to add after a refusal's sentence, such as the way to fix it; nothing by default. */
  errorNote?: (error: Error) => ReactNode;
}

/**
 * The button that asks for a quote, then the price and the button that confirms it, or the shortfall with a link
 * to the workspace's balance. A failed or consumed quote can always be requested again, and a refused confirmation
 * is reported here, so the screen using it need not report it too.
 */
export function QuotedAction({ project, request, label, variant = "pri", confirmLabel, onConfirm, errorNote }: Props) {
  const quote = useMutation({ mutationFn: () => api.quote(project, request) });
  const start = useMutation({ mutationFn: onConfirm, onError: () => quote.reset() });
  const terms = quote.data;
  const error = quote.error ?? start.error;
  if (!terms)
    return (
      <>
        {/* Asking for the price starts the screen's main task, so it is the primary action; the confirmation replaces
            it, so there is only ever one. */}
        <Button type="button" variant={variant} onPress={() => quote.mutate()} isPending={quote.isPending}>
          {label}
        </Button>
        {error && (
          <Text role="alert">
            {errorMessage(error)}
            {errorNote?.(error)}
          </Text>
        )}
      </>
    );
  return (
    <>
      {terms.billing_mode === "unmetered" && <Text>This action uses your configured provider.</Text>}
      {terms.billing_mode !== "unmetered" && typeof terms.standard_credits === "string" && (
        <Text>
          Standard · {terms.standard_credits} credits. Premium · {terms.premium_credits} credits.
        </Text>
      )}
      {terms.shortfall_credits !== "0" ? (
        <>
          <Text>
            {terms.maximum_credits} credits required · {terms.shortfall_credits} more needed.
          </Text>
          <Link href={`/w/${terms.workspace_id}/billing`} iconEnd="forward" aria-label="View workspace balance">
            Workspace balance
          </Link>
          <Button onPress={() => quote.mutate()}>Refresh quote</Button>
        </>
      ) : (
        <Button type="button" variant={variant} isPending={start.isPending} onPress={() => start.mutate(terms.id)}>
          {terms.billing_mode === "unmetered"
            ? (confirmLabel ?? "Confirm")
            : terms.maximum_credits === "0"
              ? confirmLabel
                ? `${confirmLabel} · Free`
                : "Start free persona research"
              : `${confirmLabel ?? "Confirm"} · ${terms.maximum_credits} credits`}
        </Button>
      )}
    </>
  );
}
