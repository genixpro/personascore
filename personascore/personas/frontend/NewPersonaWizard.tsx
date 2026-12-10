/**
 * The persona creation wizard (`/p/:project/personas/new/:step`): six steps that take a founder from "who is this
 * for?" to a persona being researched.
 *
 * 1. Persona or committee: which of the two to add. The Personas screen has one way to add (its dashed first
 *    item), so the choice is made here instead of by separate buttons (user decision, 2026-12-10). A committee
 *    leaves the wizard for its own form (Committees.tsx); a persona carries on.
 * 2. Start: from scratch, from a persona the model suggests for the product, or from a directory listing.
 * 3. Who they are: job title, where they work, description.
 * 4. Their part in buying: buying role and default committee weight.
 * 5. What to research: the sections, with the role always on and at least one more.
 * 6. Review and create: everything chosen, with Edit links, and one button that creates and researches.
 *
 * A directory listing brings its own frozen research, so choosing one skips straight to Review, where the button
 * copies it instead. The draft lives in session storage under the project, with the request id the server uses
 * to fix the new persona's id: a reload keeps what was typed, and a repeated submission finds the persona it made.
 */
import { useAddressParams } from "@/general/frontend/navigation/addresses";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useMemo, useState } from "react";
import { Navigate, useNavigate, useSearchParams } from "react-router";
import { transientReadFailure, api, errorMessage, keys } from "@/general/frontend/backend_api/client";
import type {
  BuyingRole,
  DirectoryEntry,
  PersonaOut,
  PersonaSuggestionSetOut,
  ResearchModule,
} from "@/general/frontend/backend_api/types";
import { QuotedAction } from "@/general/frontend/billing/QuotedAction";
import { IconLink } from "@/general/frontend/ui/controls/IconButton";
import { Button } from "@/general/frontend/ui/controls/Button";
import { Link } from "@/general/frontend/ui/controls/Link";
import { isActive, JobProgress } from "@/general/frontend/ui/display/JobProgress";
import { RadioCards } from "@/general/frontend/ui/forms/RadioCards";
import { SearchField, TextArea, TextField } from "@/general/frontend/ui/forms/fields";
import { Inline, Stack } from "@/general/frontend/ui/layout/Layout";
import { Page } from "@/general/frontend/ui/layout/Page";
import { Panel } from "@/general/frontend/ui/layout/Panel";
import { RefreshNotice, Empty, ErrorState, Loading } from "@/general/frontend/ui/layout/States";
import { Facts, Fact, Heading, Text } from "@/general/frontend/ui/layout/Text";
import { ScreenHeader } from "@/general/frontend/ui/screen/ScreenHeader";
import { StepStrip } from "@/general/frontend/ui/screen/StepStrip";
import { useStepFocus } from "@/general/frontend/ui/screen/useStepFocus";
import { RESEARCH_SECTIONS, ROLES, roleLabel, AUTHORING_WEIGHTS, authoringWeightLabel } from "./format";
import { newCommitteeHref, newPersonaHref, personaHref, personasHref } from "./links";
import { ResearchModules } from "./ResearchModules";

// The add-persona limits the API enforces (PersonaCreate), repeated so a field stops at them as it is typed.
const NAME_MAX = 120;
const SEGMENT_MAX = 200;
const DESCRIPTION_MAX = 3000;
// How many directory listings the Start step shows at once; the search narrows the rest.
const LISTINGS_SHOWN = 8;

export const STEPS = [
  { id: "kind", label: "Persona or committee" },
  { id: "start", label: "Start" },
  { id: "who", label: "Who they are" },
  { id: "buying", label: "Their part in buying" },
  { id: "research", label: "What to research" },
  { id: "review", label: "Review" },
] as const;
type StepId = (typeof STEPS)[number]["id"];

/** What the wizard is adding. Only a persona has further steps here; a committee has its own form. */
type Kind = "persona" | "committee";

type StartKind = "scratch" | "suggest" | "directory";

/** A listing chosen at the Start step: enough to copy it and to say what will be added. */
export interface Listing {
  key: string;
  snapshot_version: string;
  name: string;
  segment: string;
}

