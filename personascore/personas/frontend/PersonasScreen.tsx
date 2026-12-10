/**
 * The project's Personas screen, with one collection for project personas, committees and shared personas.
 *
 * Adding starts from the dashed item that leads the collection (the kit's AddTile), not from header buttons, and
 * one item serves both kinds: the wizard's first step asks whether it is a persona or a committee (user decision,
 * 2026-12-10). The cards use the grid's narrow cell, about a third smaller than before, by the same decision.
 */
import { useAddressSegment, useAddressParams } from "@/general/frontend/navigation/addresses";
import { IconButton } from "@/general/frontend/ui/controls/IconButton";
import { characterLabel } from "@/general/frontend/ui/display/Chips";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type ReactNode } from "react";
import { transientReadFailure, api, errorMessage, keys } from "@/general/frontend/backend_api/client";
import { useProjectEvents } from "@/general/frontend/backend_api/live";
import type { CommitteeOut, DirectoryEntry, PersonaOut } from "@/general/frontend/backend_api/types";
import { Grid, Inline, Stack } from "@/general/frontend/ui/layout/Layout";
import { Rows } from "@/general/frontend/ui/layout/Panel";
import { AddTile } from "@/general/frontend/ui/controls/AddTile";
import { Button } from "@/general/frontend/ui/controls/Button";
import { Link } from "@/general/frontend/ui/controls/Link";
import { useStoredView, ViewSwitch, type CollectionView } from "@/general/frontend/ui/controls/ViewSwitch";
import { StatusMark } from "@/general/frontend/ui/display/Chips";
import { UiGlyph } from "@/general/frontend/ui/display/UiGlyph";
import { isActive } from "@/general/frontend/ui/display/JobProgress";
import { Page } from "@/general/frontend/ui/layout/Page";
import { Panel } from "@/general/frontend/ui/layout/Panel";
import { Empty, ErrorState, Loading } from "@/general/frontend/ui/layout/States";
import { Heading, Text } from "@/general/frontend/ui/layout/Text";
import { ConfirmDialog } from "@/general/frontend/ui/overlays/ConfirmDialog";
import { ScreenHeader } from "@/general/frontend/ui/screen/ScreenHeader";
import { publisherLine, researchStatus, roleLabel, authoringWeightLabel } from "./format";
import { PersonaCharacterRequest } from "./PersonaCharacterRequest";
import { committeeHref, directoryHref, directoryReviewHref, newPersonaHref, personaHref } from "./links";
import { PersonaFace } from "./PersonaFace";
import {
  isFiltering,
  LibraryToolbar,
  matchesCommittee,
  matchesPersona,
  NO_FILTERS,
  type LibraryFilters,
} from "./PersonaLibrary";
import { referenceId } from "./PersonaOptions";
import "./PersonasScreen.css";

/** Where the browser remembers Grid or List for this screen; unchanged, so a founder's earlier choice still holds. */
const VIEW_KEY = "personascore-personas-view";

/** The one way to add to the collection; the wizard it opens asks which of the two it is. */
const ADD_LABEL = "Add persona or committee";

/** A single collection keyed by item type, since each type has its own destination and actions. */
type Entry =
  | { type: "project"; item: PersonaOut }
  | { type: "committee"; item: CommitteeOut }
  | { type: "shared"; item: DirectoryEntry };

