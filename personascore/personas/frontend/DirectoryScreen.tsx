/**
 * The shared persona directory's addresses. Shared personas are listed on each project's Personas screen
 * (PersonaLibrary.tsx, docs/design/unified-personas.md), so `/directory` itself lists nothing: it sends an old link
 * on to that project's Personas when it names a project, and to the workspace's projects otherwise. A listing
 * (`/directory/:key`, also an unlisted share link) is the persona profile, with **Make an editable copy**, which opens the
 * creation wizard on the listing for the chosen project.
 */
import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { Navigate, useNavigate, useParams, useSearchParams } from "react-router";
import { api, transientReadFailure } from "@/general/frontend/backend_api/client";
import type { DirectoryDetail } from "@/general/frontend/backend_api/types";
import { Button } from "@/general/frontend/ui/controls/Button";
import { Link } from "@/general/frontend/ui/controls/Link";
import { Select } from "@/general/frontend/ui/forms/fields";
import { Page } from "@/general/frontend/ui/layout/Page";
import { Empty, RefreshNotice, ErrorState, Loading } from "@/general/frontend/ui/layout/States";
import { Fact, Text } from "@/general/frontend/ui/layout/Text";
import { ConfirmDialog } from "@/general/frontend/ui/overlays/ConfirmDialog";
import { PersonaProfile } from "./profile/PersonaProfile";
import { PublishedResearchModules, RESEARCH_SETTINGS_TAB } from "./profile/ResearchSettingsTab";
import { publisherLine } from "./format";
import { newPersonaHref, personasHref } from "./links";
import { draftFromListing } from "./NewPersonaWizard";

/**
 * `/directory`, kept so links already sent still lead somewhere: to the Personas of the project an old "Browse
 * directory" link names, or else to the root, which opens the user's workspace's projects.
 */
export function DirectoryRedirect() {
  const [params] = useSearchParams();
  const project = params.get("project");
  return <Navigate replace to={project ? personasHref(project) : "/"} />;
}

/**
 * The destination chooser and **Make an editable copy**. It lists only projects returned by the signed-in user's
 * workspace APIs, and adding opens the creation wizard at Review in copy mode (NewPersonaWizard.tsx), which makes
 * the copy, so a lost answer is retried there with the same request id.
 */
function CopyAction({ profile, from }: { profile: DirectoryDetail; from: string | null }) {
  const [open, setOpen] = useState(false);
  const [selected, setSelected] = useState<string | null>(null);
  const navigate = useNavigate();
  const destinations = useQuery({
    queryKey: ["directory-destinations"],
    enabled: open,
    queryFn: async () => {
      const { workspaces } = await api.me();
      return (
        await Promise.all(
          workspaces.map(async (workspace) =>
            (await api.projects(workspace.id)).map((p) => ({ id: p.id, label: `${workspace.name} / ${p.name}` })),
          ),
        )
      ).flat();
    },
  });
  const options = destinations.data ?? [];
  const project = options.find((option) => option.id === selected)?.id ?? null;
  const openWizard = () => {
    if (!project) return;
    draftFromListing(project, {
      key: profile.id,
      snapshot_version: profile.snapshot_version,
      name: profile.name,
      segment: profile.segment,
    });
    void navigate(newPersonaHref(project, "review", true));
  };
  return (
    <>
      <Button
        variant="pri"
        aria-haspopup="dialog"
        onPress={() => {
          setSelected(from);
          setOpen(true);
        }}
      >
        Make an editable copy
      </Button>
      <ConfirmDialog
        isOpen={open}
        onOpenChange={setOpen}
        title="Make an editable copy"
        confirmLabel="Continue to review"
        variant="pri"
        isConfirmDisabled={!project || destinations.isError}
        onConfirm={openWizard}
      >
        {destinations.isPending ? (
          <Loading compact label="Loading projects" />
        ) : destinations.isError ? (
          <ErrorState
            compact
            title="Projects could not be loaded"
            error={destinations.error}
            onRetry={() => void destinations.refetch()}
          />
        ) : options.length ? (
          <Select
            label="Destination project"
            placeholder="Choose a project"
            value={project}
            onChange={(v) => setSelected(String(v))}
            options={options}
          />
        ) : (
          <>
            <Text>Create a project to copy this persona.</Text>
            <Link href="/" iconEnd="forward">
              Open workspaces
            </Link>
          </>
        )}
      </ConfirmDialog>
    </>
  );
}

/**
 * A listing, from the directory or an unlisted share link: the persona profile (docs/design/persona-page.md) with
 * Make an editable copy in its header, and the way back to the Personas screen the visitor came from, if any.
 */
export function DirectoryDetailScreen() {
  const { key = "" } = useParams();
  const [params] = useSearchParams();
  const from = params.get("project");
  const query = useQuery({
    queryKey: ["directory-entry", key],
    gcTime: 0,
    staleTime: 0,
    refetchOnMount: "always",
    queryFn: () => api.directoryEntry(key),
  });
  if (!query.data || (query.error && !transientReadFailure(query.error))) {
    return (
      <Page>
        {query.isPending ? (
          <Loading layout="detail" label="Loading persona details" />
        ) : (
          <ErrorState error={query.error} onRetry={() => void query.refetch()} />
        )}
      </Page>
    );
  }
  return (
    <Page>
      <RefreshNotice query={query} />
      <PersonaProfile
        subject={query.data}
        label="Shared persona"
        status={
          <Text size="sm" tone="muted">
            {publisherLine(query.data)}
          </Text>
        }
        // A shared persona is opened from a project's Personas screen, which the address names; the trail leads back.
        trail={from ? [{ label: "Personas", href: personasHref(from) }] : undefined}
        primary={<CopyAction key={query.data.id} profile={query.data} from={from} />}
        facts={
          <Fact label="Published by">{query.data.origin === "editorial" ? "Persona Score" : query.data.publisher}</Fact>
        }
        empty={<Empty title="No research yet.">Its publisher has not shared research for this persona.</Empty>}
        extraTabs={[
          {
            ...RESEARCH_SETTINGS_TAB,
            content: <PublishedResearchModules sections={query.data.research?.researched_modules} />,
          },
        ]}
      />
    </Page>
  );
}
