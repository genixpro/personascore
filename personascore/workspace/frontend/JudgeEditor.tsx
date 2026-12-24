/**
 * Building or editing a Judge (`/w/:workspace/judges/:judge/:step`, docs/design/v1.md): one question per step over
 * one panel table. The table never changes shape; the column being decided is tinted and gets its controls, and the
 * other columns show their answers as links to their own steps. A new Judge starts from Standard's panel, so every
 * step already has an answer and they can be taken in any order.
 *
 * The draft lives while the editor is open. The server prices each change, and a Judge can only be saved at the
 * price of exactly what is on screen.
 */
import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useRef, useState, type ReactNode } from "react";
import { Navigate, useNavigate } from "react-router";
import { api, errorMessage } from "@/general/frontend/backend_api/client";
import type { JudgeConfiguration, JudgeLibrary, JudgeModel, JudgeView } from "@/general/frontend/backend_api/types";
import { useAddressParams, useAddressSegment } from "@/general/frontend/navigation/addresses";
import { Button } from "@/general/frontend/ui/controls/Button";
import { IconButton, IconLink } from "@/general/frontend/ui/controls/IconButton";
import { Link } from "@/general/frontend/ui/controls/Link";
import { Segmented, ToggleButton } from "@/general/frontend/ui/controls/ToggleButton";
import {
  effortWord,
  EffortMeter,
  ModelFace,
  modelName,
  ScoreBlocks,
  sortEfforts,
  WeightBar,
} from "@/general/frontend/ui/display/ModelFace";
import { plural } from "@/general/frontend/ui/display/format";
import { Form, TextField } from "@/general/frontend/ui/forms/fields";
import { FormActions } from "@/general/frontend/ui/forms/FormCard";
import { Stepper } from "@/general/frontend/ui/forms/Stepper";
import { Columns, Spacer, Stack } from "@/general/frontend/ui/layout/Layout";
import { Page } from "@/general/frontend/ui/layout/Page";
import { Panel } from "@/general/frontend/ui/layout/Panel";
import { ErrorState, Loading } from "@/general/frontend/ui/layout/States";
import { Text } from "@/general/frontend/ui/layout/Text";
import { ConfirmDialog } from "@/general/frontend/ui/overlays/ConfirmDialog";
import { ScreenHeader } from "@/general/frontend/ui/screen/ScreenHeader";
import { StepStrip } from "@/general/frontend/ui/screen/StepStrip";
import { useStepFocus } from "@/general/frontend/ui/screen/useStepFocus";
import { CardPrice, creditWord, isBuiltIn, judgesQuery } from "./JudgeParts";
import { judgeHref, judgesHref } from "./links";

const STEPS = [
  {
    id: "models",
    label: "Models",
    question: "Which models are on the panel?",
    hint: "Mix providers so one model's bias carries less weight.",
  },
  {
    id: "thinking",
    label: "Thinking",
    question: "How hard should each model think?",
    hint: "More thinking uses more tokens, so it costs more.",
  },
  {
    id: "scores",
    label: "Scores",
    question: "How many times should each model score?",
    hint: "Each score is a full, separate grading. All of them are averaged.",
  },
  {
    id: "requests",
    label: "Requests",
    question: "How many criteria go in one request?",
    hint: "One keeps each criterion separate. Grouping costs less.",
  },
  { id: "name", label: "Name", question: "Name this Judge", hint: "You'll pick it by name when you score a page." },
] as const;
type StepId = (typeof STEPS)[number]["id"];

// The limits the API enforces (judge_routes.py), and the most criteria the editor offers in one request.
const MAX_MODELS = 10;
const MAX_SCORES = 20;
const MAX_CRITERIA = 10;
/** The size of card the Requests step draws. */
const SAMPLE_CARD = [1, 2, 3, 4, 5];

type Effort = JudgeModel["effort"];
/** A row of the panel. Its key stays with it, so focus does too when another row is removed. */
type Row = JudgeModel & { key: string };

const withKey = (entry: JudgeModel): Row => ({ ...entry, key: crypto.randomUUID() });

