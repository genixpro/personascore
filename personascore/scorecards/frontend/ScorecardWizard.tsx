/**
 * The scorecard creation wizard (`/p/:project/scorecards/new/:step`, docs/design/v1.md "Scorecard wizard"): five
 * steps that take a founder from "what should this judge?" to a scorecard of their own.
 *
 * 1. How to start: describe the intended rubric or start from a reviewed template.
 * 2. Based on: one persona or saved committee, found in the persona finder, or no source. Research informs the
 *    questions during authoring.
 *
 * 3. Describe it: the name, and what it should judge (required when the model is to propose the questions).
 * 4. Questions: a read-only preview of the calibrated draft or reviewed template.
 * 5. Review: everything chosen, with Edit links, and one button that creates the card and opens it.
 *
 * The draft lives in session storage under the project, with the request id the server uses to make one card from
 * a repeated submission. A reload keeps what was typed. A proposal is a job (scorecards/backend/drafts.py); its id
 * is kept in the draft, so a reload while it works picks it up again, and its questions fill the step once.
 */
import { useAddressParams, useAddressSelection } from "@/general/frontend/navigation/addresses";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { Navigate, useNavigate, useSearchParams } from "react-router";
import { api, errorMessage, keys, transientReadFailure } from "@/general/frontend/backend_api/client";
import type {
  ScorecardAuthoringSource,
  ScorecardSourceKind,
  CardDetail,
  CardTemplate,
  Criterion,
} from "@/general/frontend/backend_api/types";
import { IconLink } from "@/general/frontend/ui/controls/IconButton";
import { Button } from "@/general/frontend/ui/controls/Button";
import { Link } from "@/general/frontend/ui/controls/Link";
import { isActive, JobProgress } from "@/general/frontend/ui/display/JobProgress";
import { RadioCards } from "@/general/frontend/ui/forms/RadioCards";
import { TextArea, TextField } from "@/general/frontend/ui/forms/fields";
import { Inline, Stack } from "@/general/frontend/ui/layout/Layout";
import { Page } from "@/general/frontend/ui/layout/Page";
import { Panel } from "@/general/frontend/ui/layout/Panel";
import { Empty, ErrorState, Loading, RefreshNotice } from "@/general/frontend/ui/layout/States";
import { newCommitteeHref, newPersonaHref } from "@/personas/frontend/links";
import { PersonaFinder } from "@/personas/frontend/PersonaFinder";
import { Facts, Fact, Heading, Text } from "@/general/frontend/ui/layout/Text";
import { ScreenHeader } from "@/general/frontend/ui/screen/ScreenHeader";
import { StepStrip } from "@/general/frontend/ui/screen/StepStrip";
import { useStepFocus } from "@/general/frontend/ui/screen/useStepFocus";
import { personaSource, sourceIds, usePersonaOptions } from "@/personas/frontend/PersonaOptions";
import { ScorecardQuestions } from "./ScorecardQuestions";
import { SOURCE_LABELS } from "./ScorecardSources";
import { scorecardHref, scorecardRegenerateHref, scorecardsHref, scorecardWizardHref, scoringHref } from "./links";

// The create limits the API enforces (CardCreate, DraftRequest), repeated so a field stops at them as it is typed.
const NAME_MAX = 120;
const DESCRIPTION_MAX = 2000;

export const STEPS = [
  { id: "start", label: "How to start" },
  { id: "authoring-source", label: "Based on" },
  { id: "describe", label: "Describe it" },
  { id: "criteria", label: "Criteria" },
  { id: "review", label: "Review" },
] as const;
type StepId = (typeof STEPS)[number]["id"];

type Origin = "described" | "template";

/** Everything the wizard has collected so far, as kept in session storage. */
export interface Draft {
  // Fixes the new card on the server, so a repeated submission finds the card it already made.
  request_id: string;
  origin: Origin | null;
  kind: ScorecardSourceKind | null;
  persona_ids: string[];
  // The saved committee chosen, when the kind is "committee".
  committee_id: string | null;
  name: string;
  description: string;
  template: CardTemplate | null;
  // The questions, once the Questions step has filled them; null until then, and again when the start changes.
  criteria: Criterion[] | null;
  baseId: string | null;
  scorecardId?: string;
  draftId?: string | null;
  // The proposal job under way or last run, for a described card.
  job: string | null;
}