/** The project roster, its committees and shared personas, with project favorites first. */
export function PersonasScreen() {
  // The route always has `:project`; the default only satisfies the type, and an empty id would be refused by the API.
  const { project: projectId = "" } = useAddressParams();
  // A persona added or removed elsewhere (another tab, a teammate) arrives over the project's event stream.
  const projectSegment = useAddressSegment("project", projectId);
  const live = useProjectEvents(projectId);
  const query = useQuery({
    queryKey: keys.personas(projectId),
    queryFn: () => api.personas(projectId),
    // While the stream is not working, ask instead: every few seconds while a persona is being researched, so its
    // status keeps moving, and now and then otherwise, so the list does not go quietly out of date.
    refetchInterval: (q) => {
      if (live) return false;
      return q.state.data?.some((p) =>
        [p.research_job, p.character_job].some((job) => Boolean(job && isActive(job.state))),
      )
        ? 3000
        : 30_000;
    },
  });
  // Only for the browser tab's title; the same query the overview and the sidebar use, so it is usually cached.
  // Its failure is not shown here: the list below reports a project that cannot be reached.
  const project = useQuery({ queryKey: keys.project(projectId), queryFn: () => api.project(projectId) });

  const [filters, setFilters] = useState<LibraryFilters>(NO_FILTERS);
  const [view, setView] = useStoredView(VIEW_KEY);
  const [removing, setRemoving] = useState<PersonaOut | null>(null);
  const [favoriteError, setFavoriteError] = useState<string | null>(null);

  // Load project personas even on the other filters, for committee roles and shared copies.
  const showProject = filters.show === "all" || filters.show === "project";
  const showCommittees = filters.show === "all" || filters.show === "committee";
  const showShared = filters.show === "all" || filters.show === "shared";
  const committees = useQuery({
    queryKey: keys.committees(projectId),
    queryFn: () => api.committees(projectId),
    enabled: showCommittees,
  });
  const directory = useQuery({ queryKey: ["directory"], queryFn: api.directory, enabled: showShared });
  // Each source can be temporarily offline. A definitive refusal also hides its cached rows,
  // including the role and copy information used to offer actions on the other sources.
  const roster = query.error && !transientReadFailure(query.error) ? undefined : query.data;
  const listings = directory.error && !transientReadFailure(directory.error) ? undefined : directory.data;
  const groups = committees.error && !transientReadFailure(committees.error) ? undefined : committees.data;
  const projectRoles = new Map(roster?.map((persona) => [persona.id, persona.buying_role]));
  const entries: Entry[] = [
    ...(showProject
      ? (roster ?? []).filter((p) => matchesPersona(filters, p)).map((item) => ({ type: "project" as const, item }))
      : []),
    ...(showCommittees
      ? (groups ?? [])
          .filter((c) => matchesCommittee(filters, c, projectRoles))
          .map((item) => ({ type: "committee" as const, item }))
      : []),
    ...(showShared
      ? (listings?.entries ?? [])
          .filter((p) => matchesPersona(filters, p))
          .map((item) => ({ type: "shared" as const, item }))
      : []),
  ];
  const isFavorite = (entry: Entry) => entry.type === "project" && entry.item.favorited;
  entries.sort(
    (a, b) =>
      Number(isFavorite(b)) - Number(isFavorite(a)) ||
      a.item.name.localeCompare(b.item.name, undefined, { sensitivity: "base" }),
  );

  // Keep successful results visible when another source is slow or unavailable.
  const sources = [
    { label: "Personas", query, visible: showProject || (showCommittees && Boolean(filters.role)) || showShared },
    { label: "Committees", query: committees, visible: showCommittees },
    { label: "Shared personas", query: directory, visible: showShared },
  ].filter((source) => source.visible);
  const pending = sources.some((source) => source.query.isPending);
  const errors = sources.filter((source) => source.query.isError);

  return (
    <Page>
      <ScreenHeader
        title="Personas"
        explain="Manage who judges your product and find shared personas to use."
        context={project.data?.name}
        view={<ViewSwitch view={view} onChange={setView} />}
        secondary={
          // Only a directory reviewer has the queue, and only while shared personas are in view.
          showShared &&
          listings?.reviewer && (
            <Link button="sec" href={directoryReviewHref(projectId)}>
              Review listings
            </Link>
          )
        }
      />

      <LibraryToolbar filters={filters} onChange={setFilters} />

      {favoriteError && (
        <ErrorState compact title="Could not update favorite">
          {favoriteError}
        </ErrorState>
      )}

      {entries.length > 0 && (
        <LibraryCollection view={view}>
          <AddTile view={view} href={newPersonaHref(projectId)}>
            {ADD_LABEL}
          </AddTile>
          {entries.map((entry) => renderEntry(entry))}
        </LibraryCollection>
      )}
      {pending && (
        <Loading
          label="Loading the collection"
          cover
          min="xs"
          layout={entries.length ? undefined : view}
          compact={entries.length > 0}
        />
      )}
      {errors.map((source) => (
        <ErrorState
          key={source.label}
          title={
            source.query.data && transientReadFailure(source.query.error)
              ? `${source.label} could not be refreshed`
              : `${source.label} could not be loaded`
          }
          error={source.query.error}
          onRetry={() => void source.query.refetch()}
          compact={entries.length > 0}
        />
      ))}
      {!entries.length && !pending && !errors.length && (
        <Empty
          title={isFiltering(filters) ? "No matches" : emptyTitle(filters.show)}
          // With nothing listed there is no collection for the dashed item to lead, so the empty state offers it.
          action={
            !isFiltering(filters) && (
              <Link button="pri" href={newPersonaHref(projectId)}>
                {ADD_LABEL}
              </Link>
            )
          }
        />
      )}

      {/* Mounted per question, so each dialog starts without the last one's error. */}
      {removing && (
        <RemovePersonaDialog
          key={removing.id}
          projectId={projectId}
          persona={removing}
          onClose={() => setRemoving(null)}
        />
      )}
    </Page>
  );

  /** Keep the entry-specific details and actions within the shared card or row frame. */
  function renderEntry(entry: Entry) {
    const { item } = entry;
    if (entry.type === "committee") {
      const committee = entry.item;
      return (
        <LibraryItem
          key={`committee-${item.id}`}
          view={view}
          label={
            view === "grid"
              ? `Committee · ${committee.members.length} ${committee.members.length === 1 ? "member" : "members"}`
              : "Committee"
          }
          href={committeeHref(projectSegment, committee.url_segment ?? committee.id)}
          title={committee.name}
          visual={<CommitteePortraits committee={committee} view={view} />}
        >
          {view === "list" && (
            <>
              {committee.description && (
                <Text size="sm" tone="muted">
                  {committee.description}
                </Text>
              )}
              {committee.members.length === 0 && (
                <Text size="sm" tone="muted">
                  No members
                </Text>
              )}
              <Stack gap="2xs">
                {committee.members.map((member) => (
                  <Inline key={referenceId(member.persona_ref, member.persona_id)} gap="sm">
                    <Text size="sm">{characterLabel(member.name, member.character)}</Text>
                    <Text tone="muted" size="sm">{`Authoring weight ${member.authoring_weight}`}</Text>
                  </Inline>
                ))}
              </Stack>
            </>
          )}
        </LibraryItem>
      );
    }

    // Both kinds of persona use the same portrait and character-name treatment.
    const persona = entry.item;
    const size = view === "grid" ? "cover" : "thumb";
    const title = persona.name;
    const firstName = persona.character?.first_name;
    if (entry.type === "shared") {
      return (
        <LibraryItem
          key={`shared-${item.id}`}
          view={view}
          label={firstName ? `${firstName} · Shared persona` : "Shared persona"}
          href={directoryHref(entry.item.id, projectId)}
          title={title}
          visual={<PersonaFace subject={entry.item} size={size} />}
        >
          {view === "list" && (
            <>
              <Text size="sm" weight="semibold">
                {entry.item.segment}
              </Text>
              <Text size="sm">{roleLabel(entry.item.buying_role)}</Text>
              <Text size="sm" tone="muted">
                {publisherLine(entry.item)}
              </Text>
            </>
          )}
        </LibraryItem>
      );
    }

    const owned = entry.item;
    return (
      <LibraryItem
        key={`project-${item.id}`}
        view={view}
        label={firstName ? `${firstName} · Project persona` : "Project persona"}
        href={personaHref(projectSegment, owned.url_segment ?? owned.id)}
        title={title}
        visual={<PersonaFace subject={owned} size={size} />}
        action={<FavoriteButton projectId={projectId} persona={owned} reportError={setFavoriteError} />}
        foot={
          view === "list" && (
            <>
              <ResearchStatus persona={owned} />
              <IconButton
                glyph="trash"
                label={`Remove ${characterLabel(owned.name, owned.character)}`}
                onPress={() => setRemoving(owned)}
              />
            </>
          )
        }
      >
        {view === "list" ? (
          <>
            <Text size="sm" weight="semibold">
              {owned.segment || "Where they work · Not set"}
            </Text>
            <Text size="sm">
              {roleLabel(owned.buying_role)} · Default committee weight{" "}
              {authoringWeightLabel(owned.default_committee_weight)}
            </Text>
            <PersonaCharacterRequest persona={owned} />
            {owned.copied_from_listing_id && (
              <Text size="sm" tone="muted">
                From the shared personas
              </Text>
            )}
          </>
        ) : (
          <PersonaCharacterRequest persona={owned} />
        )}
      </LibraryItem>
    );
  }
}