/** Everything the wizard has collected so far, as kept in session storage. */
export interface Draft {
  // Fixes the new persona's id on the server, so a repeated submission finds the persona it already made.
  request_id: string;
  // The first step's answer: a persona, a committee, or not chosen yet.
  kind: Kind | null;
  // The Start step's answers: how the user began, and the suggestion or listing chosen there.
  start: StartKind | null;
  candidate: string | null;
  listing: Listing | null;
  // The persona itself, as PersonaCreate and the sections the wizard sends.
  name: string;
  segment: string;
  description: string;
  buying_role: BuyingRole;
  default_committee_weight: number;
  research_modules: ResearchModule[];
}

/** A fresh draft: every section on, and the API's own defaults for the role and weight. */
export function freshDraft(): Draft {
  return {
    request_id: crypto.randomUUID(),
    kind: null,
    start: null,
    candidate: null,
    listing: null,
    name: "",
    segment: "",
    description: "",
    buying_role: "user",
    default_committee_weight: 2,
    research_modules: RESEARCH_SECTIONS.map((s) => s.id),
  };
}

/** Where a project's draft is kept. It holds only what the user typed and a random id. */
export function draftKey(projectId: string, copyDraft = false): string {
  return `persona-wizard/${projectId}${copyDraft ? "/copy" : ""}`;
}

function loadDraft(storageKey: string): Draft {
  try {
    const saved = sessionStorage.getItem(storageKey);
    if (saved) return { ...freshDraft(), ...(JSON.parse(saved) as Partial<Draft>) };
  } catch {
    // Storage blocked or a draft from an older build: start again.
  }
  return freshDraft();
}

/**
 * Open Review on a directory listing, using a separate draft from the project's Add persona flow.
 */
export function draftFromListing(projectId: string, listing: Listing) {
  const draft: Draft = { ...freshDraft(), kind: "persona", start: "directory", listing };
  try {
    sessionStorage.setItem(draftKey(projectId, true), JSON.stringify(draft));
  } catch {
    // Without storage the wizard opens at its start, where the listing can be chosen again.
  }
}

function forgetDraft(storageKey: string) {
  try {
    sessionStorage.removeItem(storageKey);
  } catch {
    // The persona already exists; a draft left behind only means the next wizard starts prefilled.
  }
}

/** Whether a step's answers are complete enough to go on. Review is the end and is never "complete". */
function complete(step: StepId, draft: Draft): boolean {
  switch (step) {
    case "kind":
      // A committee is made on its own form, so only a persona opens the steps that follow.
      return draft.kind === "persona";
    case "start":
      return (
        draft.start === "scratch" ||
        (draft.start === "suggest" && draft.candidate !== null) ||
        (draft.start === "directory" && draft.listing !== null)
      );
    case "who":
      return draft.name.trim() !== "";
    case "buying":
      return true;
    case "research":
      return draft.research_modules.some((s) => s !== "role");
    case "review":
      return false;
  }
}

/**
 * The steps this draft goes through. A committee has only the first, since its own form follows; a directory copy
 * skips from Start to Review, since its research is frozen.
 */
function route(draft: Draft): readonly StepId[] {
  if (draft.kind === "committee") return ["kind"];
  return draft.start === "directory" ? ["kind", "start", "review"] : STEPS.map((s) => s.id);
}

/** The wizard's screen: the step strip, the current step, and Back and Next. */
export function NewPersonaWizard() {
  const { project: projectId = "", step: param = "kind" } = useAddressParams();
  const [params] = useSearchParams();
  const copyDraft = params.has("copy");
  const storageKey = draftKey(projectId, copyDraft);
  return (
    <ProjectPersonaWizard
      key={storageKey}
      storageKey={storageKey}
      projectId={projectId}
      param={param}
      copyDraft={copyDraft}
    />
  );
}

