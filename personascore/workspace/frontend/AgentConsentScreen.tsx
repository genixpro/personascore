/** The registered callback and the exact reach of an authorization are visible before approval. */
import { useQuery, useMutation } from "@tanstack/react-query";
import { useState, type ReactNode } from "react";
import { useSearchParams } from "react-router";
import { api, keys } from "@/general/frontend/backend_api/client";
import type { AgentGrant } from "@/general/frontend/backend_api/types";
import { Button } from "@/general/frontend/ui/controls/Button";
import { Link } from "@/general/frontend/ui/controls/Link";
import { Select, Checkbox } from "@/general/frontend/ui/forms/fields";
import { FormCard } from "@/general/frontend/ui/forms/FormCard";
import { Page } from "@/general/frontend/ui/layout/Page";
import { Section } from "@/general/frontend/ui/layout/Section";
import { Stack } from "@/general/frontend/ui/layout/Layout";
import { Empty, ErrorState, Loading } from "@/general/frontend/ui/layout/States";
import { Fact, Facts, Text } from "@/general/frontend/ui/layout/Text";
import { ScreenHeader } from "@/general/frontend/ui/screen/ScreenHeader";

const workspacePermissions = new Set<AgentGrant>(["create_projects", "team", "billing", "credentials"]);

const permissions: Record<AgentGrant, string> = {
  read: "Read project data and results",
  write: "Change project data and personas",
  run: "Start jobs and approve quoted spending with workspace credits",
  create_projects: "Create projects",
  team: "Manage workspace members and invitations",
  billing: "View billing and start checkout",
  credentials: "Review and revoke workspace credentials",
};

/** Firebase sign-in in the app shell runs before this screen, including on a fresh browser visit. */
export function AgentConsentScreen() {
  const [search] = useSearchParams();
  const ticket = search.get("request") ?? "";
  const info = useQuery({ queryKey: ["agent-consent", ticket], queryFn: () => api.agentConsent(ticket), retry: false });
  const me = useQuery({ queryKey: keys.me, queryFn: api.me });
  const [selected, setSelected] = useState("");
  if (info.isError || me.isError)
    return <ErrorState title="Could not authorize this connection" error={info.error ?? me.error} />;
  if (!info.data || !me.data) return <Loading compact label="Loading authorization request" />;
  // Recreate the approval form on a workspace change so earlier choices cannot cross tenants.
  const owners = me.data.workspaces.filter((item) => item.manage_api_keys);
  const workspaceId = selected || owners[0]?.id || "";
  return (
    <Page>
      <ScreenHeader
        title={`Connect ${info.data.name}`}
        explain="Review who will receive access and choose what this agent can do."
      />
      <Section title="Who is asking" card>
        <Stack gap="sm">
          {/* Client names are self-reported, so the registered destination is shown beside the name. */}
          <Facts layout="side">
            <Fact label="Agent">{info.data.name}</Fact>
            <Fact label="Client callback">{info.data.callback}</Fact>
          </Facts>
          <Text size="sm" tone="muted">
            Agents name themselves. Approve only if you expect access to be sent to this address.
          </Text>
        </Stack>
      </Section>
      <Section title="What it can do">
        {owners.length && workspaceId ? (
          <Approval
            key={workspaceId + ticket}
            workspaceId={workspaceId}
            ticket={ticket}
            name={info.data.name}
            workspace={
              <Select
                label="Workspace"
                options={owners.map((item) => ({ id: item.id, label: item.name }))}
                value={workspaceId}
                onChange={(v) => setSelected(String(v))}
              />
            }
          />
        ) : (
          <Empty title="A workspace owner must approve this connection.">
            <Link href="/" icon="back">
              Return to Persona Score
            </Link>
          </Empty>
        )}
      </Section>
    </Page>
  );
}

/** The approval form for one workspace; remounted on a workspace change so earlier choices cannot cross tenants. */
function Approval({
  workspaceId,
  ticket,
  name,
  workspace,
}: {
  workspaceId: string;
  ticket: string;
  name: string;
  workspace: ReactNode;
}) {
  // The projects this workspace can grant; the form waits for them inside its card rather than in place of it.
  const projects = useQuery({ queryKey: keys.projects(workspaceId), queryFn: () => api.projects(workspaceId) });
  const [reach, setReach] = useState("");
  const [grants, setGrants] = useState<AgentGrant[]>(["read"]);
  const wide = reach === "workspace";
  // Only the server can supply a redirect after consuming the pending PKCE request.
  const approve = useMutation({
    mutationFn: () =>
      api.approveAgent(workspaceId, { ticket, name, grants, workspace_wide: wide, project_id: wide ? null : reach }),
    onSuccess: (url) => window.location.assign(url),
  });
  // Approval needs a reach and at least one permission; the workspace select comes first so it is chosen first.
  const ready = Boolean(projects.data) && Boolean(reach) && grants.length > 0;
  return (
    <FormCard
      aria-label="Approve connection"
      onSubmit={(event) => {
        event.preventDefault();
        if (ready && !approve.isPending) approve.mutate();
      }}
      actions={
        <>
          <Button type="submit" variant="pri" isDisabled={!ready || approve.isPending}>
            Approve connection
          </Button>
          <Link href="/" button="quiet">
            Cancel
          </Link>
        </>
      }
    >
      {workspace}
      {projects.isError ? (
        <ErrorState error={projects.error} />
      ) : !projects.data ? (
        <Loading layout="list" label="Loading projects" />
      ) : (
        <>
          {/* Workspace-wide permissions appear only once the agent's reach is the whole workspace. */}
          <Select
            label="Project access"
            value={reach || null}
            placeholder="Choose a project"
            options={[
              ...projects.data.map((p) => ({ id: p.id, label: p.name })),
              { id: "workspace", label: "All workspace projects" },
            ]}
            onChange={(v) => {
              setReach(String(v));
              setGrants(grants.filter((g) => !workspacePermissions.has(g)));
            }}
          />
          {(Object.keys(permissions) as AgentGrant[])
            .filter((g) => wide || !workspacePermissions.has(g))
            .map((g) => (
              <Checkbox
                key={g}
                isSelected={grants.includes(g)}
                onChange={(on) => setGrants(on ? [...grants, g] : grants.filter((v) => v !== g))}
              >
                {permissions[g]}
              </Checkbox>
            ))}
          <Text size="sm" tone="muted">
            Access expires in 90 days. You can revoke it at any time under Agent connections.
          </Text>
        </>
      )}
      {approve.isError && <ErrorState compact error={approve.error} />}
    </FormCard>
  );
}
