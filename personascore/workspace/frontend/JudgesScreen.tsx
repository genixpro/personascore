import { useQuery, useMutation } from "@tanstack/react-query";
import { useState } from "react";
import { api, errorMessage } from "@/general/frontend/backend_api/client";
import type { JudgeConfiguration, JudgeLibrary, JudgeModel, JudgeView } from "@/general/frontend/backend_api/types";
import { useAddressParams } from "@/general/frontend/navigation/addresses";
import { Button } from "@/general/frontend/ui/controls/Button";
import { IconButton } from "@/general/frontend/ui/controls/IconButton";
import { TextField, Select } from "@/general/frontend/ui/forms/fields";
import { Page } from "@/general/frontend/ui/layout/Page";
import { Inline, Stack } from "@/general/frontend/ui/layout/Layout";
import { Panel } from "@/general/frontend/ui/layout/Panel";
import { Heading, Text } from "@/general/frontend/ui/layout/Text";
import { ErrorState, Loading } from "@/general/frontend/ui/layout/States";
import { ConfirmDialog } from "@/general/frontend/ui/overlays/ConfirmDialog";
import { ScreenHeader } from "@/general/frontend/ui/screen/ScreenHeader";

export function JudgesScreen() {
  const { workspace = "" } = useAddressParams();
  return <Library key={workspace} workspace={workspace} />;
}

function Library({ workspace }: { workspace: string }) {
  const query = useQuery({ queryKey: ["workspace", workspace, "judges"], queryFn: () => api.judges(workspace) });
  const [editing, setEditing] = useState<JudgeView | null>(null);
  // The server resolves the catalog and editing rights in this workspace.
  const library = query.data;
  return (
    <Page>
      <ScreenHeader title="Judges" explain="Choose the models and samples that grade a scorecard." />
      {/* Keep the header visible while the workspace library loads or an edit is in progress. */}
      {query.isError ? (
        <ErrorState title="Judges could not be loaded" error={query.error} onRetry={() => void query.refetch()} />
      ) : !library ? (
        <Loading layout="list" label="Loading Judges" />
      ) : editing ? (
        <Editor
          workspace={workspace}
          library={library}
          item={editing}
          close={() => setEditing(null)}
          saved={async () => {
            // Refresh before returning to the library so the just-saved revision is selectable.
            await query.refetch();
            setEditing(null);
          }}
        />
      ) : (
        <Stack>
          <Panel padding="lg">
            <Inline justify="between">
              {library.owner && (
                <Button
                  variant="pri"
                  isDisabled={!Object.keys(library.models).length}
                  onPress={() => setEditing(newJudge(library))}
                >
                  Create Judge
                </Button>
              )}
              <Text tone="muted">
                {library.version.startsWith("benchmark/")
                  ? `Benchmark measured ${library.version.split("/")[1]}`
                  : `Prices effective ${library.version}`}
              </Text>
            </Inline>
          </Panel>
          {/* The pinned model order also determines the order of samples in the score report. */}
          {library.judges.map((item) => (
            <Panel key={item.id} padding="lg">
              <Stack>
                <Heading level={2}>{item.name}</Heading>
                <Text>
                  {item.credits_per_scorecard === null
                    ? "Pricing unavailable"
                    : `${item.credits_per_scorecard} ${item.credits_per_scorecard === "1" ? "credit" : "credits"} per completed card`}
                </Text>
                <Text>{item.config.models.map((m) => `${m.model} · ${m.effort} · ${m.repeats}×`).join(" / ")}</Text>
                <Text>
                  {item.config.criteria_per_call} {item.config.criteria_per_call === 1 ? "criterion" : "criteria"} per
                  request
                </Text>
                {library.owner && item.id !== "standard" && item.id !== "premium" && (
                  <Inline>
                    <IconButton glyph="edit" label={`Edit ${item.name}`} onPress={() => setEditing(item)} />
                  </Inline>
                )}
              </Stack>
            </Panel>
          ))}
        </Stack>
      )}
    </Page>
  );
}

function newJudge(library: JudgeLibrary): JudgeView {
  const standard = library.judges[0];
  const models = standard.config.models.filter((entry) => library.models[entry.model]?.includes(entry.effort));
  // Deployments can enable custom models that are absent from the Standard panel.
  if (!models.length) {
    const [model, efforts] = Object.entries(library.models)[0];
    models.push({ model, effort: efforts[0] as JudgeModel["effort"], repeats: 1 });
  }
  return { ...standard, id: "", name: "", config: { ...standard.config, models } };
}