export function JudgeEditorScreen() {
  const { workspace = "", judge = "", step = "models" } = useAddressParams();
  const query = useQuery(judgesQuery(workspace));
  // The library is usually cached from the page the owner came from.
  if (query.data)
    return <OpenedJudge key={`${workspace}/${judge}`} {...{ workspace, judge, step }} library={query.data} />;
  return (
    <Page>
      {query.isError ? (
        <ErrorState title="Judges could not be loaded" error={query.error} onRetry={() => void query.refetch()} />
      ) : (
        <Loading layout="list" label="Loading the Judge" />
      )}
    </Page>
  );
}

interface EditorProps {
  workspace: string;
  judge: string;
  step: string;
  library: JudgeLibrary;
}

/** Holds the Judge as it was when the editor opened, so a refresh behind it changes neither the draft nor its revision. */
function OpenedJudge({ judge, step, library, workspace }: EditorProps) {
  const segment = useAddressSegment("workspace", workspace);
  const [item] = useState(() => {
    if (!library.owner) return null;
    return judge === "new" ? newJudge(library) : library.judges.find((j) => j.id === judge && !isBuiltIn(j));
  });
  if (!item) return <Navigate to={judgesHref(segment)} replace />;
  // An address with no such step opens the first one.
  const at = STEPS.findIndex((s) => s.id === step);
  if (at < 0) return <Navigate to={judgeHref(segment, judge, "models")} replace />;
  return <Editor workspace={workspace} segment={segment} item={item} at={at} levels={library.models} />;
}

/**
 * A complete starting point: Standard's panel, or the first model where this deployment offers none of Standard's.
 * Null when there is no model to choose.
 */
function newJudge(library: JudgeLibrary): JudgeView | null {
  const standard = library.judges[0];
  const models = standard.config.models.filter((entry) => library.models[entry.model]?.includes(entry.effort));
  const offered = Object.entries(library.models);
  if (!offered.length) return null;
  if (!models.length) models.push(addition(...offered[0]));
  return { ...standard, id: "", name: "", revision: 1, config: { ...standard.config, models } };
}

/** A model as it joins the panel: medium thinking where it has it, and one score. */
function addition(model: string, levels: string[]): JudgeModel {
  return { model, effort: (levels.includes("medium") ? "medium" : levels[0]) as Effort, repeats: 1 };
}