/** A fresh draft; with `persona`, that persona starts out selected as its source. */
export function freshDraft(persona?: string | null): Draft {
  return {
    request_id: crypto.randomUUID(),
    origin: null,
    kind: persona ? "personas" : null,
    persona_ids: persona ? [persona] : [],
    committee_id: null,
    name: "",
    description: "",
    template: null,
    criteria: null,
    baseId: null,
    job: null,
  };
}

/** Where a project's draft is kept. It holds only what the user typed, a random id and a job id. */
export function draftKey(projectId: string, base?: string | null): string {
  return `scorecard-wizard-v2/${projectId}${base ? `/${base}` : ""}`;
}

/**
 * The saved draft, or a fresh one. A `persona` from the address starts a fresh draft for that persona; a `committee`
 * (back from making one) keeps the draft and selects that committee as the source.
 */
function loadDraft(projectId: string, persona: string | null, committee: string | null, base?: CardDetail): Draft {
  if (persona && !base) return freshDraft(persona);
  if (committee) {
    const saved = loadDraft(projectId, null, null, base);
    return {
      ...saved,
      kind: "committee",
      committee_id: committee,
      job: null,
      // Template questions are fixed. A calibrated proposal must use the new source.
      criteria: saved.origin === "template" ? saved.criteria : null,
      request_id: saved.origin === "described" ? crypto.randomUUID() : saved.request_id,
    };
  }
  // Regeneration starts from the pinned revision and never loads the new-card draft.
  const initial = freshDraft();
  if (base) {
    Object.assign(initial, {
      baseId: base.scorecard_revision_id,
      scorecardId: base.scorecard_id,
      origin: "described",
      kind: base.authoring_source.kind ?? "none",
      persona_ids: sourceIds(base.authoring_source),
      committee_id: base.authoring_source.committee_id ?? null,
      name: base.name,
      description: base.description ?? "",
    } satisfies Partial<Draft>);
  }
  try {
    const saved = sessionStorage.getItem(draftKey(projectId, base?.scorecard_revision_id));
    if (saved) return { ...initial, ...(JSON.parse(saved) as Partial<Draft>) };
  } catch {
    // Storage blocked or a draft from an older build: start again.
  }
  return initial;
}

function forgetDraft(projectId: string, baseId: string | null) {
  try {
    sessionStorage.removeItem(draftKey(projectId, baseId));
  } catch {
    // The card already exists; a draft left behind only means the next wizard starts prefilled.
  }
}

/** The source as the API takes it. */
function audienceOf(draft: Draft): ScorecardAuthoringSource {
  const kind = draft.kind ?? "none";
  if (kind === "personas") return personaSource(draft.persona_ids);
  return kind === "committee" ? { kind, persona_ids: [], committee_id: draft.committee_id } : { kind, persona_ids: [] };
}

/** Whether a step's answers are complete enough to go on. Review is the end and is never "complete". */
function complete(step: StepId, draft: Draft): boolean {
  switch (step) {
    case "start":
      return draft.origin !== null;
    case "authoring-source":
      if (draft.kind === "committee") return draft.committee_id !== null;
      return draft.kind !== null && (draft.kind !== "personas" || draft.persona_ids.length > 0);
    case "describe":
      return draft.name.trim() !== "" && (draft.origin !== "described" || draft.description.trim() !== "");
    case "criteria":
      return !!draft.criteria?.length && (draft.origin === "template" ? draft.template !== null : draft.job !== null);
    case "review":
      return false;
  }
}

const ORDER: readonly StepId[] = STEPS.map((s) => s.id);

/** The wizard's screen: the step strip, the current step, and Back and Next. */
export function ScorecardWizard() {
  const { project: projectId = "" } = useAddressParams();
  const [search] = useSearchParams();
  const baseId = search.get("regenerate");
  const base = useQuery({
    queryKey: keys.scorecard(projectId, baseId ?? ""),
    queryFn: () => api.scorecard(projectId, baseId ?? ""),
    enabled: baseId !== null,
  });
  if (baseId && base.isPending)
    return (
      <Page>
        <Loading label="Loading scorecard" />
      </Page>
    );
  if (baseId && base.isError)
    return (
      <Page>
        <ErrorState error={base.error} onRetry={() => void base.refetch()} />
      </Page>
    );
  return <WizardFlow key={baseId ?? projectId} base={baseId ? base.data : undefined} />;
}

