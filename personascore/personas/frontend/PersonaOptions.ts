/** Shared project and directory choices for selecting personas as authoring inputs. */
import { useQuery } from "@tanstack/react-query";
import { api, keys, transientReadFailure } from "@/general/frontend/backend_api/client";
import type {
  CommitteeMember,
  DirectoryEntry,
  PersonaOut,
  PersonaReference,
  ScorecardAuthoringSource,
} from "@/general/frontend/backend_api/types";

/** Picker keys are the underlying ids, whose prefixes distinguish the two namespaces. */
export function referenceId(ref: PersonaReference | undefined | null, legacy?: string | null): string {
  if (!ref) return legacy ?? "";
  return ref.kind === "shared" ? ref.listing_id : ref.persona_id;
}

/** Convert a picker key to the matching typed source. */
export function personaReference(id: string): PersonaReference {
  return id.startsWith("listing_") ? { kind: "shared", listing_id: id } : { kind: "project", persona_id: id };
}

/** Accept legacy responses as well as the new references when restoring a card. */
export function sourceIds(source: ScorecardAuthoringSource): string[] {
  return source.persona_refs?.length ? source.persona_refs.map((ref) => referenceId(ref)) : (source.persona_ids ?? []);
}

/** A scorecard uses the common references when a listing is among its choices. */
export function personaSource(ids: string[]): ScorecardAuthoringSource {
  const refs = ids.map(personaReference);
  return refs.some((ref) => ref.kind === "shared")
    ? { kind: "personas", persona_refs: refs }
    : { kind: "personas", persona_ids: ids };
}

/** A seat keeps its own authoring weight regardless of the source record. */
export function seatFor(id: string, authoring_weight: number): CommitteeMember {
  const ref = personaReference(id);
  return ref.kind === "shared" ? { persona_ref: ref, authoring_weight } : { persona_id: id, authoring_weight };
}

/**
 * One persona that can be chosen: the project's own, or a shared listing used by reference. `value` is its picker
 * key and `default_committee_weight` the starting authoring weight for a new committee member.
 */
export type PersonaOption =
  | { kind: "project"; value: string; label: string; default_committee_weight: number; persona: PersonaOut }
  | { kind: "shared"; value: string; label: string; default_committee_weight: number; entry: DirectoryEntry };

/** Independently fetch both sources so a directory outage leaves local options usable. */
export function usePersonaOptions(projectId: string, enabled = true) {
  const project = useQuery({ queryKey: keys.personas(projectId), queryFn: () => api.personas(projectId), enabled });
  const shared = useQuery({ queryKey: ["directory"], queryFn: api.directory, enabled });
  const projectData = project.error && !transientReadFailure(project.error) ? undefined : project.data;
  const sharedData = shared.error && !transientReadFailure(shared.error) ? undefined : shared.data;

  const options: PersonaOption[] = [
    ...(projectData ?? []).map((p) => ({
      kind: "project" as const,
      value: p.id,
      label: p.name,
      default_committee_weight: p.default_committee_weight,
      persona: p,
    })),
    ...(sharedData?.entries ?? []).map((p) => ({
      kind: "shared" as const,
      value: p.id,
      label: p.name,
      default_committee_weight: 2,
      entry: p,
    })),
  ];
  return { project, shared, options };
}
