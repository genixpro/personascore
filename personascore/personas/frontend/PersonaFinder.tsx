/**
 * The persona finder (docs/design/v1.md): the one way to choose personas, shared by a committee's members and a
 * scorecard's source. The project's personas, the shared directory and, when asked for, the saved committees are one
 * list in the kit's Finder, with a switch between where they are from and a buying-role filter.
 *
 * Each source is read on its own, so the directory being out of reach leaves the project's personas choosable and
 * says what could not be loaded. A shared persona the project has copied is offered once, as the project's copy.
 */
import { useQuery } from "@tanstack/react-query";
import { useState, type ReactNode } from "react";
import type { Key } from "react-aria-components";
import { api, keys, transientReadFailure } from "@/general/frontend/backend_api/client";
import type { BuyingRole, CommitteeOut, DirectoryEntry, PersonaOut } from "@/general/frontend/backend_api/types";
import { Link } from "@/general/frontend/ui/controls/Link";
import { Segmented, ToggleButton } from "@/general/frontend/ui/controls/ToggleButton";
import { plural } from "@/general/frontend/ui/display/format";
import { Finder, type FinderItem } from "@/general/frontend/ui/forms/Finder";
import { Select } from "@/general/frontend/ui/forms/fields";
import { Inline, Stack } from "@/general/frontend/ui/layout/Layout";
import { ErrorState, Loading, RefreshNotice } from "@/general/frontend/ui/layout/States";
import { Text } from "@/general/frontend/ui/layout/Text";
import { publisherLine, researchStatus, ROLES, roleLabel, roleWithMeaning } from "./format";
import { committeeHref, directoryHref, personaHref, personasHref } from "./links";
import { PersonaFace } from "./PersonaFace";
import { usePersonaOptions } from "./PersonaOptions";

/** What is chosen: personas by their picker keys (PersonaOptions.ts), or one saved committee. */
export interface PersonaChoice {
  personas: string[];
  committee: string | null;
}

/** A chosen persona neither list has: a withdrawn listing, or a shared one while the directory cannot be read. */
export interface MissingPersona {
  value: string;
  label: string;
  /** Why it is not among the matches, when that is known ("No longer shared"). */
  description?: string;
}

export interface PersonaFinderProps {
  projectId: string;
  /** The finder's visible label: "Members". */
  label: ReactNode;
  description?: ReactNode;
  /** One persona or committee, or several personas. */
  selection: "single" | "multiple";
  /** The chosen personas' picker keys. */
  personas: string[];
  /** The chosen committee. Passing it at all, even as null, offers the project's saved committees. */
  committee?: string | null;
  onChange: (choice: PersonaChoice) => void;
  chosenLabel: string;
  emptyChosen: string;
  searchLabel: string;
  errorMessage?: string;
  /** Chosen personas the lists do not have, listed only among the chosen so they can be removed. */
  missing?: MissingPersona[];
  /** The screen's control for one chosen persona, by its picker key (a member's authoring weight). */
  renderChosenControl?: (value: string) => ReactNode;
  /** Shown in place of the finder when there is nothing at all to choose from. */
  empty: ReactNode;
  /** Where a new committee is made, when committees are offered and the screen can come back from making one. */
  newCommitteeHref?: string;
}

type Origin = "project" | "shared" | "committee";
type Show = Origin | "all";

/** One row and what the filters and the order need to know about it. */
interface Found {
  item: FinderItem;
  origin: Origin;
  roles: (BuyingRole | null | undefined)[];
  favorite: boolean;
}

const NO_ONE: MissingPersona[] = [];
// A committee's key in the list, kept apart from persona keys so the two can never be confused.
const COMMITTEE = "committee:";
const SHOWN: { id: Show; label: string }[] = [
  { id: "all", label: "All" },
  { id: "project", label: "Project personas" },
  { id: "committee", label: "Committees" },
  { id: "shared", label: "Shared" },
];
// The order a visit starts in: the project's own before the directory, as on the Personas screen.
const ORDER: Record<Origin, number> = { project: 0, committee: 1, shared: 2 };

/** What a row opens to: who they are, the facts that tell similar rows apart, and the way to the full page. */
function Details({ about, facts, href }: { about: string; facts: string; href: string }) {
  return (
    <Stack gap="2xs">
      {about && (
        <Text as="p" size="sm">
          {about}
        </Text>
      )}
      <Text as="p" size="sm" tone="muted">
        {facts}
      </Text>
      <Inline>
        {/* A new tab, so the form being filled in keeps what was typed. The glyph shows that; the name says it. */}
        <Link href={href} target="_blank" rel="noopener" iconEnd="external" aria-label="Open full profile in a new tab">
          Full profile
        </Link>
      </Inline>
    </Stack>
  );
}

/** A buying role in words, or nothing for a record that has none. */
function roleNote(role: BuyingRole | null | undefined): string | undefined {
  return role ? roleLabel(role) : undefined;
}