/** Keep a regeneration draft separate from the project's new-card draft. */
function WizardFlow({ base }: { base?: CardDetail }) {
  const { project: projectId = "", step: param = "start" } = useAddressParams();
  const [search] = useSearchParams();
  const initialPersona = useAddressSelection("persona", search.get("persona"));
  const initialCommittee = useAddressSelection("committee", search.get("committee"));
  const [draft, setDraft] = useState(() => loadDraft(projectId, initialPersona, initialCommittee, base));
  // A draft is valid only for the inputs that its job calibrated.
  const update = (change: Partial<Draft>, requestId?: string) =>
    setDraft((current) => {
      if (requestId !== undefined && requestId !== current.request_id) return current;
      const next = { ...current, ...change };
      if (
        current.origin !== next.origin ||
        (current.origin === "described" &&
          (current.name !== next.name ||
            current.description !== next.description ||
            JSON.stringify(audienceOf(current)) !== JSON.stringify(audienceOf(next))))
      ) {
        // A new input should not wait behind an active job for the old input.
        next.request_id = crypto.randomUUID();
        next.criteria = null;
        next.job = null;
      }
      return next;
    });
  const href = (step: StepId) => wizardHref(projectId, step, draft);
  useEffect(() => {
    try {
      sessionStorage.setItem(draftKey(projectId, draft.baseId), JSON.stringify(draft));
    } catch {
      // Without storage the draft still lives while this screen is open.
    }
  }, [projectId, draft]);
  const stepArea = useStepFocus(param);

  // A regeneration already has a generation mode and starts at Based on.
  const order = draft.baseId ? ORDER.slice(1) : ORDER;
  const step = (order as readonly string[]).includes(param) ? (param as StepId) : null;
  // The first step not yet answered: later steps cannot be opened by address until it is.
  const firstOpen = order.find((s) => !complete(s, draft)) ?? "review";
  if (step === null || order.indexOf(step) > order.indexOf(firstOpen)) {
    return <Navigate to={href(firstOpen)} replace />;
  }
  const at = order.indexOf(step);
  const next = order[at + 1];
  const back = order[at - 1];
  const strip = STEPS.filter((s) => order.includes(s.id)).map((s) => ({ id: s.id, label: s.label, href: href(s.id) }));
  // Answered steps on either side of this one, up to the first unanswered, stay a click away in the strip.
  const done = order.slice(0, order.indexOf(firstOpen)).filter((s) => s !== step);

  return (
    <Page>
      <ScreenHeader
        // A regeneration is reached from its scorecard, so the trail goes back through it.
        trail={[
          { label: "Scoring", href: scoringHref(projectId) },
          ...(base
            ? [{ label: base.name, href: scorecardHref(projectId, base.url_segment ?? base.scorecard_revision_id) }]
            : []),
        ]}
        title={draft.baseId ? "Regenerate scorecard" : "New scorecard"}
        explain="Define what the card measures and choose an optional source for its criteria."
      />
      <StepStrip label="Scorecard authoring steps" steps={strip} current={step} done={done} />
      <Panel padding="lg">
        <Stack gap="lg">
          {/* The step's own content, apart from Back and Next, so useStepFocus can tell where focus is. */}
          <div ref={stepArea}>
            {step === "start" && <StartStep draft={draft} update={update} />}
            {step === "authoring-source" && <JudgesStep projectId={projectId} draft={draft} update={update} />}
            {step === "describe" && <DescribeStep draft={draft} update={update} />}
            {step === "criteria" && <QuestionsStep projectId={projectId} draft={draft} update={update} />}
            {step === "review" && <ReviewStep projectId={projectId} draft={draft} />}
          </div>
          <Inline justify="between">
            {back ? (
              <IconLink framed glyph="back" label="Back" href={href(back)} />
            ) : (
              <Link
                button="quiet"
                href={draft.baseId ? scorecardHref(projectId, draft.baseId) : scorecardsHref(projectId)}
              >
                Cancel
              </Link>
            )}
            {next && <NextButton to={href(next)} enabled={complete(step, draft)} />}
          </Inline>
        </Stack>
      </Panel>
    </Page>
  );
}

