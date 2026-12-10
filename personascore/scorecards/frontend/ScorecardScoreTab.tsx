/**
 * A scorecard's Score tab: the form that sends a page to be judged with this card, and the card's runs still in
 * progress. A run takes a minute or two, so starting one opens its own page, which shows its progress and then its
 * result.
 *
 * Every score uses a scorecard (user decision, 2026-12-09), so the form has no choice of card: it is the one whose
 * page this is, at its current revision. A historical or archived revision cannot be scored with; the tab says so
 * and links to the current card instead.
 */
import { useAddressSelection } from "@/general/frontend/navigation/addresses";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState, type ReactNode, type SyntheticEvent } from "react";
import { useNavigate, useSearchParams } from "react-router";
import { api, errorMessage, keys } from "@/general/frontend/backend_api/client";
import type { ConfigOut, CardDetail, ScoreRunDetailOut } from "@/general/frontend/backend_api/types";
import { Button } from "@/general/frontend/ui/controls/Button";
import { Link } from "@/general/frontend/ui/controls/Link";
import { isActive } from "@/general/frontend/ui/display/JobProgress";
import { Form, Select, TextField } from "@/general/frontend/ui/forms/fields";
import { Stack } from "@/general/frontend/ui/layout/Layout";
import { Panel } from "@/general/frontend/ui/layout/Panel";
import { Section } from "@/general/frontend/ui/layout/Section";
import { Empty, ErrorState } from "@/general/frontend/ui/layout/States";
import { Heading, Text } from "@/general/frontend/ui/layout/Text";
import { scorecardHref, scorecardTabHref, scoreRunHref } from "./links";
import { Segmented, ToggleButton } from "@/general/frontend/ui/controls/ToggleButton";
import { DocumentPicker } from "./DocumentPicker";
import { RunsTable } from "./RunsTable";
import { useScorecardRuns } from "./useScorecardRuns";

/** The form, or why this revision cannot be scored with, then the card's unfinished runs. */
export function ScorecardScoreTab({ project, card }: { project: string; card: CardDetail }) {
  const [params] = useSearchParams();
  // For the form's starting address; the same query the overview uses, so it is usually cached.
  const info = useQuery({ queryKey: keys.project(project), queryFn: () => api.project(project) });
  const runs = useScorecardRuns(project, card.scorecard_id);
  const active = runs.data?.filter((run) => isActive(run.job.state)) ?? [];
  // Latest revisions are selectable. Earlier ones stay linked from their evidence and history.
  const current = card.current_revision_id === card.scorecard_revision_id;
  return (
    <Stack gap="lg">
      {!current ? (
        <Empty
          title="This is an earlier revision"
          action={
            <Link button="pri" size="sm" href={scorecardHref(project, card.current_revision_id)}>
              Open current scorecard
            </Link>
          }
        >
          Pages are scored with the scorecard as it is now.
        </Empty>
      ) : card.archived ? (
        <Empty title="This scorecard is archived">Restore it on the Criteria tab to score a page with it.</Empty>
      ) : (
        <ScorePageForm
          key={project + params.toString()}
          project={project}
          scorecardIds={[card.scorecard_revision_id]}
          minimum={1}
          returnTo={scorecardTabHref(project, card.scorecard_revision_id, "score", {
            url: params.get("url"),
            improvement: params.get("improvement"),
          })}
          website={info.data?.product.url ?? null}
        />
      )}
      {runs.isError ? (
        <ErrorState title="Scores could not be loaded" error={runs.error} onRetry={() => void runs.refetch()} />
      ) : (
        active.length > 0 && (
          <Section title="In progress">
            <RunsTable projectId={project} runs={active} />
          </Section>
        )
      )}
    </Stack>
  );
}

interface ScorePageFormProps {
  project: string;
  scorecardIds: string[];
  minimum: number;
  returnTo: string;
  website: string | null;
  children?: ReactNode;
}