function projectRow(projectId: string, p: PersonaOut): Found {
  return {
    origin: "project",
    roles: [p.buying_role],
    favorite: p.favorited,
    item: {
      value: p.id,
      label: p.name,
      description: ["Project persona", p.segment].filter(Boolean).join(" · "),
      leading: <PersonaFace subject={p} size="thumb" />,
      note: roleNote(p.buying_role),
      keywords: [p.character?.first_name, p.segment, p.description, roleNote(p.buying_role)].join(" "),
      details: (
        <Details
          about={p.description}
          facts={[p.buying_role && roleWithMeaning(p.buying_role), researchStatus(p).label].filter(Boolean).join(" · ")}
          href={personaHref(projectId, p.url_segment ?? p.id)}
        />
      ),
    },
  };
}

function sharedRow(projectId: string, p: DirectoryEntry): Found {
  return {
    origin: "shared",
    roles: [p.buying_role],
    favorite: false,
    item: {
      value: p.id,
      label: p.name,
      description: ["Shared persona", p.segment].filter(Boolean).join(" · "),
      leading: <PersonaFace subject={p} size="thumb" />,
      note: roleNote(p.buying_role),
      keywords: [p.character?.first_name, p.segment, p.description, p.publisher, roleNote(p.buying_role)].join(" "),
      details: (
        <Details
          about={p.description}
          facts={[publisherLine(p), p.buying_role && roleWithMeaning(p.buying_role)].filter(Boolean).join(" · ")}
          href={directoryHref(p.id, projectId)}
        />
      ),
    },
  };
}

function committeeRow(projectId: string, c: CommitteeOut, projectRoles: ReadonlyMap<string, BuyingRole>): Found {
  const names = c.members.map((m) => m.name);
  // A long committee is named by its first three members: the row is one line, and Details has the rest.
  const who = names.length > 3 ? `${names.slice(0, 3).join(", ")} and ${names.length - 3} more` : names.join(", ");
  const first = c.members[0];
  return {
    origin: "committee",
    // A member's role as the committee has it, else the project persona's current one, as on the Personas screen.
    roles: c.members.map((m) => m.buying_role ?? projectRoles.get(m.persona_id ?? "")),
    favorite: false,
    item: {
      value: COMMITTEE + c.id,
      label: c.name,
      description: `Committee · ${who}`,
      leading: first && (
        <PersonaFace subject={{ ...first, persona_color: first.persona_color ?? undefined }} size="thumb" />
      ),
      note: plural(c.members.length, "member"),
      keywords: [c.description, ...c.members.flatMap((m) => [m.name, m.character?.first_name])].join(" "),
      details: (
        <Details
          about={c.description}
          facts={c.members.map((m) => `${m.name} at authoring weight ${m.authoring_weight}`).join(" · ")}
          href={committeeHref(projectId, c.url_segment ?? c.id)}
        />
      ),
    },
  };
}

/** Whether a read failed for good, as opposed to a refresh that failed while its earlier answer is still shown. */
function failed(query: { isError: boolean; data: unknown; error: unknown }): boolean {
  return query.isError && (query.data === undefined || !transientReadFailure(query.error));
}