function Editor({
  // `segment` is the workspace in links; `workspace` is its id for requests.
  workspace,
  segment,
  item,
  at,
  levels,
}: {
  workspace: string;
  segment: string;
  item: JudgeView;
  at: number;
  levels: JudgeLibrary["models"];
}) {
  const navigate = useNavigate();
  const client = useQueryClient();
  // The draft, kept apart from the saved Judge, which archiving sends back unchanged.
  const [name, setName] = useState(item.name);
  const [rows, setRows] = useState(() => item.config.models.map(withKey));
  const [criteria, setCriteria] = useState(item.config.criteria_per_call);
  const [confirmArchive, setConfirmArchive] = useState(false);
  // The address says which step is open; the parent has checked it.
  const step = STEPS[at];
  const area = useStepFocus(step.id);

  const config: JudgeConfiguration = {
    models: rows.map(({ model, effort, repeats }) => ({ model, effort, repeats })),
    criteria_per_call: criteria,
  };
  // The last price stays on screen while the next is worked out, but only a current one can be saved against.
  const estimate = useQuery({
    queryKey: ["judge-estimate", workspace, config],
    queryFn: () => api.estimateJudge(workspace, config),
    placeholderData: keepPreviousData,
    retry: false,
  });
  const priced = estimate.isSuccess && !estimate.isPlaceholderData;

  const submit = useMutation({
    // Archiving sends the Judge as it was saved, so it works from a half-finished draft.
    mutationFn: (archived: boolean) =>
      api.saveJudge(
        workspace,
        {
          name: archived ? item.name : name.trim(),
          config: archived ? item.config : config,
          revision: item.revision ?? 1,
          archived,
        },
        item.id || undefined,
      ),
    // The editor holds the Judge it opened, so the refreshed library cannot close it before it has navigated.
    onSuccess: async () => {
      // Refresh before returning, so the library shows what was just saved.
      await client.invalidateQueries({ queryKey: judgesQuery(workspace).queryKey });
      void navigate(judgesHref(segment));
    },
  });
  // A save needs a name and the price of exactly this configuration.
  const canSave = name.trim() !== "" && priced && !submit.isPending;
  const save = () => {
    if (canSave) submit.mutate(false);
  };
  const error = estimate.error ?? (confirmArchive ? null : submit.error);

  const href = (id: StepId) => judgeHref(segment, item.id || "new", id);
  const last = at === STEPS.length - 1;
  // Every step of a saved Judge is answered. A new one's are ticked as they are passed.
  const done = STEPS.filter((s, i) => (s.id === "name" ? name.trim() !== "" : item.id !== "" || i < at));

  return (
    <Page>
      <ScreenHeader
        trail={[{ label: "Judges", href: judgesHref(segment) }]}
        label={item.name || "New Judge"}
        title={step.id === "name" && item.id ? "Rename this Judge" : step.question}
        explain={step.hint}
      />
      <StepStrip
        label="Judge steps"
        steps={STEPS.map(({ id, label }) => ({ id, label, href: href(id) }))}
        current={step.id}
        done={done.map((s) => s.id)}
        anyOrder
      />
      {/* The panel keeps its place from step to step, with the price beside it (under it on a narrow window). */}
      <Columns layout="rail" collapse="lg">
        <div ref={area}>
          <PanelTable
            {...{ step: step.id, rows, setRows, criteria, setCriteria, levels, href }}
            costs={estimate.data?.models ?? []}
            nameField={
              <Form
                onSubmit={(event) => {
                  event.preventDefault();
                  save();
                }}
              >
                <TextField label="Judge name" value={name} maxLength={100} onChange={setName} />
              </Form>
            }
          />
        </div>
        <Summary rows={rows} credits={estimate.data?.credits_per_scorecard} />
      </Columns>
      {error && <Text role="alert">{errorMessage(error)}</Text>}
      {/* A saved Judge can be saved from any step, so there Next steps back from being the main action. */}
      <FormActions>
        {at > 0 && <IconLink framed glyph="back" label="Back" href={href(STEPS[at - 1].id)} />}
        {!last && (
          <Button variant={item.id ? "sec" : "pri"} onPress={() => void navigate(href(STEPS[at + 1].id))}>
            Next
          </Button>
        )}
        {(last || item.id) && (
          <Button variant="pri" isDisabled={!canSave} onPress={save}>
            Save Judge
          </Button>
        )}
        {item.id && (
          <>
            <Spacer />
            <Button
              variant="quiet"
              isDisabled={submit.isPending}
              onPress={() => {
                submit.reset();
                setConfirmArchive(true);
              }}
            >
              Archive
            </Button>
          </>
        )}
      </FormActions>
      {/* Archiving cannot be undone here, so it is confirmed by name. */}
      <ConfirmDialog
        isOpen={confirmArchive}
        onOpenChange={(open) => {
          setConfirmArchive(open);
          if (!open) submit.reset();
        }}
        title={`Archive ${item.name}?`}
        confirmLabel="Archive Judge"
        isPending={submit.isPending}
        onConfirm={() => submit.mutate(true)}
      >
        <Text as="p">This Judge will be removed from the choices for new runs. Existing results keep their Judge.</Text>
        {submit.error && <Text role="alert">{errorMessage(submit.error)}</Text>}
      </ConfirmDialog>
    </Page>
  );
}

/** What to call each row in a control's label. A model on the panel twice is numbered, so its rows are told apart. */
function rowNames(rows: Row[]): string[] {
  // Numbered only when needed, so most labels are the plain name.
  return rows.map(({ model }, i) => {
    const same = rows.filter((r) => r.model === model);
    return same.length === 1 ? modelName(model) : `${modelName(model)} ${same.indexOf(rows[i]) + 1}`;
  });
}