// An edit retains the revision that was visible when the owner opened the form.
function Editor({
  workspace,
  library,
  item,
  close,
  saved,
}: {
  workspace: string;
  library: JudgeLibrary;
  item: JudgeView;
  close: () => void;
  saved: () => Promise<void>;
}) {
  // Keep edits separate from the saved Judge, which the archive action sends with its original revision.
  const [name, setName] = useState(item.name);
  const [config, setConfig] = useState<JudgeConfiguration>(item.config);
  const [confirmArchive, setConfirmArchive] = useState(false);
  // Stable row keys keep focus on the same model when another entry is removed.
  const [rowIds, setRowIds] = useState(() => item.config.models.map(() => crypto.randomUUID()));
  const modelNames = Object.keys(library.models);
  const preview = useQuery({
    queryKey: ["judge-preview", workspace, config],
    queryFn: () => api.previewJudge(workspace, config),
    retry: false,
  });
  // Use the server price for this precise configuration before allowing a save.
  const submit = useMutation({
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
    onSuccess: saved,
  });
  const editorError = preview.error ?? (confirmArchive ? null : submit.error);
  const choices = (values: string[]) => values.map((value) => ({ id: value, label: value }));
  const numbers = (n: number) => Array.from({ length: n }, (_, i) => ({ id: i + 1, label: String(i + 1) }));
  function change(index: number, entry: JudgeModel) {
    setConfig({ ...config, models: config.models.map((m, i) => (i === index ? entry : m)) });
  }
  return (
    <Panel padding="lg">
      <Stack>
        <Heading level={2}>{item.id ? "Edit Judge" : "Create Judge"}</Heading>
        <TextField label="Judge name" value={name} maxLength={100} onChange={setName} />
        {/* Each model offers the reasoning levels measured for that provider. */}
        {config.models.map((entry, index) => (
          <Stack key={rowIds[index]}>
            <Heading level={3}>Model {index + 1}</Heading>
            <Select
              label="Grading model"
              value={entry.model}
              options={choices(modelNames)}
              onChange={(v) => {
                // Keep the current reasoning level when the new model supports it.
                const model = String(v);
                const efforts = library.models[model];
                change(index, {
                  ...entry,
                  model,
                  effort: (efforts.includes(entry.effort) ? entry.effort : efforts[0]) as JudgeModel["effort"],
                });
              }}
            />
            <Inline>
              <Select
                label="Reasoning"
                value={entry.effort}
                options={choices(library.models[entry.model] ?? [])}
                onChange={(v) => change(index, { ...entry, effort: v as JudgeModel["effort"] })}
              />
              <Select
                label="Repeats"
                value={entry.repeats}
                options={numbers(20)}
                onChange={(v) => change(index, { ...entry, repeats: Number(v) })}
              />
              {config.models.length > 1 && (
                <Button
                  onPress={() => {
                    setRowIds(rowIds.filter((_, i) => i !== index));
                    setConfig({ ...config, models: config.models.filter((_, i) => i !== index) });
                  }}
                >
                  Remove model {index + 1}
                </Button>
              )}
            </Inline>
          </Stack>
        ))}
        {/* Start a new model row with one sample so it never inherits the first model's repeat count. */}
        <Inline>
          <Button
            isDisabled={config.models.length >= 10}
            onPress={() => {
              setRowIds([...rowIds, crypto.randomUUID()]);
              setConfig({ ...config, models: [...config.models, { ...config.models[0], repeats: 1 }] });
            }}
          >
            Add model
          </Button>
        </Inline>
        <Select
          label="Criteria per request"
          value={config.criteria_per_call}
          options={numbers(10)}
          onChange={(v) => setConfig({ ...config, criteria_per_call: Number(v) })}
        />
        {preview.data !== undefined && (
          <Text role="status">
            {preview.data} {preview.data === "1" ? "credit" : "credits"} per completed card
          </Text>
        )}
        {editorError && <Text role="alert">{errorMessage(editorError)}</Text>}
        <Inline>
          <Button
            variant="pri"
            isDisabled={!name.trim() || preview.data === undefined || submit.isPending}
            onPress={() => submit.mutate(false)}
          >
            Save Judge
          </Button>
          <Button onPress={close}>Cancel</Button>
          {item.id && (
            <Button
              isDisabled={submit.isPending}
              onPress={() => {
                submit.reset();
                setConfirmArchive(true);
              }}
            >
              Archive Judge
            </Button>
          )}
        </Inline>
      </Stack>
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
    </Panel>
  );
}