/** The finder over the project's personas, the shared directory and, when asked for, the saved committees. */
export function PersonaFinder({
  projectId,
  label,
  description,
  selection,
  personas,
  committee,
  onChange,
  chosenLabel,
  emptyChosen,
  searchLabel,
  errorMessage,
  missing = NO_ONE,
  renderChosenControl,
  empty,
  newCommitteeHref,
}: PersonaFinderProps) {
  const withCommittees = committee !== undefined;
  const { project, shared, options } = usePersonaOptions(projectId);
  const committees = useQuery({
    queryKey: keys.committees(projectId),
    queryFn: () => api.committees(projectId),
    enabled: withCommittees,
  });
  const [show, setShow] = useState<Show>("all");
  const [role, setRole] = useState<BuyingRole | "">("");

  // Only when asked for: the query's key is shared, so another screen may have cached committees this one must
  // not offer (a committee cannot sit on a committee).
  const groups = withCommittees && !failed(committees) ? (committees.data ?? []) : [];
  // A committee whose shared member was withdrawn cannot inform a scorecard until it is updated; one with no one
  // left on it cannot judge at all. Neither is offered.
  const stale = groups.filter((c) => c.members.some((m) => !m.available && m.persona_ref?.kind === "shared"));
  const usable = groups.filter((c) => c.members.length > 0 && !stale.includes(c));

  const value = committee ? [COMMITTEE + committee] : personas;
  const copied = new Set(options.map((o) => (o.kind === "project" ? o.persona.copied_from_listing_id : null)));
  const projectRoles = new Map(
    options.flatMap((o) => (o.kind === "project" ? [[o.value, o.persona.buying_role]] : [])),
  );
  const found: Found[] = [
    ...options
      // The listing a project persona was copied from is the same person twice: the project's copy is offered. A
      // listing already chosen stays, so an earlier choice is not dropped by the copy being made later.
      .filter((o) => o.kind === "project" || !copied.has(o.value) || value.includes(o.value))
      .map((o) => (o.kind === "project" ? projectRow(projectId, o.persona) : sharedRow(projectId, o.entry))),
    ...usable.map((c) => committeeRow(projectId, c, projectRoles)),
  ];
  found.sort(
    (a, b) =>
      Number(b.favorite) - Number(a.favorite) ||
      ORDER[a.origin] - ORDER[b.origin] ||
      a.item.label.localeCompare(b.item.label, undefined, { sensitivity: "base" }),
  );
  const byValue = new Map(found.map((f) => [f.item.value, f]));
  const items: FinderItem[] = [
    ...found.map((f) => f.item),
    ...missing
      .filter((m) => !byValue.has(m.value))
      .map((m) => ({ value: m.value, label: m.label, description: m.description, unlisted: true })),
  ];

  const inRole = (item: FinderItem) => !role || Boolean(byValue.get(item.value)?.roles.includes(role));
  const from = (item: FinderItem, origin: Show) => origin === "all" || byValue.get(item.value)?.origin === origin;
  const choose = (chosen: string[]) => {
    const group = chosen.find((v) => v.startsWith(COMMITTEE));
    onChange(
      group
        ? { personas: [], committee: group.slice(COMMITTEE.length) }
        : { personas: chosen, committee: withCommittees ? null : (committee ?? null) },
    );
  };

  const sources = [
    { title: "Personas could not be loaded", query: project },
    { title: "Shared personas could not be loaded", query: shared },
    ...(withCommittees ? [{ title: "Committees could not be loaded", query: committees }] : []),
  ];
  const waiting = sources.some((s) => s.query.isPending);
  // What each source has to say for itself: a read that failed outright, or a refresh that failed.
  const status = sources.map((s) =>
    failed(s.query) ? (
      <ErrorState key={s.title} compact title={s.title} error={s.query.error} onRetry={() => void s.query.refetch()} />
    ) : (
      <RefreshNotice key={s.title} query={s.query} />
    ),
  );
  const create = withCommittees && newCommitteeHref && (
    <Link button="sec" size="sm" href={newCommitteeHref}>
      New committee
    </Link>
  );

  if (found.length === 0 && waiting) return <Loading compact label="Loading personas" />;
  if (items.length === 0) {
    return (
      <Stack gap="sm">
        {/* A source that could not be read may hold what is wanted, so nothing is called empty until all answer. */}
        {!sources.some((s) => failed(s.query)) && empty}
        {create && <Inline>{create}</Inline>}
        {status}
      </Stack>
    );
  }
  return (
    <Stack gap="sm">
      <Finder
        label={label}
        description={description}
        selection={selection}
        items={items}
        value={value}
        onChange={choose}
        chosenLabel={chosenLabel}
        emptyChosen={emptyChosen}
        searchLabel={searchLabel}
        searchPlaceholder="Name, role or where they work"
        filter={(item) => inRole(item) && from(item, show)}
        onClearFilters={() => {
          setShow("all");
          setRole("");
        }}
        renderFilters={(matched) => (
          <>
            <Segmented
              aria-label="Show"
              value={show}
              // The group never allows an empty choice, so the key is always one of the ids above.
              onChange={(key: Key | null) => setShow((key ?? "all") as Show)}
            >
              {SHOWN.filter((s) => withCommittees || s.id !== "committee").map((s) => (
                <ToggleButton key={s.id} id={s.id}>
                  {s.label} {matched.filter((item) => inRole(item) && from(item, s.id)).length}
                </ToggleButton>
              ))}
            </Segmented>
            <Select
              label="Buying role"
              value={role}
              // The ids are "" or the keys of ROLES, which are the API's buying roles.
              onChange={(key) => setRole(String(key) as BuyingRole | "")}
              options={[
                { id: "", label: "All roles" },
                ...Object.entries(ROLES).map(([id, r]) => ({ id, label: r.label })),
              ]}
            />
          </>
        )}
        renderChosenControl={
          renderChosenControl && ((item) => (item.value.startsWith(COMMITTEE) ? null : renderChosenControl(item.value)))
        }
        noMatches={show === "committee" && usable.length === 0 ? "No committees yet." : "No personas match."}
        errorMessage={errorMessage}
      />
      {(create || stale.length > 0) && (
        <Inline gap="sm">
          {create}
          {stale.length > 0 && (
            <Link href={personasHref(projectId)} iconEnd="forward">
              Update committees with unavailable shared personas
            </Link>
          )}
        </Inline>
      )}
      {status}
    </Stack>
  );
}
