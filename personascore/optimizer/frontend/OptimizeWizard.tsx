/**
 * The wizard that starts an optimization (`/p/:project/improve/optimize/new/:step`,
 * docs/design/content-optimization.md): four steps from "what do you want to optimize?" to candidates being written.
 *
 * 1. What: a ready-made format (a hero, an ad, pricing, plain text), one the project saved, or a blank one.
 * 2. Fields: the format's fields as a list in the builder, already filled in for a ready-made one, so most founders
 *    only read this step and go on; a field's questions open one field at a time.
 * 3. Goal: what to call the optimization, what the content should achieve, and optionally the version in use today,
 *    which is then judged beside the candidates.
 * 4. Scorecards: the scorecards that judge, how much work to do, the price, and the button that starts it.
 *
 * The draft lives in session storage under the project, with the request id the server uses to start one
 * optimization from a repeated submission, so a reload keeps what was typed. The fields are checked by the server
 * as the founder leaves step 2 (`checkFormat`): it gives each field the key its content is kept under, and the
 * founder's own version is typed against those keys.
 */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { Navigate, useNavigate, useParams } from "react-router";
import { api, errorMessage, keys } from "@/general/frontend/backend_api/client";
import type { FormatField, OptimizationSize } from "@/general/frontend/backend_api/types";
import { IconLink } from "@/general/frontend/ui/controls/IconButton";
import { Button } from "@/general/frontend/ui/controls/Button";
import { Link } from "@/general/frontend/ui/controls/Link";
import { plural } from "@/general/frontend/ui/display/format";
import { ChoiceList } from "@/general/frontend/ui/forms/ChoiceList";
import { RadioCards } from "@/general/frontend/ui/forms/RadioCards";
import { Checkbox, TextArea, TextField } from "@/general/frontend/ui/forms/fields";
import { Inline, Stack } from "@/general/frontend/ui/layout/Layout";
import { Page } from "@/general/frontend/ui/layout/Page";
import { Panel } from "@/general/frontend/ui/layout/Panel";
import { Empty, ErrorState, Loading } from "@/general/frontend/ui/layout/States";
import { Heading, Text } from "@/general/frontend/ui/layout/Text";
import { ScreenHeader } from "@/general/frontend/ui/screen/ScreenHeader";
import { StepStrip } from "@/general/frontend/ui/screen/StepStrip";
import { useStepFocus } from "@/general/frontend/ui/screen/useStepFocus";
import { scorecardWizardHref } from "@/scorecards/frontend/links";
import { ContentForm } from "./ContentForm";
import { FormatBuilder } from "./FormatBuilder";
import { FormatOutline } from "./FormatOutline";
import {
  blankField,
  fieldCount,
  fieldsProblem,
  filledContent,
  toEditable,
  toFields,
  withKeys,
  type Content,
  type EditableField,
} from "./fields";
import { optimizationHref, optimizeHref, optimizeWizardHref } from "./links";

// The limits the API enforces (store/optimizations.py, store/formats.py), repeated so a field stops at them.
const NAME_MAX = 120;
const GOAL_MAX = 2000;
const MOST_SCORECARDS = 3;

export const STEPS = [
  { id: "format", label: "What" },
  { id: "fields", label: "Fields" },
  { id: "goal", label: "Goal" },
  { id: "scorecards", label: "Scorecards" },
] as const;
type StepId = (typeof STEPS)[number]["id"];

/** Everything the wizard has collected so far, as kept in session storage. */
export interface Draft {
  // Fixes the optimization on the server, so a repeated submission finds the one it already started.
  request_id: string;
  // Where the fields came from: "template:hero", "saved:fmt_1" or "blank". Null until something is chosen.
  source: string | null;
  format_name: string;
  format_description: string;
  // A ready-made format's sentence on where its limits come from.
  limits_note: string;
  rows: EditableField[] | null;
  // The fields as the server keyed them; null until step 2 is passed, and again whenever a field is edited.
  checked: FormatField[] | null;
  name: string;
  goal: string;
  // Whether the founder's current version is scored too, and that version by field key.
  own: boolean;
  starting: Content;
  scorecard_revision_ids: string[];
  size: OptimizationSize;
}