/** Keep each draft alive between steps and reload it when the project or flow changes. */
function ProjectPersonaWizard({
  storageKey,
  projectId,
  param,
  copyDraft,
}: {
  storageKey: string;
  projectId: string;
  param: string;
  copyDraft: boolean;
}) {
  const [draft, setDraft] = useState(() => loadDraft(storageKey));
  // Every step link keeps the user in the draft they started.
  const href = (step: StepId) => newPersonaHref(projectId, step, copyDraft);
  const update = (change: Partial<Draft>) => setDraft((d) => ({ ...d, ...change }));
  useEffect(() => {
    try {
      sessionStorage.setItem(storageKey, JSON.stringify(draft));
    } catch {
      // Without storage the draft still lives while this screen is open.
    }
  }, [storageKey, draft]);
  // Back and Next leave focus behind when the step changes; this puts it in the new step (useStepFocus.ts).
  const stepArea = useStepFocus(param);

  const path = route(draft);
  const step = (path as readonly string[]).includes(param) ? (param as StepId) : null;
  // The first step not yet answered: later steps cannot be opened by address until it is.
  const firstOpen = path.find((s) => !complete(s, draft)) ?? "review";
  if (step === null || path.indexOf(step) > path.indexOf(firstOpen)) {
    return <Navigate to={href(firstOpen)} replace />;
  }
  // The neighbouring steps of this draft's route, and the strip's links: every step, with those answered marked done.
  const at = path.indexOf(step);
  const next = path[at + 1];
  const back = path[at - 1];
  const strip = STEPS.filter((s) => path.includes(s.id)).map((s) => ({
    id: s.id,
    label: s.label,
    href: href(s.id),
  }));
  // Answered steps on either side of this one, up to the first unanswered: back from Review's Edit, the later steps
  // stay a click away. The strip never links the current step, and Review is never "answered".
  const done = path.slice(0, path.indexOf(firstOpen)).filter((s) => s !== step);

  return (
    <Page>
      <ScreenHeader
        trail={[{ label: "Personas", href: personasHref(projectId) }]}
        title={step === "kind" ? "New persona or committee" : "New persona"}
        explain={
          step === "kind"
            ? "A persona is one person your product is for. A committee is a group of them who judge a page together."
            : "A few questions about who this is for. At the end, the persona is created and research starts."
        }
      />
      <StepStrip label="New persona steps" steps={strip} current={step} done={done} />
      <Panel padding="lg">
        <Stack gap="lg">
          {/* The step's own content, apart from Back and Next, so useStepFocus can tell where focus is. */}
          <div ref={stepArea}>
            {step === "kind" && <KindStep draft={draft} update={update} />}
            {step === "start" && <StartStep projectId={projectId} draft={draft} update={update} />}
            {step === "who" && <WhoStep draft={draft} update={update} />}
            {step === "buying" && <BuyingStep draft={draft} update={update} />}
            {step === "research" && <ResearchStep draft={draft} update={update} />}
            {step === "review" && (
              <ReviewStep projectId={projectId} draft={draft} storageKey={storageKey} href={href} />
            )}
          </div>
          <Inline justify="between">
            {back ? (
              <IconLink framed glyph="back" label="Back" href={href(back)} />
            ) : (
              <Link button="quiet" href={personasHref(projectId)}>
                Cancel
              </Link>
            )}
            {step === "kind" && draft.kind === "committee" ? (
              <NextButton href={newCommitteeHref(projectId)} enabled />
            ) : (
              next && <NextButton href={href(next)} enabled={complete(step, draft)} />
            )}
          </Inline>
        </Stack>
      </Panel>
    </Page>
  );
}

function NextButton({ href, enabled }: { href: string; enabled: boolean }) {
  const navigate = useNavigate();
  return (
    <Button variant="pri" isDisabled={!enabled} onPress={() => void navigate(href)}>
      Next
    </Button>
  );
}

interface StepProps {
  draft: Draft;
  update: (change: Partial<Draft>) => void;
}

// ---------------------------------------------------------------------------- 1. Persona or committee

const KINDS = [
  {
    value: "persona",
    label: "A persona",
    description: "One person your product is for, researched from what people in their role say.",
  },
  {
    value: "committee",
    label: "A committee",
    description: "A group of personas whose needs guide scorecard drafting.",
  },
];