/** One empty state for the active collection. */
function emptyTitle(show: LibraryFilters["show"]): string {
  return {
    all: "No personas or committees yet",
    project: "No personas yet",
    committee: "No committees yet",
    shared: "No shared personas yet",
  }[show];
}

/** A single semantic list across every entry type in either layout. */
function LibraryCollection({ view, children }: { view: CollectionView; children: ReactNode }) {
  return view === "grid" ? (
    <Grid as="ul" min="xs" aria-label="Personas" data-view={view} className="persona-grid">
      {children}
    </Grid>
  ) : (
    <Panel padding="none">
      <Rows as="ul" aria-label="Personas" data-view={view}>
        {children}
      </Rows>
    </Panel>
  );
}

/** The content carried by one entry in either view. */
interface LibraryItemProps {
  view: CollectionView;
  label: string;
  href: string;
  title: string;
  visual: ReactNode;
  children: ReactNode;
  foot?: ReactNode;
  action?: ReactNode;
}

/** The title link contains identity, while actions are reachable independently. */
function LibraryItem({ view, label, href, title, visual, children, foot, action }: LibraryItemProps) {
  const type = (
    <Text size="sm" tone="muted">
      {label}
    </Text>
  );
  if (view === "list") {
    return (
      <li className="persona-row">
        {visual}
        <Stack gap="2xs" className="persona-row-text">
          <Link href={href}>
            <Text weight="semibold">{title}</Text>
          </Link>
          {type}
          {children}
        </Stack>
        {foot}
        {action}
      </li>
    );
  }
  return (
    <Panel as="li" padding="none" lift className="persona-card">
      <Link href={href} className="persona-card-head">
        {visual}
        <span className="persona-card-title">
          <Heading level={2} size="md">
            {title}
          </Heading>
          {type}
        </span>
      </Link>
      {children}
      {action}
    </Panel>
  );
}