/** A fresh draft. */
export function freshDraft(): Draft {
  return {
    request_id: crypto.randomUUID(),
    source: null,
    format_name: "",
    format_description: "",
    limits_note: "",
    rows: null,
    checked: null,
    name: "",
    goal: "",
    own: false,
    starting: {},
    scorecard_revision_ids: [],
    size: "standard",
  };
}

/** Where a project's draft is kept. It holds only what the user typed and a random id. */
export function draftKey(projectId: string): string {
  return `optimize-wizard/${projectId}`;
}

export function loadDraft(projectId: string): Draft {
  try {
    const saved = sessionStorage.getItem(draftKey(projectId));
    if (saved) return { ...freshDraft(), ...(JSON.parse(saved) as Partial<Draft>) };
  } catch {
    // Storage blocked or a draft from an older build: start again.
  }
  return freshDraft();
}

function forgetDraft(projectId: string) {
  try {
    sessionStorage.removeItem(draftKey(projectId));
  } catch {
    // The optimization has started; a draft left behind only means the next wizard starts prefilled.
  }
}

/** Whether the fields can be sent for checking: every row is usable and the format has a name. */
function fieldsReady(draft: Draft): boolean {
  return draft.rows !== null && fieldsProblem(draft.rows) === null && draft.format_name.trim() !== "";
}

/** Whether a step's answers are complete enough to open the next. The last step is never "complete". */
function complete(step: StepId, draft: Draft): boolean {
  switch (step) {
    case "format":
      return draft.source !== null && draft.rows !== null;
    case "fields":
      return fieldsReady(draft) && draft.checked !== null;
    case "goal":
      return draft.name.trim() !== "";
    case "scorecards":
      return false;
  }
}

const ORDER: readonly StepId[] = STEPS.map((s) => s.id);

/** The wizard's screen: the step strip, the current step, and Back and Next. */
export function OptimizeWizard() {
  const { project: projectId = "", step: param = "format" } = useParams();
  return <ProjectOptimizeWizard key={projectId} projectId={projectId} param={param} />;
}

function ProjectOptimizeWizard({ projectId, param }: { projectId: string; param: string }) {
  const [draft, setDraft] = useState(() => loadDraft(projectId));
  const update = (change: Partial<Draft>) => setDraft((d) => ({ ...d, ...change }));
  useEffect(() => {
    try {
      sessionStorage.setItem(draftKey(projectId), JSON.stringify(draft));
    } catch {
      // Without storage the draft still lives while this screen is open.
    }
  }, [projectId, draft]);
  const stepArea = useStepFocus(param);

  const step = (ORDER as readonly string[]).includes(param) ? (param as StepId) : null;
  // The first step not yet answered: later steps cannot be opened by address until it is.
  const firstOpen = ORDER.find((s) => !complete(s, draft)) ?? "scorecards";
  // Step 2 is where the fields are checked, so it stays open while they are ready but not yet checked.
  const reachable = (s: StepId) => ORDER.indexOf(s) <= ORDER.indexOf(firstOpen);
  if (step === null || !reachable(step)) {
    return <Navigate to={optimizeWizardHref(projectId, firstOpen)} replace />;
  }
  const at = ORDER.indexOf(step);
  const next = ORDER[at + 1];
  const back = ORDER[at - 1];
  const strip = STEPS.map((s) => ({ id: s.id, label: s.label, href: optimizeWizardHref(projectId, s.id) }));
  const done = ORDER.slice(0, ORDER.indexOf(firstOpen)).filter((s) => s !== step);

  return (
    <Page>
      <ScreenHeader
        trail={[{ label: "Improve", href: optimizeHref(projectId) }]}
        title="Optimize content"
        explain="Say what the content is made of and which scorecards judge it. We write candidates, score them, and improve on the best."
      />
      <StepStrip label="Optimize content steps" steps={strip} current={step} done={done} />
      <Panel padding="lg">
        <Stack gap="lg">
          {/* The step's own content, apart from Back and Next, so useStepFocus can tell where focus is. */}
          <div ref={stepArea}>
            {step === "format" && <FormatStep projectId={projectId} draft={draft} update={update} />}
            {step === "fields" && <FieldsStep projectId={projectId} draft={draft} update={update} />}
            {step === "goal" && <GoalStep draft={draft} update={update} />}
            {step === "scorecards" && <ScorecardsStep projectId={projectId} draft={draft} update={update} />}
          </div>
          <Inline justify="between">
            {back ? (
              <IconLink framed glyph="back" label="Back" href={optimizeWizardHref(projectId, back)} />
            ) : (
              <Link button="quiet" href={optimizeHref(projectId)}>
                Cancel
              </Link>
            )}
            {step === "fields" ? (
              <CheckedNext projectId={projectId} draft={draft} update={update} />
            ) : (
              next && <NextButton projectId={projectId} to={next} enabled={complete(step, draft)} />
            )}
          </Inline>
        </Stack>
      </Panel>
    </Page>
  );
}

