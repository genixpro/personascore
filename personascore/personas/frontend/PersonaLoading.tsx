/** The persona's identity is available from its project roster before its full profile arrives. */
import { useQueryClient } from "@tanstack/react-query";
import { useEffect } from "react";
import { api, keys } from "@/general/frontend/backend_api/client";
import type { PersonaOut } from "@/general/frontend/backend_api/types";
import { useAddressParams } from "@/general/frontend/navigation/addresses";
import { characterLabel } from "@/general/frontend/ui/display/Chips";
import "./profile/profile.css";
import { Page } from "@/general/frontend/ui/layout/Page";
import { Loading } from "@/general/frontend/ui/layout/States";
import { ScreenHeader } from "@/general/frontend/ui/screen/ScreenHeader";
import { personasHref } from "./links";

/** Used during code and data loading. TanStack shares the in-flight read with the mounted profile. */
export function PersonaLoading() {
  const { project = "", persona = "" } = useAddressParams();
  const cache = useQueryClient();
  useEffect(() => {
    void cache
      .query({
        queryKey: keys.persona(project, persona),
        queryFn: () => api.persona(project, persona),
      })
      .catch(() => {
        /* The mounted query owns error presentation. */
      });
  }, [cache, project, persona]);
  const preview = cache.getQueryData<PersonaOut[]>(keys.personas(project))?.find((row) => row.id === persona);
  return (
    <Page>
      <div className="persona-hero">
        <div aria-hidden="true" className="persona-portrait" data-size="lg" />
        {/* The same trail as the loaded profile, so the header does not shift when it arrives. */}
        <ScreenHeader
          trail={[{ label: "Personas", href: personasHref(project) }]}
          label="Persona"
          title={preview ? characterLabel(preview.name, preview.character) : "Profile"}
        />
      </div>
      <Loading layout="detail" label="Loading the persona" />
    </Page>
  );
}