/** The choice the Personas screen's two header buttons used to make. Next opens the committee form for a committee. */
function KindStep({ draft, update }: StepProps) {
  return (
    <RadioCards
      label="What do you want to add?"
      options={KINDS}
      value={draft.kind}
      onChange={(kind) => update({ kind: kind as Kind })}
      isRequired
    />
  );
}

// ---------------------------------------------------------------------------- 2. Start

const STARTS = [
  { value: "scratch", label: "Start from scratch", description: "Describe the person yourself." },
  {
    value: "suggest",
    label: "Suggest personas for my product",
    description: "We propose people from your product's description; pick one and adjust it.",
  },
  {
    value: "directory",
    label: "Start from the directory",
    description: "Add a persona someone has already researched and shared.",
  },
];

function StartStep({ projectId, draft, update }: StepProps & { projectId: string }) {
  return (
    <>
      <RadioCards
        label="How do you want to start?"
        options={STARTS}
        value={draft.start}
        onChange={(start) => update({ start: start as StartKind, candidate: null, listing: null })}
        isRequired
      />
      {draft.start === "suggest" && <Suggestions projectId={projectId} draft={draft} update={update} />}
      {draft.start === "directory" && <Listings draft={draft} update={update} />}
    </>
  );
}

/** The model's suggestions for the product: the newest run's suggestions, or a button that starts a run. */
function Suggestions({ projectId, draft, update }: StepProps & { projectId: string }) {
  const cache = useQueryClient();
  const query = useQuery({
    queryKey: keys.personaSuggestions(projectId),
    queryFn: () => api.personaSuggestions(projectId),
    // Ask again every two seconds while a run is under way, so its suggestions appear when it ends.
    refetchInterval: (q) => (q.state.data?.job && isActive(q.state.data.job.state) ? 2000 : false),
  });
  const run = useMutation({
    mutationFn: () => api.suggestPersonas(projectId),
    onSuccess: (job) => {
      // The accepted job is authoritative. Keep the last completed suggestions until its replacements arrive.
      const queryKey = keys.personaSuggestions(projectId);
      cache.setQueryData<PersonaSuggestionSetOut>(queryKey, (previous) => ({
        id: previous?.id ?? null,
        suggestions: previous?.suggestions ?? [],
        created_at: previous?.created_at ?? null,
        job,
      }));
      return cache.invalidateQueries({ queryKey });
    },
  });
  if (query.isPending) return <Loading layout="grid" label="Loading suggestions" />;
  if (!query.data || (query.error && !transientReadFailure(query.error)))
    return <ErrorState error={query.error} onRetry={() => void query.refetch()} />;
  // A run under way shows as loading; otherwise its suggestions, or a way to ask for some.
  const { job, suggestions } = query.data;
  const active = job && isActive(job.state);
  const ask = (
    <Button onPress={() => run.mutate()} isPending={run.isPending}>
      {job?.state === "failed" ? "Retry suggestions" : suggestions.length ? "Suggest again" : "Suggest personas"}
    </Button>
  );
  return (
    <Stack>
      <RefreshNotice query={query} />
      {active && (
        <JobProgress
          job={job}
          title="Finding suggested personas"
          barLabel="Suggestion progress"
          queuedStage="Your suggestions are queued."
          note="You can leave this page and return to Suggest personas for the results."
        />
      )}
      {run.isError && <Text role="alert">{errorMessage(run.error)}</Text>}
      {job?.state === "failed" && <Text role="alert">{job.error || "The suggestions could not be made."}</Text>}
      {suggestions.length === 0 ? (
        !active && (
          <Empty title="No suggestions yet" action={ask}>
            They come from your product&apos;s description.
          </Empty>
        )
      ) : (
        <>
          <RadioCards
            label={active || job?.state === "failed" ? "Previous suggestions" : "Suggested personas"}
            description="Choose one. You can change everything on the next steps."
            options={suggestions.map((c) => ({ value: c.id, label: c.name, description: c.reason }))}
            value={draft.candidate}
            onChange={(id) => {
              // Choosing a candidate fills the next two steps, which the user may still change.
              const c = suggestions.find((x) => x.id === id);
              if (c)
                update({
                  candidate: c.id,
                  name: c.name,
                  segment: c.segment,
                  description: c.description,
                  buying_role: c.buying_role,
                  default_committee_weight: c.weight,
                });
            }}
          />
          {!active && ask}
        </>
      )}
    </Stack>
  );
}

