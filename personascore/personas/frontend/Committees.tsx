/** Manage which personas and research can inform scorecards through saved committees. */
import { useAddressParams } from "@/general/frontend/navigation/addresses";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type SyntheticEvent } from "react";
import { useNavigate, useSearchParams } from "react-router";
import { transientReadFailure, api, errorMessage, keys } from "@/general/frontend/backend_api/client";
import type { CommitteeOut } from "@/general/frontend/backend_api/types";
import { UiGlyph } from "@/general/frontend/ui/display/UiGlyph";
import { Button } from "@/general/frontend/ui/controls/Button";
import { Link } from "@/general/frontend/ui/controls/Link";
import { Form, Select, TextArea, TextField, type Option } from "@/general/frontend/ui/forms/fields";
import { FormActions } from "@/general/frontend/ui/forms/FormCard";
import { Stack } from "@/general/frontend/ui/layout/Layout";
import { Page } from "@/general/frontend/ui/layout/Page";
import { Panel } from "@/general/frontend/ui/layout/Panel";
import { RefreshNotice, Empty, ErrorState, Loading } from "@/general/frontend/ui/layout/States";
import { Text } from "@/general/frontend/ui/layout/Text";
import { ConfirmDialog } from "@/general/frontend/ui/overlays/ConfirmDialog";
import { ScreenHeader } from "@/general/frontend/ui/screen/ScreenHeader";
import { AUTHORING_WEIGHTS } from "./format";
import { afterCommitteeSaved, personasHref } from "./links";
import { PersonaFinder, type MissingPersona } from "./PersonaFinder";
import { referenceId, seatFor, usePersonaOptions, type PersonaOption } from "./PersonaOptions";

// The same limits the API has (store/committees.py), so a long paste is stopped here.
const NAME_MAX = 80;
const DESCRIPTION_MAX = 500;
const AUTHORING_WEIGHT_OPTIONS: Option[] = AUTHORING_WEIGHTS.map((label, weight) => ({ id: weight, label }));

/** A committee's editor, or the form for a new one: who is on it, and how much each counts in the group. */
export function CommitteeScreen() {
  const { project: projectId = "", committee: committeeId = "new" } = useAddressParams();
  const isNew = committeeId === "new";
  const { project: personas, options } = usePersonaOptions(projectId);
  const existing = useQuery({
    queryKey: keys.committee(projectId, committeeId),
    queryFn: () => api.committee(projectId, committeeId),
    enabled: !isNew,
  });

  const failed =
    (personas.isError && (!personas.data || !transientReadFailure(personas.error)) && personas.error) ||
    (existing.isError && (!existing.data || !transientReadFailure(existing.error)) && existing.error);
  if (failed) {
    return (
      <Page>
        {/* A committee that is gone will not come back on a retry: the way out is the list. */}
        <ErrorState
          title="This committee could not be loaded"
          error={failed}
          action={
            <Link href={personasHref(projectId)} icon="back">
              Back to personas
            </Link>
          }
        />
      </Page>
    );
  }
  // A new committee needs only the personas; an existing one waits for itself too.
  if (personas.isPending || (!isNew && existing.isPending)) {
    return (
      <Page>
        <Loading layout="detail" label="Loading the committee" />
      </Page>
    );
  }
  // Each project has its own new committee form, and each saved committee has its own editor.
  return (
    <>
      <CommitteeEditor
        key={`${projectId}/${committeeId}`}
        projectId={projectId}
        options={options}
        committee={existing.data ?? null}
      />
      {/* The finder reports its own sources; the committee itself is this screen's read. */}
      <RefreshNotice query={existing} />
    </>
  );
}

