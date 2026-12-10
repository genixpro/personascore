/**
 * The wizard that starts an improvement (`/p/:project/improve/new/:step`, docs/design/improve.md). Its first step
 * asks who will make the new versions, and the steps after it follow from the answer.
 *
 * You revise: the team changes the page or document themselves and scores each change.
 * 1. Goal: what to call the improvement and what the change should achieve.
 * 2. Starting version: a finished score with one scorecard. Each later score of the same page with the same
 *    scorecard is a new version of it.
 *
 * AI writes: Persona Score writes new versions, scores them and improves on the best.
 * 1. What: a ready-made format (a hero, an ad, pricing, plain text), one the project saved, or a blank one.
 * 2. Fields: the format's fields as a list in the builder, already filled in for a ready-made one, so most founders
 *    only read this step and go on; a field's questions open one field at a time.
 * 3. Goal: what to call the improvement, what the content should achieve, and optionally the version in use today,
 *    which is then judged beside the new versions.
 * 4. Scorecards: the scorecards that judge, how much work to do, the price, and the button that starts it.
 *
 * The draft lives in session storage under the project, with the request id the server uses to start one AI
 * improvement from a repeated submission, so a reload keeps what was typed. The fields are checked by the server as
 * the founder leaves the Fields step (`checkFormat`): it gives each field the key its content is kept under, and the
 * founder's own version is typed against those keys.
 *
 * A score's page links here with `?starting=` (ScoreRunScreen's "Start an improvement"): that score starts out
 * chosen, and the team revises it.
 */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { Navigate, useNavigate, useParams, useSearchParams } from "react-router";
import { useAddressSelection } from "@/general/frontend/navigation/addresses";
import { api, errorMessage, keys } from "@/general/frontend/backend_api/client";
import type { FormatField, ImprovementMode, ImprovementSize, ScoreRunOut } from "@/general/frontend/backend_api/types";
import { IconLink } from "@/general/frontend/ui/controls/IconButton";
import { Button } from "@/general/frontend/ui/controls/Button";
import { Link } from "@/general/frontend/ui/controls/Link";
import { formatDateTime, plural } from "@/general/frontend/ui/display/format";
import { ChoiceList } from "@/general/frontend/ui/forms/ChoiceList";
import { RadioCards } from "@/general/frontend/ui/forms/RadioCards";
import { Checkbox, Select, TextArea, TextField } from "@/general/frontend/ui/forms/fields";
import { Inline, Stack } from "@/general/frontend/ui/layout/Layout";
import { Page } from "@/general/frontend/ui/layout/Page";
import { Panel } from "@/general/frontend/ui/layout/Panel";
import { Empty, ErrorState, Loading } from "@/general/frontend/ui/layout/States";
import { Heading, Text } from "@/general/frontend/ui/layout/Text";
import { ScreenHeader } from "@/general/frontend/ui/screen/ScreenHeader";
import { StepStrip } from "@/general/frontend/ui/screen/StepStrip";
import { useStepFocus } from "@/general/frontend/ui/screen/useStepFocus";
import { letterGrade, scoringInputLabel, wholeScore } from "@/scorecards/frontend/format";
import { scorecardWizardHref, scoringHref } from "@/scorecards/frontend/links";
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
import { improveHref, improveWizardHref, improvementHref } from "./links";

// The limits the API enforces (store/improvements.py, store/formats.py), repeated so a field stops at them.
const NAME_MAX = 120;
const GOAL_MAX = 2000;
const MOST_SCORECARDS = 3;

const WHO = { id: "who", label: "Who" } as const;
/** The steps of each kind, after the first that chooses between them. */
export const HUMAN_STEPS = [WHO, { id: "goal", label: "Goal" }, { id: "starting", label: "Starting version" }] as const;
export const AI_STEPS = [
  WHO,
  { id: "format", label: "What" },
  { id: "fields", label: "Fields" },
  { id: "goal", label: "Goal" },
  { id: "scorecards", label: "Scorecards" },
] as const;
type StepId = (typeof HUMAN_STEPS)[number]["id"] | (typeof AI_STEPS)[number]["id"];

/**
 * The steps the draft's kind has. Before a kind is chosen the strip shows You revise's, the shorter path, as the
 * persona wizard shows its usual path; choosing AI writes lengthens it.
 */
function stepsOf(draft: Draft): readonly { id: StepId; label: string }[] {
  return draft.mode === "ai" ? AI_STEPS : HUMAN_STEPS;
}

