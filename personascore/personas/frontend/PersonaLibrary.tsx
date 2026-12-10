/** Filters and the shared persona action used by the combined Personas collection. */
import type { Key } from "react-aria-components";
import type { BuyingRole, CommitteeOut, PersonaOut } from "@/general/frontend/backend_api/types";
import { Segmented, ToggleButton } from "@/general/frontend/ui/controls/ToggleButton";
import { SearchField, Select } from "@/general/frontend/ui/forms/fields";
import { Filters } from "@/general/frontend/ui/screen/Filters";
import { ROLES } from "./format";

/** The type of entry shown in the collection, or all types together. */
export type LibraryShow = "all" | "project" | "committee" | "shared";

/** The view's filters. An empty `search` or `role` filters nothing. */
export interface LibraryFilters {
  search: string;
  role: BuyingRole | "";
  show: LibraryShow;
}

/** The filters a visit starts with: everything shown, nothing narrowed. */
export const NO_FILTERS: LibraryFilters = { search: "", role: "", show: "all" };

/**
 * Whether a persona, the project's own or a shared one, passes the search and the role. The search matches any
 * part of the character's first name, the role title, where they work or the description, ignoring case.
 */
export function matchesPersona(
  filters: LibraryFilters,
  persona: Pick<PersonaOut, "name" | "segment" | "description" | "buying_role" | "character">,
): boolean {
  if (filters.role && persona.buying_role !== filters.role) return false;
  const needle = filters.search.trim().toLowerCase();
  if (!needle) return true;
  return [persona.character?.first_name, persona.name, persona.segment, persona.description]
    .join(" ")
    .toLowerCase()
    .includes(needle);
}

/** Whether any filter narrows the view, so an empty list can say "no match" instead of "nothing yet". */
export function isFiltering(filters: LibraryFilters): boolean {
  return Boolean(filters.search.trim() || filters.role);
}

/** A committee matches a buying role through its current project members. */
export function matchesCommittee(
  filters: LibraryFilters,
  committee: CommitteeOut,
  roles: ReadonlyMap<string, BuyingRole>,
): boolean {
  if (
    filters.role &&
    !committee.members.some((member) => (member.buying_role ?? roles.get(member.persona_id ?? "")) === filters.role)
  ) {
    return false;
  }
  return [
    committee.name,
    committee.description,
    ...committee.members.flatMap((member) => [member.character?.first_name, member.name]),
  ]
    .join(" ")
    .toLowerCase()
    .includes(filters.search.trim().toLowerCase());
}

/** One search, entry type choice and buying role for the entire collection. */
export function LibraryToolbar({
  filters,
  onChange,
}: {
  filters: LibraryFilters;
  onChange: (filters: LibraryFilters) => void;
}) {
  return (
    <Filters aria-label="Filter the collection">
      <SearchField
        label="Search personas and committees"
        placeholder="Name or role"
        value={filters.search}
        onChange={(search) => onChange({ ...filters, search })}
      />
      <Segmented
        aria-label="Show"
        value={filters.show}
        // The group never allows an empty choice, so the key is always one of the ids below.
        onChange={(show: Key | null) => onChange({ ...filters, show: (show ?? "all") as LibraryShow })}
      >
        <ToggleButton id="all">All</ToggleButton>
        <ToggleButton id="project">Project personas</ToggleButton>
        <ToggleButton id="committee">Committees</ToggleButton>
        <ToggleButton id="shared">Shared</ToggleButton>
      </Segmented>
      <Select
        label="Buying role"
        value={filters.role}
        // The ids are "" or the keys of ROLES, which are the API's buying roles.
        onChange={(role) => onChange({ ...filters, role: String(role) as BuyingRole | "" })}
        options={[{ id: "", label: "All roles" }, ...Object.entries(ROLES).map(([id, r]) => ({ id, label: r.label }))]}
      />
    </Filters>
  );
}