/** The editor's form. `committee` is null for a new one. */
function CommitteeEditor({
  projectId,
  options,
  committee,
}: {
  projectId: string;
  options: PersonaOption[];
  committee: CommitteeOut | null;
}) {
  const navigate = useNavigate();
  const cache = useQueryClient();
  // `return` names the flow to go back to with a new committee chosen (links.ts `afterCommitteeSaved`).
  const [params] = useSearchParams();
  const [name, setName] = useState(committee?.name ?? "");
  const [description, setDescription] = useState(committee?.description ?? "");
  const [members, setMembers] = useState(
    () =>
      committee?.members.map((m) => ({
        id: referenceId(m.persona_ref, m.persona_id),
        authoring_weight: m.authoring_weight,
      })) ?? [],
  );
  const [removing, setRemoving] = useState(false);
  // A withdrawn member stays among the chosen so it can be removed and replaced.
  const unavailable = new Set(
    committee?.members
      .filter((m) => !m.available && m.persona_ref?.kind === "shared")
      .map((m) => referenceId(m.persona_ref, m.persona_id)),
  );
  // Seated members neither list has: withdrawn, or shared while the directory cannot be read. The finder keeps
  // them in the chosen list by the name the committee saved.
  const missing: MissingPersona[] = (committee?.members ?? [])
    .map((m) => {
      const value = referenceId(m.persona_ref, m.persona_id);
      return { value, label: m.name, description: unavailable.has(value) ? "No longer shared" : undefined };
    })
    .filter((m) => !options.some((p) => p.value === m.value));
  // Changing membership keeps the existing weights and seeds only newly chosen members.
  const byId = new Map<string, { label: string; default_committee_weight: number }>([
    ...missing.map((m) => [m.value, { label: m.label, default_committee_weight: 2 }] as const),
    ...options.map((p) => [p.value, p] as const),
  ]);
  const choose = (ids: string[]) => {
    const seated = new Map(members.map((m) => [m.id, m.authoring_weight]));
    setMembers(
      ids.map((id) => ({ id, authoring_weight: seated.get(id) ?? byId.get(id)?.default_committee_weight ?? 2 })),
    );
  };
  const setAuthoringWeight = (id: string, authoring_weight: number) =>
    setMembers((all) => all.map((m) => (m.id === id ? { ...m, authoring_weight } : m)));

  // The form sends only references and seat weights, never the displayed persona data.
  const save = useMutation({
    mutationFn: () => {
      const body = {
        name: name.trim(),
        description: description.trim(),
        members: members.map((m) => seatFor(m.id, m.authoring_weight)),
      };
      return committee ? api.updateCommittee(projectId, committee.id, body) : api.createCommittee(projectId, body);
    },
    onSuccess: (saved) => {
      cache.setQueryData(keys.committee(projectId, saved.id), saved);
      // A card based on this committee shows its name and members, so the scorecards are stale too.
      void cache.invalidateQueries({ queryKey: keys.committees(projectId) });
      void cache.invalidateQueries({ queryKey: keys.scorecards(projectId) });
      void navigate(
        committee ? personasHref(projectId) : afterCommitteeSaved(projectId, saved.id, params.get("return")),
      );
    },
  });
  // What still stops a save, said once above the button.
  const problem = !name.trim()
    ? "Give the committee a name."
    : members.length === 0
      ? "Choose at least one persona."
      : members.some((m) => unavailable.has(m.id))
        ? "Remove or replace unavailable shared personas."
        : null;
  const submit = (e: SyntheticEvent) => {
    e.preventDefault();
    if (!problem && !save.isPending) save.mutate();
  };

  return (
    <Page>
      <ScreenHeader
        trail={[{ label: "Personas", href: personasHref(projectId) }]}
        title={committee?.name ?? "New committee"}
        label={committee ? "Committee" : undefined}
        explain="Set each member’s relative influence when this committee informs a scorecard draft."
      />
      <Form onSubmit={submit} aria-label={committee ? "Edit committee" : "New committee"}>
        <Stack gap="lg">
          <Panel>
            <Stack>
              <TextField
                label="Name"
                value={name}
                onChange={setName}
                placeholder="Procurement buying committee"
                isRequired
                maxLength={NAME_MAX}
                autoComplete="off"
              />
              <TextArea
                label="Whose judgment it stands for"
                description="Optional."
                value={description}
                onChange={setDescription}
                maxLength={DESCRIPTION_MAX}
                rows={2}
              />
            </Stack>
          </Panel>
          <Panel>
            <PersonaFinder
              projectId={projectId}
              label="Members"
              description="Authoring weight sets the priority of each member’s needs when drafting a scorecard."
              selection="multiple"
              personas={members.map((m) => m.id)}
              onChange={(choice) => choose(choice.personas)}
              chosenLabel="Chosen members"
              emptyChosen="No members yet."
              searchLabel="Add members"
              errorMessage={members.length === 0 ? "Choose at least one persona." : undefined}
              missing={missing}
              // A member's weight sits beside its name, so who is seated and at what weight read as one list.
              renderChosenControl={(id) => (
                <Select
                  label={`Authoring weight of ${byId.get(id)?.label ?? id}`}
                  labelHidden
                  options={AUTHORING_WEIGHT_OPTIONS}
                  value={members.find((m) => m.id === id)?.authoring_weight ?? 2}
                  onChange={(key) => setAuthoringWeight(id, Number(key))}
                />
              )}
              empty={
                <Empty
                  title="No personas available"
                  action={
                    <Link href={personasHref(projectId)} icon="plus">
                      Add a persona
                    </Link>
                  }
                >
                  Choose project or shared personas for this committee.
                </Empty>
              }
            />
          </Panel>
          {/* Why the save button is disabled, and then why a save was refused. */}
          {problem && <Text role="status">{problem}</Text>}
          {save.isError && (
            <p role="alert" className="form-error">
              {errorMessage(save.error)}
            </p>
          )}
          <FormActions>
            <Button variant="pri" type="submit" isDisabled={problem !== null} isPending={save.isPending}>
              {committee ? "Save changes" : "Create committee"}
            </Button>
            <Link button="sec" href={personasHref(projectId)}>
              Cancel
            </Link>
            {committee && (
              <Button variant="link" onPress={() => setRemoving(true)}>
                <UiGlyph name="trash" />
                Remove committee
              </Button>
            )}
          </FormActions>
        </Stack>
      </Form>
      {committee && removing && (
        <RemoveCommitteeDialog projectId={projectId} committee={committee} onClose={() => setRemoving(false)} />
      )}
    </Page>
  );
}

/** Asks before removing a committee, saying what it means for scorecards based on it and for past results. */
function RemoveCommitteeDialog({
  projectId,
  committee,
  onClose,
}: {
  projectId: string;
  committee: CommitteeOut;
  onClose: () => void;
}) {
  const navigate = useNavigate();
  const cache = useQueryClient();
  // The scorecards are marked stale either way: a card based on this committee now says it is gone.
  const remove = useMutation({
    mutationFn: () => api.deleteCommittee(projectId, committee.id),
    onSuccess: () => void navigate(personasHref(projectId)),
    onSettled: () => {
      void cache.invalidateQueries({ queryKey: keys.committees(projectId) });
      void cache.invalidateQueries({ queryKey: keys.scorecards(projectId) });
    },
  });
  return (
    <ConfirmDialog
      isOpen
      onOpenChange={(open) => {
        if (!open) onClose();
      }}
      title={`Remove ${committee.name}?`}
      confirmLabel="Remove committee"
      onConfirm={() => remove.mutate()}
      isPending={remove.isPending}
    >
      <p>Existing scorecards based on this committee can still score pages.</p>
      {remove.isError && (
        <p className="form-error" role="alert">
          {errorMessage(remove.error)}
        </p>
      )}
    </ConfirmDialog>
  );
}