/** Everything the wizard has collected so far, as kept in session storage. */
export interface Draft {
  // Fixes an AI improvement on the server, so a repeated submission finds the one it already started.
  request_id: string;
  // Who makes the new versions; null until the first step is answered.
  mode: ImprovementMode | null;
  // You revise: the finished score the team starts from.
  starting_version_id: string;
  // AI writes: where the fields came from: "template:hero", "saved:fmt_1" or "blank". Null until chosen.
  source: string | null;
  format_name: string;
  format_description: string;
  // A ready-made format's sentence on where its limits come from.
  limits_note: string;
  rows: EditableField[] | null;
  // The fields as the server keyed them; null until the Fields step is passed, and again whenever one is edited.
  checked: FormatField[] | null;
  name: string;
  goal: string;
  // Whether the founder's current version is scored too, and that version by field key.
  own: boolean;
  starting: Content;
  scorecard_revision_ids: string[];
  size: ImprovementSize;
}

/** A fresh draft. */
export function freshDraft(): Draft {
  return {
    request_id: crypto.randomUUID(),
    mode: null,
    starting_version_id: "",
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
  return `improve-wizard/${projectId}`;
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
    // The improvement has started; a draft left behind only means the next wizard starts prefilled.
  }
}

/** Whether the fields can be sent for checking: every row is usable and the format has a name. */
function fieldsReady(draft: Draft): boolean {
  return draft.rows !== null && fieldsProblem(draft.rows) === null && draft.format_name.trim() !== "";
}

/** Whether a step's answers are complete enough to open the next. The last steps are never "complete". */
function complete(step: StepId, draft: Draft): boolean {
  switch (step) {
    case "who":
      return draft.mode !== null;
    case "format":
      return draft.source !== null && draft.rows !== null;
    case "fields":
      return fieldsReady(draft) && draft.checked !== null;
    case "goal":
      return draft.name.trim() !== "";
    case "starting":
    case "scorecards":
      return false;
  }
}

/** The wizard's screen: the step strip, the current step, and Back and Next. */
export function ImprovementWizard() {
  const { project: projectId = "", step: param = "who" } = useParams();
  return <ProjectImprovementWizard key={projectId} projectId={projectId} param={param} />;
}