/** Quote and start one run for the selected cards, with the project's website as the default target. */
export function ScorePageForm({ project, scorecardIds, minimum, returnTo, website, children }: ScorePageFormProps) {
  const [params] = useSearchParams();
  const improvement = useAddressSelection("improvement", params.get("improvement"));
  const [judge, setJudge] = useState(params.get("judge") ?? "standard");
  const library = useQuery({ queryKey: ["project", project, "judges"], queryFn: () => api.projectJudges(project) });
  const selection = { judge_id: judge };
  const available = library.data?.judges.filter((item) => item.credits_per_scorecard !== null) ?? [
    { id: "standard", name: "Standard", credits_per_scorecard: "1" },
  ];
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  // Null until the person edits the field, so a website that loads after the form is drawn still fills it in, and
  // one they have typed over is never replaced.
  const [typed, setTyped] = useState<string | null>(null);
  const url = typed ?? params.get("url") ?? website ?? "";
  // The single-card and panel forms reserve a quote for the same set they submit.
  const documentsAvailable = queryClient.getQueryData<ConfigOut>(keys.config)?.document_scoring !== false;
  const title = minimum === 1 ? "Score a page" : "Run a panel";

  // Quotes bind the page, card and tier. Wait for typing to settle before minting another single-use quote.
  const [documentSelected, setDocumentSelected] = useState(
    Boolean(params.get("document")) || params.get("source") === "document",
  );
  const documentMode = documentsAvailable && documentSelected;
  const [documentId, setDocumentId] = useState<string | null>(null);
  const subject = documentMode ? documentId : url.trim() || null;
  const [settled, setSettled] = useState(subject);
  useEffect(() => {
    const timer = window.setTimeout(() => setSettled(subject), 250);
    return () => window.clearTimeout(timer);
  }, [subject]);
  // Price the typed input that will be sent when the run starts.
  const price = useQuery({
    queryKey: ["score-price", project, scorecardIds, settled, judge],
    queryFn: () =>
      api.quote(project, {
        pricing_target: {
          kind: "score_run",
          scoring_input:
            documentMode && documentId ? { kind: "document", document_id: documentId } : { kind: "web", url: settled },
        },
        ...selection,
        scorecard_revision_ids: scorecardIds,
      }),
    enabled: scorecardIds.length >= minimum && subject === settled && Boolean(settled || (!documentMode && website)),
    retry: false,
    gcTime: 0,
    refetchInterval: 9 * 60_000, // Refresh before the server’s ten-minute expiry.
  });
  const terms =
    scorecardIds.length >= minimum &&
    (!documentMode || documentId !== null) &&
    subject === settled &&
    !price.isFetching &&
    !price.isError
      ? price.data
      : undefined;
  // The panel address can carry an earlier quote's choices. Replace them with the current form values.
  const checkoutReturn = new URL(returnTo, window.location.origin);
  checkoutReturn.searchParams.set("judge", judge);
  // Carry only the active source, using the project-owned document ID when the capture is ready.
  checkoutReturn.searchParams.delete("source");
  checkoutReturn.searchParams.delete("document");
  if (documentMode && documentId) checkoutReturn.searchParams.set("document", documentId);
  if (!documentMode && subject) checkoutReturn.searchParams.set("url", subject);
  else checkoutReturn.searchParams.delete("url");
  const cart = new URLSearchParams({ cart: "credits", return: checkoutReturn.pathname + checkoutReturn.search });

  const start = useMutation({
    // An empty field is sent as null ("the project's own website"), not as an empty string.
    mutationFn: (quote: string) =>
      api.createScoreRun(project, {
        scoring_input:
          documentId && documentMode
            ? { kind: "document", document_id: documentId }
            : { kind: "web", url: url.trim() || null },
        scorecard_revision_ids: scorecardIds,
        ...selection,
        quote_id: quote,
      }),
    onError: () => void price.refetch(),
    onSuccess: (run) => {
      // Seed the run's own page with what is known, so it opens on its progress without a loading state. Nothing
      // has been captured or graded yet: the run was created a moment ago.
      const detail: ScoreRunDetailOut = { ...run, evidence: null, evaluations: [] };
      queryClient.setQueryData(keys.scoreRun(project, run.id), detail);
      // The lists are asked for again; `exact` leaves the run just seeded (a key under the list's) alone.
      void queryClient.invalidateQueries({ queryKey: keys.scoreRuns(project), exact: true });
      for (const { scorecard_id } of run.evaluation_summaries) {
        void queryClient.invalidateQueries({ queryKey: keys.scorecardRuns(project, scorecard_id) });
      }
      // Navigate using the canonical run segment once both lists are invalidated.
      void navigate(
        scoreRunHref(project, run.url_segment ?? run.id) +
          (improvement ? "?improvement=" + encodeURIComponent(improvement) : ""),
      );
    },
  });
  const error = price.error ?? start.error;
  const submit = (event: SyntheticEvent) => {
    event.preventDefault();
    if (terms && terms.shortfall_credits === "0" && !start.isPending) start.mutate(terms.id);
  };

  return (
    <Panel padding="lg">
      <Form onSubmit={submit} aria-labelledby="score-page-title">
        <Heading level={2} id="score-page-title">
          {documentMode && minimum === 1 ? "Score a document" : title}
        </Heading>
        {children}
        {documentsAvailable && (
          <Segmented
            aria-label="Scoring source"
            value={documentMode ? "document" : "web"}
            onChange={(key) => {
              start.reset();
              setDocumentId(null);
              setDocumentSelected(key === "document");
            }}
          >
            <ToggleButton id="web">Web page</ToggleButton>
            <ToggleButton id="document">Document</ToggleButton>
          </Segmented>
        )}
        {documentMode ? (
          <DocumentPicker project={project} initial={params.get("document")} onReady={setDocumentId} />
        ) : (
          <TextField
            label="Page address"
            description="The selected scorecards use the same page capture."
            // type="url": the browser checks the address is a full one (with https://) before the form submits.
            type="url"
            value={url}
            onChange={(value) => {
              start.reset();
              setTyped(value);
            }}
            isDisabled={start.isPending}
            placeholder="https://example.com"
            maxLength={2000}
            autoComplete="off"
          />
        )}
        <div className="form-actions">
          <Select
            label="Judge"
            options={available.map((item) => ({
              id: item.id,
              label:
                terms?.billing_mode === "unmetered"
                  ? item.name
                  : `${item.name} · ${item.credits_per_scorecard} ${item.credits_per_scorecard === "1" ? "credit" : "credits"} per card`,
            }))}
            value={judge}
            isDisabled={start.isPending}
            onChange={(value) => {
              start.reset();
              setJudge(String(value));
            }}
          />
          {terms && (
            <Text>
              {terms.billing_mode === "unmetered"
                ? `Uses your configured provider · ${terms.model} · ${terms.repeats} samples per card`
                : `${terms.maximum_credits} ${terms.maximum_credits === "1" ? "credit" : "credits"} maximum`}
            </Text>
          )}
          {terms && terms.shortfall_credits !== "0" ? (
            <>
              <Text role="status">
                You need {terms.shortfall_credits} more {terms.shortfall_credits === "1" ? "credit" : "credits"} to
                start.
              </Text>
              <Link button="pri" href={`/w/${terms.workspace_id}/billing?${cart}`}>
                Buy credits
              </Link>
            </>
          ) : (
            <Button type="submit" variant="pri" isDisabled={!terms} isPending={start.isPending}>
              Start scoring
            </Button>
          )}
          {price.isError && <Button onPress={() => void price.refetch()}>Retry pricing</Button>}
          {error && <Text role="alert">{errorMessage(error)}</Text>}
        </div>
      </Form>
    </Panel>
  );
}