/** Directory listings to start from, narrowed by a search over their names and segments. */
function Listings({ draft, update }: StepProps) {
  const [search, setSearch] = useState("");
  const query = useQuery({ queryKey: ["directory"], queryFn: () => api.directory() });
  // A few listings at a time: every word of the search must appear in the name or segment.
  const shown = useMemo(() => {
    const words = search.trim().toLowerCase();
    const all: DirectoryEntry[] = query.data?.entries ?? [];
    const matching = words ? all.filter((e) => `${e.name} ${e.segment}`.toLowerCase().includes(words)) : all;
    return matching.slice(0, LISTINGS_SHOWN);
  }, [query.data, search]);
  if (query.isPending) return <Loading layout="grid" label="Loading the directory" />;
  if (!query.data || (query.error && !transientReadFailure(query.error)))
    return <ErrorState error={query.error} onRetry={() => void query.refetch()} />;
  // An empty match is said plainly, with the way out: start from scratch instead.
  return (
    <Stack>
      <RefreshNotice query={query} />
      <SearchField label="Search the directory" value={search} onChange={setSearch} />
      {shown.length === 0 ? (
        <Empty title="No listing matches">Try another word, or start from scratch.</Empty>
      ) : (
        <RadioCards
          label="Directory personas"
          options={shown.map((e) => ({
            value: e.id,
            label: e.name,
            description: [e.segment, roleLabel(e.buying_role)].filter(Boolean).join(" · "),
          }))}
          value={draft.listing?.key ?? null}
          onChange={(key) => {
            const e = shown.find((x) => x.id === key);
            if (e)
              update({
                listing: { key: e.id, snapshot_version: e.snapshot_version, name: e.name, segment: e.segment },
              });
          }}
        />
      )}
    </Stack>
  );
}

// ---------------------------------------------------------------------------- 3. Who they are

function WhoStep({ draft, update }: StepProps) {
  return (
    <Stack>
      <Heading level={2}>Who they are</Heading>
      <TextField
        label="Job title"
        description="A role, such as Head of Product. A first name and a portrait are invented for them."
        value={draft.name}
        onChange={(name) => update({ name })}
        isRequired
        maxLength={NAME_MAX}
        autoFocus
        autoComplete="off"
      />
      <TextField
        label="Where they work"
        description="Optional. Such as 20 to 80 person B2B software companies."
        value={draft.segment}
        onChange={(segment) => update({ segment })}
        maxLength={SEGMENT_MAX}
      />
      <TextArea
        label="Description"
        description="Optional. What they are trying to do and what worries them, in your words."
        value={draft.description}
        onChange={(description) => update({ description })}
        maxLength={DESCRIPTION_MAX}
        rows={4}
      />
    </Stack>
  );
}

// ---------------------------------------------------------------------------- 4. Their part in buying

// format.ts words each meaning as a fragment to follow a label ("Evaluator · compares the options"); standing alone
// on a card it reads as a sentence, so it starts with a capital.
const sentence = (text = "") => text.charAt(0).toUpperCase() + text.slice(1);
const ROLE_CARDS = Object.entries(ROLES).map(([value, role]) => ({
  value,
  label: role.label,
  description: sentence(role.meaning),
}));
const AUTHORING_WEIGHT_CARDS = AUTHORING_WEIGHTS.map((label, weight) => {
  const [number, meaning] = label.split(" · ");
  return { value: String(weight), label: number ?? String(weight), description: sentence(meaning) };
});

function BuyingStep({ draft, update }: StepProps) {
  return (
    <Stack gap="lg">
      <RadioCards
        label="Their part in buying"
        options={ROLE_CARDS}
        value={draft.buying_role}
        onChange={(role) => update({ buying_role: role as BuyingRole })}
        isRequired
      />
      <RadioCards
        label="Default committee weight"
        description="Their starting authoring priority when added to a committee."
        options={AUTHORING_WEIGHT_CARDS}
        value={String(draft.default_committee_weight)}
        onChange={(weight) => update({ default_committee_weight: Number(weight) })}
        isRequired
      />
    </Stack>
  );
}