interface PanelTableProps {
  step: StepId;
  rows: Row[];
  setRows: (rows: Row[]) => void;
  criteria: number;
  setCriteria: (criteria: number) => void;
  levels: JudgeLibrary["models"];
  /** Each row's credits, in order; the last ones known while new ones are worked out. */
  costs: string[];
  href: (step: StepId) => string;
  nameField: ReactNode;
}

/** The panel being built: a row per model, then how its criteria are sent. Only the step's own column has controls. */
function PanelTable({ step, rows, setRows, criteria, setCriteria, levels, costs, href, nameField }: PanelTableProps) {
  const names = rowNames(rows);
  // Where focus goes when a removed row takes its button with it.
  const adding = useRef<HTMLDivElement>(null);
  const on = (id: StepId) => (step === id ? "" : undefined);
  const change = (key: string, entry: Partial<JudgeModel>) =>
    setRows(rows.map((row) => (row.key === key ? { ...row, ...entry } : row)));

  return (
    <Panel padding="none" className="judge-table" data-step={step}>
      {step === "name" && (
        <div className="judge-band" data-active="">
          {nameField}
        </div>
      )}
      {/* The headings are for the eye: every cell below says in its own words what it holds. */}
      <div className="judge-row judge-head" aria-hidden="true">
        <span data-active={on("models")}>Model</span>
        <span data-active={on("thinking")}>Thinking</span>
        <span data-active={on("scores")}>Scores</span>
        <span>Credits</span>
      </div>
      <ul className="judge-rows" aria-label="Panel">
        {rows.map((row, i) => (
          <li key={row.key} className="judge-row" aria-label={names[i]}>
            <div className="judge-model" data-active={on("models")}>
              <ModelFace model={row.model} effort={row.effort} size="lg" />
              <span className="judge-model-name">
                <Text weight="semibold">{modelName(row.model)}</Text>
                <Text size="xs" tone="faint">
                  {row.model}
                </Text>
              </span>
              {step === "models" && (
                <IconButton
                  glyph="close"
                  label={`Remove ${names[i]}`}
                  isDisabled={rows.length === 1}
                  onPress={() => {
                    setRows(rows.filter((r) => r.key !== row.key));
                    // The button goes with its row; the buttons that add one are the nearest thing to do next.
                    adding.current?.querySelector("button")?.focus();
                  }}
                />
              )}
            </div>
            {/* Its thinking level: the choice on its own step, and the answer everywhere else. */}
            <div data-active={on("thinking")}>
              {step !== "thinking" ? (
                <Link
                  className="judge-answer"
                  href={href("thinking")}
                  aria-label={`Change thinking for ${names[i]}, ${effortWord(row.effort)}`}
                >
                  <EffortMeter effort={row.effort} />
                </Link>
              ) : levels[row.model] ? (
                <Segmented
                  aria-label={`Thinking for ${names[i]}`}
                  className="judge-levels"
                  value={row.effort}
                  onChange={(effort) => change(row.key, { effort: effort as Effort })}
                >
                  {sortEfforts(levels[row.model]).map((level) => (
                    <ToggleButton key={level} id={level} aria-label={effortWord(level)}>
                      <EffortMeter effort={level} stacked />
                    </ToggleButton>
                  ))}
                </Segmented>
              ) : (
                <Text size="sm" tone="muted">
                  No longer offered
                </Text>
              )}
            </div>
            {/* How many scores it gives, with a block for each. */}
            <div className="judge-scores" data-active={on("scores")}>
              {step === "scores" ? (
                <>
                  <Stepper
                    label={`Scores from ${names[i]}`}
                    value={row.repeats}
                    min={1}
                    max={MAX_SCORES}
                    onChange={(repeats) => change(row.key, { repeats })}
                  />
                  <ScoreBlocks model={row.model} count={row.repeats} />
                </>
              ) : (
                <Link
                  className="judge-answer"
                  href={href("scores")}
                  aria-label={`Change scores for ${names[i]}, ${plural(row.repeats, "score")}`}
                >
                  <ScoreBlocks model={row.model} count={row.repeats} />
                </Link>
              )}
            </div>
            <div className="judge-cost">
              {/* Costs come back in the panel's order; until they match its length they belong to another panel. */}
              <span>{costs.length === rows.length ? costs[i] : "–"}</span>
              <span className="judge-cost-unit">{creditWord(costs[i] ?? "")}</span>
            </div>
          </li>
        ))}
      </ul>
      {/* Any model on offer can join, including one already on the panel at another thinking level. */}
      {step === "models" && (
        <div ref={adding} role="group" aria-label="Add a model" className="judge-band judge-adds" data-active="">
          {Object.entries(levels).map(([model, offered]) => {
            const entry = addition(model, offered);
            return (
              <Button
                key={model}
                aria-label={`Add ${modelName(model)}`}
                isDisabled={rows.length >= MAX_MODELS}
                onPress={() => setRows([...rows, withKey(entry)])}
              >
                <ModelFace model={model} effort={entry.effort} size="sm" />
                {modelName(model)}
                <span aria-hidden="true">+</span>
              </Button>
            );
          })}
        </div>
      )}
      {/* Requests belong to the whole Judge rather than to a model, so they have a row of their own. */}
      <div className="judge-band judge-requests" data-active={on("requests")}>
        <Text weight="semibold">Criteria per request</Text>
        {step === "requests" ? (
          <>
            <Stepper
              label="Criteria per request"
              value={criteria}
              min={1}
              max={Math.max(MAX_CRITERIA, criteria)}
              onChange={setCriteria}
            />
            <Requests criteria={criteria} />
          </>
        ) : (
          <Link className="judge-answer" href={href("requests")}>
            <span className="visually-hidden">Change criteria per request, {criteria}</span>
            <Requests criteria={criteria} />
          </Link>
        )}
        <Text size="sm" tone="muted">
          {plural(Math.ceil(SAMPLE_CARD.length / criteria), "request")} per score on a {SAMPLE_CARD.length}-criterion
          card
        </Text>
      </div>
    </Panel>
  );
}

