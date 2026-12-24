/** Owners connect a client by URL and can revoke its delegated workspace access. */
import { useAddressParams } from "@/general/frontend/navigation/addresses";
import { useMutation, useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { transientReadFailure, api, keys } from "@/general/frontend/backend_api/client";
import { Item, ItemList } from "@/general/frontend/ui/collections/ItemList";
import { Button } from "@/general/frontend/ui/controls/Button";
import { Link } from "@/general/frontend/ui/controls/Link";
import { StatusMark } from "@/general/frontend/ui/display/Chips";
import { formatDate, formatDateTime } from "@/general/frontend/ui/display/format";
import { Page } from "@/general/frontend/ui/layout/Page";
import { Section } from "@/general/frontend/ui/layout/Section";
import { Stack } from "@/general/frontend/ui/layout/Layout";
import { Text } from "@/general/frontend/ui/layout/Text";
import { Empty, RefreshNotice, ErrorState, Loading } from "@/general/frontend/ui/layout/States";
import { ConfirmDialog } from "@/general/frontend/ui/overlays/ConfirmDialog";
import { CopyText } from "@/general/frontend/ui/screen/CopyText";
import { ScreenHeader } from "@/general/frontend/ui/screen/ScreenHeader";
import { grantSummary } from "./grants";
import "./AgentConnectionsScreen.css";

/** Connection history includes revoked authorizations so the owner can identify the client involved. */
export function AgentConnectionsScreen() {
  const { workspace = "" } = useAddressParams();
  const inventory = useQuery({
    queryKey: ["workspace", workspace, "agent-connections"],
    queryFn: () => api.agentConnections(workspace),
  });
  // Project names make a connection recognisable; until they load (or if they fail) the row shows the id.
  const projects = useQuery({ queryKey: keys.projects(workspace), queryFn: () => api.projects(workspace) });
  const [confirm, setConfirm] = useState("");
  const revoke = useMutation({
    mutationFn: (id: string) => api.revokeAgent(workspace, id),
    onSuccess: async () => {
      setConfirm("");
      await inventory.refetch();
    },
  });

  if (inventory.isError && (!inventory.data || !transientReadFailure(inventory.error)))
    return (
      <Page>
        {/* The frame and title stay in every state, so a founder still sees where they are (visual-system.md). */}
        <ScreenHeader title="Agent connections" />
        <ErrorState
          title="Agent connections could not be loaded"
          error={inventory.error}
          onRetry={() => void inventory.refetch()}
        />
      </Page>
    );
  if (!inventory.data)
    return (
      <Page>
        <ScreenHeader title="Agent connections" />
        <Loading layout="list" label="Loading agent connections" />
      </Page>
    );
  // Each connection is a row of one ItemList; revoking asks first, because the agent loses access at once.
  const { endpoint: url, connections } = inventory.data;
  const projectName = new Map((projects.data ?? []).map((p) => [p.id, p.name]));
  const revoking = connections.find((item) => item.id === confirm);
  return (
    <Page>
      <RefreshNotice query={inventory} />
      <ScreenHeader
        title="Agent connections"
        explain="Give a chat app or coding agent access to Persona Score."
        secondary={
          <Link
            button="sec"
            href="https://personascore.app/docs/agents/"
            target="_blank"
            rel="noopener"
            iconEnd="external"
            aria-label="Setup guide (opens in a new tab)"
          >
            Setup guide
          </Link>
        }
      />
      <Section title="Connect an agent" card>
        <Stack gap="sm" align="start">
          <Text>Enter this server URL in your client and choose OAuth to sign in.</Text>
          <code className="agent-endpoint">{url}</code>
          <CopyText label="Copy server URL" text={() => url} />
          <Text size="sm" tone="muted">
            The guide covers ChatGPT, Codex, Claude and Claude Code.
          </Text>
        </Stack>
      </Section>
      {/* Revoked connections stay listed, so an owner can still tell which client once had access. */}
      <Section title="Workspace connections" count={connections.length}>
        {connections.length === 0 ? (
          <Empty title="No agents connected yet.">
            Agents you approve appear here, and you can revoke them at any time.
          </Empty>
        ) : (
          <ItemList aria-label="Workspace connections">
            {connections.map((item) => {
              const expired = Date.parse(item.expires_at) <= inventory.dataUpdatedAt;
              const scope = item.project_id
                ? (projectName.get(item.project_id) ?? (projects.isSuccess ? "Deleted project" : item.project_id))
                : "All workspace projects";
              return (
                <Item
                  key={item.id}
                  title={item.name}
                  status={
                    item.revoked_at ? (
                      <StatusMark tone="neutral">Revoked</StatusMark>
                    ) : expired ? (
                      <StatusMark tone="neutral">Expired</StatusMark>
                    ) : (
                      <StatusMark tone="holds">Active</StatusMark>
                    )
                  }
                  meta={
                    <>
                      {scope} · {grantSummary(item.grants)} · Last used{" "}
                      {item.last_used_at ? formatDateTime(item.last_used_at) : "never"} · Expires{" "}
                      {formatDate(item.expires_at)}
                    </>
                  }
                  actions={
                    !item.revoked_at && (
                      <Button
                        size="sm"
                        variant="quiet"
                        onPress={() => {
                          revoke.reset();
                          setConfirm(item.id);
                        }}
                      >
                        Revoke access
                      </Button>
                    )
                  }
                />
              );
            })}
          </ItemList>
        )}
      </Section>
      {revoking && (
        <ConfirmDialog
          isOpen
          onOpenChange={() => setConfirm("")}
          title={`Revoke ${revoking.name}?`}
          confirmLabel="Revoke access"
          isPending={revoke.isPending}
          onConfirm={() => revoke.mutate(revoking.id)}
        >
          The agent loses access to this workspace immediately. To use it again, connect it again.
          {revoke.isError && <ErrorState compact error={revoke.error} />}
        </ConfirmDialog>
      )}
    </Page>
  );
}