function NextButton({ projectId, to, enabled }: { projectId: string; to: StepId; enabled: boolean }) {
  const navigate = useNavigate();
  return (
    <Button variant="pri" isDisabled={!enabled} onPress={() => void navigate(optimizeWizardHref(projectId, to))}>
      Next
    </Button>
  );
}

interface StepProps {
  draft: Draft;
  update: (change: Partial<Draft>) => void;
}

/** The format as the API takes it, from the rows as they are now. */
function formatOf(draft: Draft, fields: FormatField[]) {
  return { name: draft.format_name.trim(), description: draft.format_description.trim(), fields };
}

/**
 * Step 2's Next: has the server check the fields and key them, then goes on. Fields already checked and not
 * edited since (a ready-made format read and accepted) go straight on.
 */
function CheckedNext({ projectId, draft, update }: StepProps & { projectId: string }) {
  const navigate = useNavigate();
  // An optimization not yet named takes its format's name, so the next step opens with one less box to fill.
  const named = draft.name.trim() ? {} : { name: draft.format_name.trim() };
  const onward = (change: Partial<Draft> = {}) => {
    update({ ...named, ...change });
    void navigate(optimizeWizardHref(projectId, "goal"));
  };
  const check = useMutation({
    mutationFn: () => api.checkFormat(projectId, formatOf(draft, toFields(draft.rows ?? []))),
    // The rows take the keys too, so a field renamed later keeps the content already typed for it.
    onSuccess: (checked) => onward({ checked: checked.fields, rows: withKeys(draft.rows ?? [], checked.fields) }),
  });
  // What Next is waiting for, so a disabled button is never a puzzle: the content's name, then the first field
  // that cannot be used yet (each such field also says so on its own row).
  const needed = draft.format_name.trim() ? fieldsProblem(draft.rows ?? []) : "Say what this content is called.";
  return (
    <Stack gap="xs" align="end">
      {check.isError && <Text role="alert">{errorMessage(check.error)}</Text>}
      {needed && (
        <Text size="sm" role="status">
          Still needed: {needed.charAt(0).toLowerCase()}
          {needed.slice(1)}
        </Text>
      )}
      <Button
        variant="pri"
        isDisabled={!fieldsReady(draft)}
        isPending={check.isPending}
        onPress={() => (draft.checked ? onward() : check.mutate())}
      >
        Next
      </Button>
    </Stack>
  );
}

// ---------------------------------------------------------------------------- 1. What

// Offered last: most content is one of the ready-made formats, and a blank page is the hardest place to start.
const BLANK = {
  value: "blank",
  label: "Something else",
  description: "Build your own, one field at a time.",
};