function wizardHref(project: string, step: StepId, draft: Draft) {
  return draft.baseId ? scorecardRegenerateHref(project, step, draft.baseId) : scorecardWizardHref(project, step);
}

function NextButton({ to, enabled }: { to: string; enabled: boolean }) {
  const navigate = useNavigate();
  return (
    <Button variant="pri" isDisabled={!enabled} onPress={() => void navigate(to)}>
      Next
    </Button>
  );
}

interface StepProps {
  draft: Draft;
  update: (change: Partial<Draft>, requestId?: string) => void;
}

// ---------------------------------------------------------------------------- 1. How to start

const STARTS = [
  {
    value: "described",
    label: "Describe it in your own words",
    description: "Say what it should judge. We generate and calibrate the criteria.",
  },
  { value: "template", label: "Start from a template", description: "Begin with a ready-made set of criteria." },
];

function StartStep({ draft, update }: StepProps) {
  return (
    <RadioCards
      label="How do you want to start?"
      options={STARTS}
      value={draft.origin}
      // A different start means different questions: the ones already filled in are let go.
      onChange={(origin) =>
        origin !== draft.origin && update({ origin: origin as Origin, criteria: null, template: null, job: null })
      }
      isRequired
    />
  );
}

// ---------------------------------------------------------------------------- 2. Based on

// The first card stands for both kinds of source: which one it is follows from what is chosen in the finder.
const SOURCED = "sourced";
const AUDIENCES = [
  {
    value: SOURCED,
    label: "A persona or committee",
    description: "Use a persona's research, or a saved committee at its members' weights, to shape the criteria.",
  },
  {
    value: "none",
    label: SOURCE_LABELS.none,
    description: "Use your description without a persona or committee.",
  },
];

function JudgesStep({ projectId, draft, update }: StepProps & { projectId: string }) {
  const sourced = draft.kind === "personas" || draft.kind === "committee";
  return (
    <Stack gap="lg">
      <RadioCards
        label="What is this scorecard based on?"
        options={AUDIENCES}
        value={sourced ? SOURCED : draft.kind}
        // Choosing the first card again keeps the persona or committee already chosen under it.
        onChange={(kind) => {
          if (kind !== SOURCED) update({ kind: "none" });
          else if (!sourced) update({ kind: "personas" });
        }}
        isRequired
      />
      {sourced && (
        <PersonaFinder
          projectId={projectId}
          label="Persona or committee"
          description="Choose whose needs should inform the criteria."
          selection="single"
          personas={draft.kind === "personas" ? draft.persona_ids : []}
          committee={draft.kind === "committee" ? draft.committee_id : null}
          onChange={(choice) =>
            update(
              choice.committee
                ? { kind: "committee", committee_id: choice.committee }
                : // One persona informs a card; clearing the choice leaves the step waiting for another.
                  { kind: "personas", persona_ids: choice.personas.slice(-1), committee_id: null },
            )
          }
          chosenLabel="Chosen source"
          emptyChosen="Nothing chosen yet."
          searchLabel="Find a persona or committee"
          errorMessage={complete("authoring-source", draft) ? undefined : "Choose a persona or a committee."}
          empty={
            <Empty
              title="No personas or committees yet"
              action={
                <Link href={newPersonaHref(projectId)} icon="plus">
                  Add a persona
                </Link>
              }
            >
              Add a persona first, or choose No source for this scorecard.
            </Empty>
          }
          // The draft survives the trip to the committee form, which sends the founder back with it chosen.
          newCommitteeHref={newCommitteeHref(projectId, wizardHref(projectId, "authoring-source", draft))}
        />
      )}
    </Stack>
  );
}

// ---------------------------------------------------------------------------- 3. Describe it

function DescribeStep({ draft, update }: StepProps) {
  const described = draft.origin === "described";
  return (
    <Stack>
      <Heading level={2}>Describe it</Heading>
      <TextField
        label="Name"
        description="Such as Pricing page or Trust for a security buyer."
        value={draft.name}
        onChange={(name) => update({ name })}
        isRequired
        maxLength={NAME_MAX}
        autoFocus
        autoComplete="off"
      />
      <TextArea
        label="What should this scorecard judge?"
        description={
          described
            ? "In your own words. The criteria are proposed from this, and from the selected source."
            : "Optional. A sentence or two the graders read as what the scorecard is for."
        }
        value={draft.description}
        // The proposal was made from the old words; new words mean the next visit to Questions proposes afresh.
        onChange={(description) => update(described ? { description, criteria: null, job: null } : { description })}
        isRequired={described}
        maxLength={DESCRIPTION_MAX}
        rows={4}
      />
    </Stack>
  );
}