/** A five-criterion card's numbers, boxed by the request each one travels in. */
function Requests({ criteria }: { criteria: number }) {
  const groups = SAMPLE_CARD.filter((n) => (n - 1) % criteria === 0).map((n) =>
    SAMPLE_CARD.slice(n - 1, n - 1 + criteria),
  );
  return (
    <span className="judge-groups" aria-hidden="true">
      {groups.map((group) => (
        <span key={group[0]} className="judge-group">
          {group.map((n) => (
            <span key={n}>{n}</span>
          ))}
        </span>
      ))}
    </span>
  );
}

/** What the choices add up to: the price, and how much each model counts in the average. */
function Summary({ rows, credits }: { rows: Row[]; credits: string | undefined }) {
  // Every score counts the same, so a model's weight is its share of them.
  const total = rows.reduce((sum, row) => sum + row.repeats, 0);
  return (
    <Panel as="aside" aria-label="Summary">
      <Stack gap="md">
        {/* Announced as it changes, since the control that changed it is elsewhere. */}
        <div role="status">
          {credits === undefined ? <Text tone="muted">–</Text> : <CardPrice credits={credits} large />}
        </div>
        <Stack gap="xs">
          <Text size="sm" weight="semibold" tone="muted">
            Weight in the average
          </Text>
          <WeightBar parts={rows.map(({ key, model, repeats }) => ({ key, model, weight: repeats }))} />
          <ul className="judge-shares" aria-label="Weight in the average">
            {rows.map((row) => (
              <li key={row.key}>
                <ModelFace model={row.model} effort={row.effort} size="sm" />
                <Text size="sm">{modelName(row.model)}</Text>
                <Text size="sm" weight="semibold">
                  {Math.round((row.repeats / total) * 100)}%
                </Text>
              </li>
            ))}
          </ul>
        </Stack>
        <Text size="sm">{plural(total, "score")}, one average</Text>
      </Stack>
    </Panel>
  );
}
