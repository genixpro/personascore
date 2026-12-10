/** Silent portrait backfill for personas created before artwork was introduced. */
import { useEffect, useRef } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { api, keys } from "@/general/frontend/backend_api/client";
import type { PersonaOut } from "@/general/frontend/backend_api/types";

/** Request missing legacy artwork without interrupting the roster or profile. */
export function PersonaCharacterRequest({ persona }: { persona: PersonaOut }) {
  const client = useQueryClient();
  const request = useMutation({
    mutationFn: () => api.generateCharacter(persona.project_id, persona.id),
    onSettled: () => client.invalidateQueries({ queryKey: keys.personas(persona.project_id) }),
  });
  // Older documents have no job. Ask once per visit. The worker handles transient model errors.
  const attempted = useRef<string | null>(null);
  const { mutate } = request;
  useEffect(() => {
    if (persona.character || persona.character_job || attempted.current === persona.id) return;
    attempted.current = persona.id;
    mutate();
  }, [persona.character, persona.character_job, persona.id, mutate]);
  return null;
}