function FormatStep({ projectId, draft, update }: StepProps & { projectId: string }) {
  const cache = useQueryClient();
  const templates = useQuery({
    queryKey: keys.formatTemplates(projectId),
    queryFn: () => api.formatTemplates(projectId),
  });
  const saved = useQuery({ queryKey: keys.formats(projectId), queryFn: () => api.formats(projectId) });
  // Removing the chosen saved format leaves nothing chosen, so the step asks again.
  const remove = useMutation({
    mutationFn: (id: string) => api.deleteFormat(projectId, id),
    onSuccess: () => {
      update({ source: null, rows: null, checked: null });
      return cache.invalidateQueries({ queryKey: keys.formats(projectId) });
    },
  });
  if (templates.isError) return <ErrorState error={templates.error} onRetry={() => void templates.refetch()} />;
  if (saved.isError) return <ErrorState error={saved.error} onRetry={() => void saved.refetch()} />;
  if (templates.isPending || saved.isPending) return <Loading label="Loading formats" />;
  const ready = templates.data;
  const mine = saved.data;

  // A new choice replaces the fields, and with them anything typed against the old ones.
  const choose = (source: string, name: string, description: string, note: string, fields: FormatField[] | null) =>
    update({
      source,
      format_name: name,
      format_description: description,
      limits_note: note,
      rows: fields ? toEditable(fields) : [blankField()],
      // Ready-made and saved fields already carry their keys, so they need no check unless they are edited.
      checked: fields,
      // The optimization is named after what it optimizes until the founder says otherwise.
      name: draft.name.trim() && draft.name !== draft.format_name ? draft.name : name,
      starting: {},
    });
  const pick = (source: string) => {
    if (source === draft.source) return;
    const template = ready.find((t) => `template:${t.id}` === source);
    const kept = mine.find((f) => `saved:${f.id}` === source);
    if (template) choose(source, template.name, template.description, template.limits_note, template.fields);
    else if (kept) choose(source, kept.name, kept.description, "", kept.fields);
    else choose("blank", "", "", "", null);
  };
  const chosenSaved = mine.find((f) => `saved:${f.id}` === draft.source);
  return (
    <Stack gap="lg">
      <RadioCards
        label="What do you want to optimize?"
        description="Pick the closest. You can change its fields in the next step."
        options={[
          ...ready.map((t) => ({ value: `template:${t.id}`, label: t.name, description: t.use })),
          ...mine.map((f) => ({
            value: `saved:${f.id}`,
            label: f.name,
            description: `Saved by your team · ${fieldCount(f.fields)}`,
          })),
          BLANK,
        ]}
        value={draft.source}
        onChange={pick}
        isRequired
      />
      {chosenSaved && (
        <Inline>
          <Button size="sm" isPending={remove.isPending} onPress={() => remove.mutate(chosenSaved.id)}>
            Remove {chosenSaved.name} from saved formats
          </Button>
          {remove.isError && <Text role="alert">{errorMessage(remove.error)}</Text>}
        </Inline>
      )}
    </Stack>
  );
}

// ---------------------------------------------------------------------------- 2. Fields

function FieldsStep({ projectId, draft, update }: StepProps & { projectId: string }) {
  const cache = useQueryClient();
  const rows = draft.rows ?? [];
  const save = useMutation({
    mutationFn: () => api.saveFormat(projectId, formatOf(draft, toFields(rows))),
    onSuccess: () => cache.invalidateQueries({ queryKey: keys.formats(projectId) }),
  });
  return (
    <Stack gap="lg">
      <Stack gap="xs">
        <Heading level={2}>Fields</Heading>
        <Text tone="muted">
          A field is one piece of your content, such as a headline or a price. The AI writes every field for each
          candidate, a new version of your content, and keeps to the limits set here.
          {draft.limits_note ? ` ${draft.limits_note}` : ""}
        </Text>
      </Stack>
      <TextField
        label="What is this content called?"
        description="Such as Hero, Pricing table or Welcome email."
        value={draft.format_name}
        onChange={(format_name) => update({ format_name })}
        maxLength={NAME_MAX}
        autoComplete="off"
        isRequired
      />
      {/* Any edit means the fields must be checked again before the founder's own version is typed against them. */}
      <FormatBuilder rows={rows} onChange={(edited) => update({ rows: edited, checked: null })} />
      <Inline>
        {/* A third action on the step, after adding a field and going on, so it is the quiet one. */}
        <Button
          variant="quiet"
          isDisabled={!fieldsReady(draft)}
          isPending={save.isPending}
          onPress={() => save.mutate()}
        >
          Save this format to use again
        </Button>
        {save.isSuccess && <Text role="status">Saved. It will be offered in step 1 next time.</Text>}
        {save.isError && <Text role="alert">{errorMessage(save.error)}</Text>}
      </Inline>
    </Stack>
  );
}