// ---------------------------------------------------------------------------- 5. What to research

/** The module selection the creation flow will send to the researcher. */
function ResearchStep({ draft, update }: StepProps) {
  return (
    <ResearchModules
      label="What to research"
      description="Research reads what people in this role say on the web, with a source for every finding."
      sections={draft.research_modules}
      onChange={(sections) => update({ research_modules: sections })}
    />
  );
}

// ---------------------------------------------------------------------------- 6. Review and create

function ReviewStep({
  projectId,
  draft,
  storageKey,
  href,
}: {
  projectId: string;
  draft: Draft;
  storageKey: string;
  href: (step: StepId) => string;
}) {
  const navigate = useNavigate();
  const cache = useQueryClient();
  // A successful copy clears the copy draft and leaves the project's manual draft available.
  const done = (p: PersonaOut) => {
    forgetDraft(storageKey);
    void cache.invalidateQueries({ queryKey: keys.personas(projectId) });
    void navigate(personaHref(projectId, p.url_segment ?? p.id));
  };
  // The one call that creates the persona and starts its research; the quote is the price the founder accepted.
  const create = useMutation({
    mutationFn: (quote: string) =>
      api.newPersona(projectId, {
        request_id: draft.request_id,
        name: draft.name.trim(),
        segment: draft.segment.trim(),
        description: draft.description.trim(),
        buying_role: draft.buying_role,
        default_committee_weight: draft.default_committee_weight,
        research_modules: draft.research_modules,
        quote_id: quote,
      }),
    onSuccess: done,
  });
  // A directory copy instead brings the listing's frozen research, so nothing is priced or researched.
  const listing = draft.listing;
  const copy = useMutation({
    mutationFn: (l: Listing) => api.importPersona(projectId, l.key, l.snapshot_version, draft.request_id),
    onSuccess: done,
  });
  // A pencil beside each answer, named by the answer it reopens: several sit on this one screen.
  const edit = (step: StepId, what: string) => <IconLink glyph="edit" label={`Edit ${what}`} href={href(step)} />;

  if (draft.start === "directory" && listing) {
    return (
      <Stack>
        <Heading level={2}>Review</Heading>
        <Facts>
          <Fact label="From the directory">
            {listing.name}
            {listing.segment && ` · ${listing.segment}`} {edit("start", "the persona to copy")}
          </Fact>
        </Facts>
        <Text tone="muted">Its research comes with it, as it was published. No new research run starts.</Text>
        {copy.isError && <Text role="alert">{errorMessage(copy.error)}</Text>}
        <Inline>
          <Button variant="pri" isPending={copy.isPending} onPress={() => copy.mutate(listing)}>
            Add this persona
          </Button>
        </Inline>
      </Stack>
    );
  }
  // The sections in the registry's order, worded as on the persona's page.
  const chosen = RESEARCH_SECTIONS.filter((s) => draft.research_modules.includes(s.id)).map((s) => s.title);
  return (
    <Stack>
      <Heading level={2}>Review</Heading>
      <Facts>
        <Fact label="Job title">
          {draft.name.trim()} {edit("who", "job title")}
        </Fact>
        <Fact label="Where they work">{draft.segment.trim() || "Not given"}</Fact>
        <Fact label="Description">{draft.description.trim() || "Not given"}</Fact>
        <Fact label="Part in buying">
          {roleLabel(draft.buying_role)} · Default committee weight{" "}
          {authoringWeightLabel(draft.default_committee_weight)} {edit("buying", "part in buying")}
        </Fact>
        <Fact label="Research">
          {chosen.join(", ")} {edit("research", "research")}
        </Fact>
      </Facts>
      {/* QuotedAction reports a refused quote or a refused create itself, and offers the price again. */}
      <Inline>
        <QuotedAction
          project={projectId}
          request={{ pricing_target: { kind: "persona_research", authoring_request_id: draft.request_id } }}
          label="Create and research"
          onConfirm={async (quote) => {
            await create.mutateAsync(quote);
          }}
        />
      </Inline>
    </Stack>
  );
}