/** Save the desired state and move the entry once the project accepts it. */
function FavoriteButton({
  projectId,
  persona,
  reportError,
}: {
  projectId: string;
  persona: PersonaOut;
  reportError: (message: string | null) => void;
}) {
  const queryClient = useQueryClient();
  const queryKey = keys.personas(projectId);
  const favorite = useMutation({
    mutationFn: (favorited: boolean) => api.setPersonaFavorite(projectId, persona.id, favorited),
    onSuccess: (_, favorited) => {
      // Keep research progress from the latest roster read while moving this persona.
      queryClient.setQueryData<PersonaOut[]>(queryKey, (roster) =>
        roster?.map((item) => (item.id === persona.id ? { ...item, favorited } : item)),
      );
    },
    onError: (error) => reportError(errorMessage(error)),
    onSettled: () => void queryClient.invalidateQueries({ queryKey }),
  });
  return (
    <Button
      className="persona-favorite"
      aria-label={`Favorite ${characterLabel(persona.name, persona.character)}`}
      aria-pressed={persona.favorited}
      isPending={favorite.isPending}
      onPress={() => {
        reportError(null);
        favorite.mutate(!persona.favorited);
      }}
    >
      <UiGlyph name="heart" />
    </Button>
  );
}

/** Show up to four portraits in a cover, with names and weights available in List. */
function CommitteePortraits({ committee, view }: { committee: CommitteeOut; view: CollectionView }) {
  const first = committee.members[0] ?? { name: committee.name, character: null };
  if (view === "list")
    return (
      <PersonaFace
        subject={{ ...first, persona_color: "persona_color" in first ? (first.persona_color ?? undefined) : undefined }}
        size="thumb"
      />
    );
  if (!committee.members.length)
    return (
      <PersonaFace
        subject={{ ...first, persona_color: "persona_color" in first ? (first.persona_color ?? undefined) : undefined }}
        size="cover"
      />
    );
  return (
    <div className="committee-portraits" aria-hidden="true">
      {committee.members.slice(0, 4).map((member) => (
        <PersonaFace
          key={referenceId(member.persona_ref, member.persona_id)}
          subject={{ ...member, persona_color: member.persona_color ?? undefined }}
          size="cover"
        />
      ))}
    </div>
  );
}

/** Where a persona's research stands, as a word with its glyph: not researched, under way, done on a date, or failed. */
function ResearchStatus({ persona }: { persona: PersonaOut }) {
  const status = researchStatus(persona);
  return <StatusMark tone={status.tone}>{status.label}</StatusMark>;
}

/**
 * Asks before removing a persona, saying what is kept: the scores they already gave stay in past runs. A failed
 * removal is reported inside the dialog, which stays open so the reason can be read.
 */
function RemovePersonaDialog({
  projectId,
  persona,
  onClose,
}: {
  projectId: string;
  persona: PersonaOut;
  onClose: () => void;
}) {
  const queryClient = useQueryClient();
  const remove = useMutation({
    mutationFn: () => api.deletePersona(projectId, persona.id),
    onSuccess: () => {
      // Take the card out at once; the refetch below then confirms the list.
      queryClient.setQueryData<PersonaOut[]>(keys.personas(projectId), (list) =>
        list?.filter((p) => p.id !== persona.id),
      );
      onClose();
    },
    // Asked again after a failure too: "not found" means someone else removed it, and the list should show that.
    onSettled: () => void queryClient.invalidateQueries({ queryKey: keys.personas(projectId) }),
  });

  return (
    <ConfirmDialog
      isOpen
      onOpenChange={(open) => {
        if (!open) onClose();
      }}
      title={`Remove ${characterLabel(persona.name, persona.character)}?`}
      confirmLabel="Remove persona"
      onConfirm={() => remove.mutate()}
      isPending={remove.isPending}
    >
      <p>They will take no part in future scoring runs. The scores they have already given are kept in past runs.</p>
      {remove.isError && (
        <p className="form-error" role="alert">
          {errorMessage(remove.error)}
        </p>
      )}
    </ConfirmDialog>
  );
}