// ---------------------------------------------------------------------------- 3. Goal

function GoalStep({ draft, update }: StepProps) {
  const fields = draft.checked ?? [];
  return (
    <Stack>
      <Heading level={2}>Goal</Heading>
      <TextField
        label="Name this optimization"
        description="Such as Home page hero, spring launch."
        value={draft.name}
        onChange={(name) => update({ name })}
        maxLength={NAME_MAX}
        autoComplete="off"
        isRequired
        autoFocus
      />
      <TextArea
        label="What should it achieve?"
        description="Optional. Who it is for and what it must get across. The AI writes toward this; the scorecards decide the score."
        value={draft.goal}
        onChange={(goal) => update({ goal })}
        maxLength={GOAL_MAX}
        rows={3}
      />
      <Checkbox
        isSelected={draft.own}
        onChange={(own) => update({ own, starting: filledContent(fields, draft.starting) })}
        description="It is judged beside the candidates, so you can see whether the best one really beats it."
      >
        Score my current version too
      </Checkbox>
      {draft.own && (
        <Stack gap="sm">
          <Heading level={3}>Your current version</Heading>
          <ContentForm
            fields={fields}
            value={filledContent(fields, draft.starting)}
            onChange={(starting) => update({ starting })}
          />
        </Stack>
      )}
    </Stack>
  );
}

// ---------------------------------------------------------------------------- 4. Scorecards, price and start

const SIZES: readonly { value: OptimizationSize; label: string; description: string }[] = [
  { value: "quick", label: "Quick", description: "2 rounds of 4 candidates. A first look." },
  { value: "standard", label: "Standard", description: "3 rounds of 5 candidates. Right for most content." },
  { value: "thorough", label: "Thorough", description: "5 rounds of 6 candidates. For content that matters most." },
];

function ScorecardsStep({ projectId, draft, update }: StepProps & { projectId: string }) {
  const cards = useQuery({ queryKey: keys.scorecards(projectId), queryFn: () => api.scorecards(projectId) });
  if (cards.isPending) return <Loading label="Loading scorecards" />;
  if (cards.isError) return <ErrorState error={cards.error} onRetry={() => void cards.refetch()} />;
  const usable = cards.data.filter((c) => !c.archived);
  if (usable.length === 0) {
    return (
      <Empty
        title="Make a scorecard first"
        action={
          <Link button="pri" href={scorecardWizardHref(projectId)}>
            New scorecard
          </Link>
        }
      >
        A scorecard says what the content is judged on. Your draft here is kept.
      </Empty>
    );
  }
  // A card chosen earlier that has since been archived is dropped from the choice as it is shown.
  const here = new Set(usable.map((c) => c.scorecard_revision_id));
  const chosen = draft.scorecard_revision_ids.filter((id) => here.has(id));
  const tooMany = chosen.length > MOST_SCORECARDS;
  return (
    <Stack gap="lg">
      <ChoiceList
        label="Which scorecards judge the candidates?"
        description={`One is usual. With several, a candidate's score is their average. At most ${MOST_SCORECARDS}.`}
        rows={usable.map((c) => ({
          value: c.scorecard_revision_id,
          label: c.name,
          description: plural(c.criteria_count, "criterion"),
        }))}
        value={chosen}
        onChange={(scorecard_revision_ids) => update({ scorecard_revision_ids })}
        errorMessage={
          chosen.length === 0
            ? "Choose at least one scorecard."
            : tooMany
              ? `Choose at most ${MOST_SCORECARDS} scorecards.`
              : undefined
        }
      />
      <RadioCards
        label="How much work?"
        options={[...SIZES]}
        value={draft.size}
        onChange={(size) => update({ size: size as OptimizationSize })}
        isRequired
      />
      <Stack gap="sm">
        <Heading level={3}>{draft.format_name.trim()}: what will be written</Heading>
        <FormatOutline fields={draft.checked ?? []} />
      </Stack>
      {chosen.length > 0 && !tooMany && (
        // A changed choice is a different price: the quote shown belongs to the choice it was asked for.
        <PriceAndStart
          key={[...chosen, draft.size, draft.own].join("|")}
          projectId={projectId}
          draft={draft}
          scorecardIds={chosen}
        />
      )}
    </Stack>
  );
}