function ProjectImprovementWizard({ projectId, param }: { projectId: string; param: string }) {
  const [params] = useSearchParams();
  const sent = useAddressSelection("starting", params.get("starting"));
  // A score sent here is a starting version the team revises; it replaces whatever the draft had chosen.
  const [draft, setDraft] = useState(() => {
    const saved = loadDraft(projectId);
    return sent ? { ...saved, mode: "human" as const, starting_version_id: sent } : saved;
  });
  // The address names the score by its readable segment until it is resolved to the run's id, so a change of the
  // resolved value is taken into the draft as it renders (React's "adjusting state when a prop changes").
  const [taken, setTaken] = useState(sent);
  if (sent !== taken) {
    setTaken(sent);
    if (sent) setDraft((d) => ({ ...d, mode: "human", starting_version_id: sent }));
  }
  const update = (change: Partial<Draft>) => setDraft((d) => ({ ...d, ...change }));
  useEffect(() => {
    try {
      sessionStorage.setItem(draftKey(projectId), JSON.stringify(draft));
    } catch {
      // Without storage the draft still lives while this screen is open.
    }
  }, [projectId, draft]);
  const stepArea = useStepFocus(param);

  const steps = stepsOf(draft);
  const order = steps.map((s) => s.id);
  const step = order.find((s) => s === param) ?? null;
  // The first step not yet answered: later steps cannot be opened by address until it is.
  const firstOpen = order.find((s) => !complete(s, draft)) ?? order.at(-1) ?? "who";
  // The Fields step is where the fields are checked, so it stays open while they are ready but not yet checked.
  const reachable = (s: StepId) => order.indexOf(s) <= order.indexOf(firstOpen);
  if (step === null || !reachable(step)) {
    return <Navigate to={improveWizardHref(projectId, firstOpen)} replace />;
  }
  const at = order.indexOf(step);
  const next = order[at + 1];
  const back = order[at - 1];
  const strip = steps.map((s) => ({ id: s.id, label: s.label, href: improveWizardHref(projectId, s.id) }));
  const done = order.slice(0, order.indexOf(firstOpen)).filter((s) => s !== step);
  const explain =
    draft.mode === "human"
      ? "You change the page and score each new version. We show whether a change made a real difference."
      : draft.mode === "ai"
        ? "Say what the content is made of and which scorecards judge it. AI writes new versions, scores them, and improves on the best."
        : "Make a page or a piece of content score better, and see whether each change really helped.";

  return (
    <Page>
      <ScreenHeader
        trail={[{ label: "Improve", href: improveHref(projectId) }]}
        title="Start an improvement"
        explain={explain}
      />
      <StepStrip label="Start an improvement steps" steps={strip} current={step} done={done} />
      <Panel padding="lg">
        <Stack gap="lg">
          {/* The step's own content, apart from Back and Next, so useStepFocus can tell where focus is. */}
          <div ref={stepArea}>
            {step === "who" && <WhoStep draft={draft} update={update} />}
            {step === "format" && <FormatStep projectId={projectId} draft={draft} update={update} />}
            {step === "fields" && <FieldsStep projectId={projectId} draft={draft} update={update} />}
            {step === "goal" && <GoalStep draft={draft} update={update} />}
            {step === "starting" && <StartingStep projectId={projectId} draft={draft} update={update} />}
            {step === "scorecards" && <ScorecardsStep projectId={projectId} draft={draft} update={update} />}
          </div>
          <Inline justify="between">
            {back ? (
              <IconLink framed glyph="back" label="Back" href={improveWizardHref(projectId, back)} />
            ) : (
              <Link button="quiet" href={improveHref(projectId)}>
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
    <Button variant="pri" isDisabled={!enabled} onPress={() => void navigate(improveWizardHref(projectId, to))}>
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
 * The Fields step's Next: has the server check the fields and key them, then goes on. Fields already checked and
 * not edited since (a ready-made format read and accepted) go straight on.
 */
function CheckedNext({ projectId, draft, update }: StepProps & { projectId: string }) {
  const navigate = useNavigate();
  // An improvement not yet named takes its format's name, so the next step opens with one less box to fill.
  const named = draft.name.trim() ? {} : { name: draft.format_name.trim() };
  const onward = (change: Partial<Draft> = {}) => {
    update({ ...named, ...change });
    void navigate(improveWizardHref(projectId, "goal"));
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

// ---------------------------------------------------------------------------- Who

const KINDS = [
  {
    value: "human",
    label: "You revise",
    description:
      "You change the page or document yourself and score each new version. We tell you whether the change made a real difference.",
  },
  {
    value: "ai",
    label: "AI writes",
    description:
      "Describe the content and choose the scorecards. AI writes new versions, scores each one, and improves on the best over a few rounds.",
  },
];

function WhoStep({ draft, update }: StepProps) {
  return (
    <RadioCards
      label="Who will make the new versions?"
      description="Either way, every version is scored with the same scorecards, so you can see which is best."
      options={KINDS}
      value={draft.mode}
      onChange={(mode) => update({ mode: mode as ImprovementMode })}
      isRequired
    />
  );
}

// ---------------------------------------------------------------------------- AI writes: 1. What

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
      // The improvement is named after what it improves until the founder says otherwise.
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
        label="What do you want to improve?"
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

// ---------------------------------------------------------------------------- AI writes: 2. Fields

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
          A field is one piece of your content, such as a headline or a price. The AI writes every field for each new
          version of your content, and keeps to the limits set here.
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
        {save.isSuccess && <Text role="status">Saved. It will be offered under What next time.</Text>}
        {save.isError && <Text role="alert">{errorMessage(save.error)}</Text>}
      </Inline>
    </Stack>
  );
}

// ---------------------------------------------------------------------------- Goal, for both kinds

function GoalStep({ draft, update }: StepProps) {
  const fields = draft.checked ?? [];
  const ai = draft.mode === "ai";
  return (
    <Stack>
      <Heading level={2}>Goal</Heading>
      <TextField
        label="Name this improvement"
        description={ai ? "Such as Home page hero, spring launch." : "Such as Make pricing clear to procurement."}
        value={draft.name}
        onChange={(name) => update({ name })}
        maxLength={NAME_MAX}
        autoComplete="off"
        isRequired
        autoFocus
      />
      <TextArea
        label="What should it achieve?"
        description={
          ai
            ? "Optional. Who it is for and what it must get across. The AI writes toward this; the scorecards decide the score."
            : "Optional. Who it is for and what the change must get across, so the team remembers why it was made."
        }
        value={draft.goal}
        onChange={(goal) => update({ goal })}
        maxLength={GOAL_MAX}
        rows={3}
      />
      {ai && (
        <Checkbox
          isSelected={draft.own}
          onChange={(own) => update({ own, starting: filledContent(fields, draft.starting) })}
          description="It is judged beside the new versions, so you can see whether the best one really beats it."
        >
          Score my current version too
        </Checkbox>
      )}
      {ai && draft.own && (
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

// ---------------------------------------------------------------------------- You revise: Starting version

/** A finished score with one scorecard can start an improvement: later scores of its page are compared with it. */
export function startable(run: ScoreRunOut): boolean {
  const summaries = run.evaluation_summaries;
  return summaries.length === 1 && summaries[0].score !== null && run.job.state === "done";
}

/** A score as the choice shows it: page, date, and how it did, so the founder can pick without opening it. */
function scoreOption(run: ScoreRunOut) {
  const card = run.evaluation_summaries[0];
  const score = card?.score ?? null;
  const grade = score === null ? "" : ` · ${wholeScore(score)}, ${letterGrade(score, run.passing_score)}`;
  return {
    id: run.id,
    label: `${scoringInputLabel(run.scoring_input)} · ${card?.name ?? "Scorecard"} · ${formatDateTime(run.created_at)}${grade}`,
  };
}

function StartingStep({ projectId, draft, update }: StepProps & { projectId: string }) {
  const navigate = useNavigate();
  const cache = useQueryClient();
  const runs = useQuery({ queryKey: keys.scoreRuns(projectId), queryFn: () => api.scoreRuns(projectId) });
  // Started, the draft is let go and the new improvement opens, where its next version is scored.
  const start = useMutation({
    mutationFn: () =>
      api.startImprovement(projectId, {
        name: draft.name.trim(),
        goal: draft.goal.trim(),
        starting_version_id: draft.starting_version_id,
      }),
    onSuccess: (started) => {
      forgetDraft(projectId);
      void cache.invalidateQueries({ queryKey: keys.improvements(projectId) });
      void navigate(improvementHref(projectId, started.url_segment ?? started.id));
    },
  });
  // Only finished scores with one scorecard are offered: a panel run has no single score to improve on.
  if (runs.isPending) return <Loading label="Loading your scores" />;
  if (runs.isError) return <ErrorState error={runs.error} onRetry={() => void runs.refetch()} />;
  const usable = runs.data.filter(startable);
  if (usable.length === 0) {
    return (
      <Empty
        title="Score the page first"
        action={
          <Link button="pri" href={scoringHref(projectId)}>
            Score a page
          </Link>
        }
      >
        The starting version is a finished score with one scorecard. Score the page you want to improve; your draft here
        is kept.
      </Empty>
    );
  }
  // A score chosen earlier that is no longer offered leaves nothing chosen, so the step asks again.
  const chosen = usable.some((run) => run.id === draft.starting_version_id) ? draft.starting_version_id : "";
  return (
    <Stack gap="lg">
      <Stack gap="xs">
        <Heading level={2}>Starting version</Heading>
        <Text tone="muted">
          Choose the score of the page as it is now. After you change the page, score it again with the same scorecard:
          each new score is a new version, compared with this one.
        </Text>
      </Stack>
      <Select
        label="Starting version"
        placeholder="Choose a finished score"
        value={chosen}
        options={usable.map(scoreOption)}
        onChange={(value) => update({ starting_version_id: String(value) })}
      />
      {start.isError && <Text role="alert">{errorMessage(start.error)}</Text>}
      <Inline>
        <Button variant="pri" isDisabled={!chosen} isPending={start.isPending} onPress={() => start.mutate()}>
          Start the improvement
        </Button>
      </Inline>
    </Stack>
  );
}

// ---------------------------------------------------------------------------- AI writes: 4. Scorecards, price and start

const SIZES: readonly { value: ImprovementSize; label: string; description: string }[] = [
  { value: "quick", label: "Quick", description: "2 rounds of 4 versions. A first look." },
  { value: "standard", label: "Standard", description: "3 rounds of 5 versions. Right for most content." },
  { value: "thorough", label: "Thorough", description: "5 rounds of 6 versions. For content that matters most." },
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
        label="Which scorecards judge the new versions?"
        description={`One is usual. With several, a version's score is their average. At most ${MOST_SCORECARDS}.`}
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
        onChange={(size) => update({ size: size as ImprovementSize })}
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
 * The price, then the button that starts the improvement at that price. Asked for in two presses, like every paid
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
      api.quoteAiImprovement(projectId, {
        scorecard_revision_ids: scorecardIds,
        size: draft.size,
        has_starting: draft.own,
      }),
  });
  // The draft's request id makes a repeated press find the improvement the first one started.
  const start = useMutation({
    mutationFn: (quoteId: string) =>
      api.startAiImprovement(projectId, {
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
      void cache.invalidateQueries({ queryKey: keys.improvements(projectId) });
      void navigate(improvementHref(projectId, started.url_segment ?? started.id));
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
  const judged = `${plural(terms.versions, "new version")}${draft.own ? " and your version" : ""}`;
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
