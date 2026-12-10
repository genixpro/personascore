/** Shared project and directory choices for selecting personas as authoring inputs. */
import { useQuery } from "@tanstack/react-query";
import { api, keys, transientReadFailure } from "@/general/frontend/backend_api/client";
import type { PersonaReference, ScorecardSource, CommitteeMember } from "@/general/frontend/backend_api/types";
import { PersonaFace } from "./PersonaFace";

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
export function sourceIds(source: ScorecardSource): string[] {
  return source.persona_refs?.length ? source.persona_refs.map((ref) => referenceId(ref)) : (source.persona_ids ?? []);
}

/** A scorecard uses the common references when a listing is among its choices. */
export function personaSource(ids: string[]): ScorecardSource {
  const refs = ids.map(personaReference);
  return refs.some((ref) => ref.kind === "shared")
    ? { kind: "personas", persona_refs: refs }
    : { kind: "personas", persona_ids: ids };
}

/** A seat keeps its own weight regardless of the source record. */
export function seatFor(id: string, weight: number): CommitteeMember {
  const ref = personaReference(id);
  return ref.kind === "shared" ? { persona_ref: ref, weight } : { persona_id: id, weight };
}

/** Independently fetch both sources so a directory outage leaves local options usable. */
export function usePersonaOptions(projectId: string, enabled = true) {
  const project = useQuery({ queryKey: keys.personas(projectId), queryFn: () => api.personas(projectId), enabled });
  const shared = useQuery({ queryKey: ["directory"], queryFn: api.directory, enabled });
  const projectData = project.error && !transientReadFailure(project.error) ? undefined : project.data;
  const sharedData = shared.error && !transientReadFailure(shared.error) ? undefined : shared.data;

  const options = [
    ...(projectData ?? []).map((p) => ({
      value: p.id,
      label: p.name,
      description: ["Project persona", p.segment].filter(Boolean).join(" · "),
      weight: p.weight,
      leading: p.character ? <PersonaFace subject={p} size="thumb" /> : undefined,
    })),
    ...(sharedData?.entries ?? []).map((p) => ({
      value: p.id,
      label: p.name,
      description: ["Shared persona", p.segment].filter(Boolean).join(" · "),
      weight: 2,
      leading: p.character ? <PersonaFace subject={p} size="thumb" /> : undefined,
    })),
  ];
  return { project, shared, options };
}