/**
 * The price, then the button that starts the optimization at that price. Asked for in two presses, like every paid
 * action (billing/QuotedAction.tsx): the founder sees the most it can cost before anything is held.
 */
function PriceAndStart({
  projectId,
  draft,
  scorecardIds,
}: {
  projectId: string;
  draft: Draft;
  scorecardIds: string[];
}) {
  const navigate = useNavigate();
  const cache = useQueryClient();
  const quote = useMutation({
    mutationFn: () =>
      api.quoteOptimization(projectId, {
        scorecard_revision_ids: scorecardIds,
        size: draft.size,
        has_starting: draft.own,
      }),
  });
  // The draft's request id makes a repeated press find the optimization the first one started.
  const start = useMutation({
    mutationFn: (quoteId: string) =>
      api.startOptimization(projectId, {
        request_id: draft.request_id,
        name: draft.name.trim(),
        goal: draft.goal.trim(),
        format: formatOf(draft, draft.checked ?? []),
        scorecard_revision_ids: scorecardIds,
        size: draft.size,
        starting: draft.own ? (filledContent(draft.checked ?? [], draft.starting) as Record<string, never>) : null,
        quote_id: quoteId,
      }),
    onSuccess: (started) => {
      forgetDraft(projectId);
      void cache.invalidateQueries({ queryKey: keys.optimizations(projectId) });
      void navigate(optimizationHref(projectId, started.id));
    },
    // A refused start has used the quote up or found it stale: the next press asks for a fresh one.
    onError: () => quote.reset(),
  });
  const terms = quote.data;
  const error = quote.error ?? start.error;
  if (!terms) {
    return (
      <Stack gap="sm">
        {error && <Text role="alert">{errorMessage(error)}</Text>}
        <Inline>
          <Button variant="pri" isPending={quote.isPending} onPress={() => quote.mutate()}>
            See the price
          </Button>
        </Inline>
      </Stack>
    );
  }
  const judged = `${plural(terms.candidates, "candidate")}${draft.own ? " and your version" : ""}`;
  return (
    <Stack gap="sm">
      <Text>
        Up to {plural(Number(terms.maximum_credits), "credit")}: {judged} over {plural(terms.rounds, "round")}, each
        judged with {plural(terms.scorecards, "scorecard")}, then the best judged once more to confirm the winner.
        Judging that is not done is not charged.
      </Text>
      {terms.shortfall_credits !== "0" ? (
        <Inline>
          <Text>{plural(Number(terms.shortfall_credits), "more credit")} needed.</Text>
          <Link href={`/w/${terms.workspace_id}/billing`} iconEnd="forward" aria-label="View workspace balance">
            Workspace balance
          </Link>
          <Button onPress={() => quote.mutate()}>Refresh price</Button>
        </Inline>
      ) : (
        <Inline>
          <Button variant="pri" isPending={start.isPending} onPress={() => start.mutate(terms.id)}>
            Start · up to {plural(Number(terms.maximum_credits), "credit")}
          </Button>
        </Inline>
      )}
    </Stack>
  );
}