// ---------------------------------------------------------------------------- 4. Questions

function QuestionsStep({ projectId, draft, update }: StepProps & { projectId: string }) {
  if (draft.origin === "template") return <FromTemplate projectId={projectId} draft={draft} update={update} />;
  return <Proposed projectId={projectId} draft={draft} update={update} />;
}

/** The fixed templates to choose from; choosing one fills the questions with its own. */
function FromTemplate({ projectId, draft, update }: StepProps & { projectId: string }) {
  const query = useQuery({
    queryKey: keys.scorecardTemplates(projectId),
    queryFn: () => api.scorecardTemplates(projectId),
  });
  if (query.isPending) return <Loading layout="grid" label="Loading templates" />;
  if (!query.data || (query.error && !transientReadFailure(query.error)))
    return <ErrorState error={query.error} onRetry={() => void query.refetch()} />;
  const templates = query.data;
  return (
    <Stack gap="lg">
      <RefreshNotice query={query} />
      <RadioCards
        label="Template"
        options={templates.map((t) => ({ value: t.template, label: t.name, description: t.visit }))}
        value={draft.criteria ? draft.template : null}
        onChange={(chosen) => {
          const t = templates.find((x) => x.template === chosen);
          if (t) update({ template: t.template, criteria: t.criteria });
        }}
        isRequired
      />
      {draft.criteria && draft.template && <ScorecardQuestions criteria={draft.criteria ?? []} />}
    </Stack>
  );
}

/** The model's proposal for a described card: start calibration, follow it, then preview the rubric. */
function Proposed({ projectId, draft, update }: StepProps & { projectId: string }) {
  const job = draft.job;
  const propose = useMutation({
    mutationFn: (requestId: string) =>
      api.draftScorecard(projectId, {
        request_id: requestId,
        name: draft.name.trim(),
        description: draft.description.trim(),
        authoring_source: audienceOf(draft),
        base_scorecard_revision_id: draft.baseId,
      }),
    onSuccess: (started, requestId) => update({ job: started.id, draftId: null, criteria: null }, requestId),
  });
  const query = useQuery({
    queryKey: keys.scorecardDraft(projectId, job ?? ""),
    queryFn: () => api.scorecardDraft(projectId, job ?? ""),
    enabled: job !== null,
    // Ask again every two seconds while the job works, so its questions appear when it ends.
    refetchInterval: (q) => (q.state.data && isActive(q.state.data.job.state) ? 2000 : false),
  });
  const proposed = query.data?.criteria ?? null;
  const draftId = query.data?.draft_id ?? null;
  // Keep the finished preview when navigating back to Review.
  useEffect(() => {
    if (proposed && draft.criteria === null) update({ criteria: proposed, draftId }, draft.request_id);
  });
  // With no proposal yet, one is started as the step opens; the button asks again after a failure.
  const { mutate, isIdle } = propose;
  useEffect(() => {
    if (job === null && isIdle) mutate(draft.request_id);
  }, [job, isIdle, mutate, draft.request_id]);

  const again = (
    <Button onPress={() => propose.mutate(draft.request_id)} isPending={propose.isPending}>
      Generate again
    </Button>
  );
  // A failed job can be retried without starting the wizard again.
  const stuck = (reason: string) => (
    <Stack>
      <Text role="alert">{reason}</Text>
      {again}
    </Stack>
  );
  if (propose.isError && draft.criteria === null) return stuck(errorMessage(propose.error));
  if (job === null || query.isPending) return <Loading compact label="Starting the proposal" />;
  if (!query.data || (query.error && !transientReadFailure(query.error)))
    return <ErrorState error={query.error} onRetry={() => void query.refetch()} />;
  const state = query.data.job;
  if (isActive(state.state)) {
    return (
      <>
        <RefreshNotice query={query} />
        <JobProgress
          job={state}
          title="Calibrating the scorecard"
          barLabel="Calibration progress"
          queuedStage="The scorecard is in the queue."
          note="This can take a few minutes. You can leave and return to review the criteria."
        />
      </>
    );
  }
  if (draft.criteria === null) return stuck(state.error || "The criteria could not be proposed.");
  return (
    <Stack>
      <RefreshNotice query={query} />
      <ScorecardQuestions criteria={draft.criteria ?? []} />
      {/* If a new request is refused, keep the completed preview. */}
      {propose.isError && <Text role="alert">{errorMessage(propose.error)}</Text>}
      <Inline>{again}</Inline>
    </Stack>
  );
}

// ---------------------------------------------------------------------------- 5. Review and create

/** Everything chosen, each with an Edit link back to its step, and the one button that creates the card. */
function ReviewStep({ projectId, draft }: { projectId: string; draft: Draft }) {
  const navigate = useNavigate();
  const cache = useQueryClient();
  // Only query a roster to name selected sources.
  const { options } = usePersonaOptions(projectId, draft.kind === "personas");
  // Only to name a chosen committee.
  const committees = useQuery({
    queryKey: keys.committees(projectId),
    queryFn: () => api.committees(projectId),
    enabled: draft.kind === "committee",
  });
  // The draft's request id makes a repeated press find the card the first one made, not make a second.
  const create = useMutation({
    mutationFn: () =>
      draft.baseId && draft.scorecardId
        ? api.saveScorecard(projectId, draft.scorecardId, {
            base_scorecard_revision_id: draft.baseId,
            draft_id: draft.draftId,
          })
        : api.createScorecard(projectId, {
            request_id: draft.request_id,
            origin: draft.origin ?? "described",
            name: draft.name.trim(),
            description: draft.description.trim() || null,
            authoring_source: audienceOf(draft),
            template: draft.origin === "template" ? draft.template : null,
            draft_id: draft.origin === "described" ? draft.draftId : null,
          }),
    onSuccess: (card: CardDetail) => {
      forgetDraft(projectId, draft.baseId);
      void cache.invalidateQueries({ queryKey: keys.scorecards(projectId) });
      cache.setQueryData(keys.scorecard(projectId, card.scorecard_revision_id), card);
      void navigate(scorecardHref(projectId, card.url_segment ?? card.scorecard_revision_id));
    },
  });
  // A pencil beside each answer, named by the answer it reopens: several sit on this one screen.
  const edit = (step: StepId, what: string) => (
    <IconLink glyph="edit" label={`Edit ${what}`} href={wizardHref(projectId, step, draft)} />
  );
  // The chosen personas by name, in the order chosen; one no longer found is left out.
  const names = new Map(options.map((p) => [p.value, p.label]));
  const committee = committees.data?.find((c) => c.id === draft.committee_id);
  const sourceName =
    draft.kind === "committee"
      ? (committee?.name ?? SOURCE_LABELS.committee)
      : draft.kind === "personas"
        ? draft.persona_ids
            .map((id) => names.get(id))
            .filter(Boolean)
            .join(", ") || "Chosen personas"
        : SOURCE_LABELS[draft.kind ?? "none"];
  const start = STARTS.find((s) => s.value === draft.origin)?.label ?? "";
  const questions = draft.criteria ?? [];
  return (
    <Stack>
      <Heading level={2}>Review</Heading>
      <Facts>
        {!draft.baseId && (
          <Fact label="Started">
            {start} {edit("start", "how it started")}
          </Fact>
        )}
        <Fact label="Based on">
          {sourceName} {edit("authoring-source", "what it is based on")}
        </Fact>
        <Fact label="Name">
          {draft.name.trim()} {edit("describe", "name")}
        </Fact>
        <Fact label="What it measures">{draft.description.trim() || "Not given"}</Fact>
        <Fact label="Criteria">
          <Stack gap="2xs" as="span">
            {questions.map((q) => (
              <span key={q.id}>{q.title.trim()}</span>
            ))}
            <Link href={wizardHref(projectId, "criteria", draft)} iconEnd="forward">
              Review anchors
            </Link>
          </Stack>
        </Fact>
      </Facts>
      {create.isError && <Text role="alert">{errorMessage(create.error)}</Text>}
      <Inline>
        <Button variant="pri" isPending={create.isPending} onPress={() => create.mutate()}>
          {draft.baseId ? "Publish revision" : "Create scorecard"}
        </Button>
      </Inline>
    </Stack>
  );
}
