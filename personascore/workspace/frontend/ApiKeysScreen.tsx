/** Workspace owners issue integration credentials and keep a history of their use and revocation. */
import { useAddressParams } from "@/general/frontend/navigation/addresses";
import { useQuery } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { transientReadFailure, api, keys, errorMessage } from "@/general/frontend/backend_api/client";
import type { Grant, IssuedKey } from "@/general/frontend/backend_api/types";
import { Button } from "@/general/frontend/ui/controls/Button";
import { Link } from "@/general/frontend/ui/controls/Link";
import { Item, ItemList } from "@/general/frontend/ui/collections/ItemList";
import { StatusMark } from "@/general/frontend/ui/display/Chips";
import { formatDate, formatDateTime } from "@/general/frontend/ui/display/format";
import { Checkbox, Select, TextField } from "@/general/frontend/ui/forms/fields";
import { FormCard } from "@/general/frontend/ui/forms/FormCard";
import { ConfirmDialog } from "@/general/frontend/ui/overlays/ConfirmDialog";
import { Page } from "@/general/frontend/ui/layout/Page";
import { Panel } from "@/general/frontend/ui/layout/Panel";
import { Section } from "@/general/frontend/ui/layout/Section";
import { Inline, Stack } from "@/general/frontend/ui/layout/Layout";
import { Text } from "@/general/frontend/ui/layout/Text";
import { Empty, RefreshNotice, ErrorState, Loading } from "@/general/frontend/ui/layout/States";
import { CopyText } from "@/general/frontend/ui/screen/CopyText";
import { ScreenHeader } from "@/general/frontend/ui/screen/ScreenHeader";
import { grantSummary } from "./grants";

const labels: Record<Grant, string> = {
  read: "Read project data and results",
  write: "Change project data and personas",
  run: "Start jobs and spend workspace credits",
  create_projects: "Create projects",
};

/** Remount on workspace changes so one owner's displayed secret cannot follow navigation. */
export function ApiKeysScreen() {
  const { workspace = "" } = useAddressParams();
  return <Inventory key={workspace} workspace={workspace} />;
}

function Inventory({ workspace }: { workspace: string }) {
  const inventory = useQuery({ queryKey: ["workspace", workspace, "api-keys"], queryFn: () => api.apiKeys(workspace) });
  const projects = useQuery({ queryKey: keys.projects(workspace), queryFn: () => api.projects(workspace) });
  const [name, setName] = useState("");
  const [reach, setReach] = useState("");
  const [grants, setGrants] = useState<Grant[]>(["read"]);
  // Secrets belong to this mounted screen only. Keep them out of React Query and persistent storage.
  const [days, setDays] = useState("90");
  const [issued, setIssued] = useState<IssuedKey | null>(null);
  const [busy, setBusy] = useState(false);
  const [confirm, setConfirm] = useState("");
  const [error, setError] = useState("");
  const issuedTitle = useRef<HTMLHeadingElement>(null);
  // The result opens above the form and list. Focus its heading without reading the secret aloud on arrival.
  useEffect(() => {
    issuedTitle.current?.focus();
  }, [issued]);

  // Disable other lifecycle actions while a secret is being issued or revoked.
  async function change(action: () => Promise<IssuedKey | void>) {
    setBusy(true);
    setError("");
    setIssued(null);
    try {
      const result = await action();
      if (result) setIssued(result);
      // Inventory never receives the one-time issuance response. Fetch fresh public metadata.
      setConfirm("");
      await inventory.refetch();
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusy(false);
    }
  }
  // Keep all issuance controls hidden until access and the list of valid projects are known.
  if (
    (inventory.isError && (!inventory.data || !transientReadFailure(inventory.error))) ||
    (projects.isError && (!projects.data || !transientReadFailure(projects.error)))
  )
    return (
      <Page>
        {/* The frame and title stay in every state, so a founder still sees where they are (visual-system.md). */}
        <ScreenHeader title="API keys" />
        <ErrorState
          title="API keys could not be loaded"
          error={inventory.error ?? projects.error}
          onRetry={() => {
            void inventory.refetch();
            void projects.refetch();
          }}
        />
      </Page>
    );
  if (!inventory.data || !projects.data)
    return (
      <Page>
        <ScreenHeader title="API keys" />
        <Loading layout="list" label="Loading API keys" />
      </Page>
    );
  const wide = reach === "workspace";
  const projectName = new Map(projects.data.map((p) => [p.id, p.name]));
  const revoking = inventory.data.find((k) => k.id === confirm);
  const valid =
    Boolean(name.trim()) &&
    Boolean(reach) &&
    grants.length > 0 &&
    Number.isInteger(Number(days)) &&
    Number(days) >= 1 &&
    Number(days) <= 365;
  return (
    <Page>
      <ScreenHeader
        title="API keys"
        explain="Let your own tools and scripts read this workspace's projects, change them or run jobs."
        secondary={
          <Link
            button="sec"
            href="https://personascore.app/docs/"
            target="_blank"
            rel="noopener"
            iconEnd="external"
            aria-label="Developer guide (opens in a new tab)"
          >
            Developer guide
          </Link>
        }
      />
      <RefreshNotice query={inventory} />
      <RefreshNotice query={projects} />
      {issued && (
        // The one moment the secret can be seen: the view's featured surface, above everything else.
        <Section title="Save your new key" titleRef={issuedTitle}>
          <Panel featured padding="lg">
            {/* The field takes the form measure so the whole secret shows; copying it is the one thing to do here. */}
            <Stack gap="sm">
              <Text>Copy this value to your secret manager now. It is not shown again.</Text>
              <TextAreaSecret value={issued.secret} />
              <Inline>
                <CopyText label="Copy key" text={() => issued.secret} />
                <Button variant="quiet" onPress={() => setIssued(null)}>
                  Hide secret
                </Button>
              </Inline>
            </Stack>
          </Panel>
        </Section>
      )}
      <Section title="Create a key">
        <FormCard
          aria-label="Create a key"
          onSubmit={(event) => {
            event.preventDefault();
            if (busy || !valid) return;
            void change(() =>
              api.issueKey(workspace, {
                name,
                workspace_wide: wide,
                project_id: wide ? null : reach,
                grants,
                expires_in_days: Number(days),
              }),
            );
          }}
          actions={
            <Button type="submit" variant="pri" isDisabled={busy || !valid}>
              Create key
            </Button>
          }
        >
          <TextField label="Integration name" value={name} onChange={setName} maxLength={80} />
          <Select
            label="Access"
            value={reach || null}
            placeholder="Choose a project"
            onChange={(v) => {
              // Reset the workspace-only grant when the selected scope changes.
              setReach(String(v));
              setGrants(grants.filter((g) => g !== "create_projects"));
            }}
            options={[
              ...projects.data.map((p) => ({ id: p.id, label: p.name })),
              { id: "workspace", label: "All workspace projects" },
            ]}
          />
          {/* Only workspace-wide keys can be granted access to create projects. */}
          {(Object.keys(labels) as Grant[])
            .filter((g) => wide || g !== "create_projects")
            .map((g) => (
              <Checkbox
                key={g}
                isSelected={grants.includes(g)}
                onChange={(on) => setGrants(on ? [...grants, g] : grants.filter((x) => x !== g))}
              >
                {labels[g]}
              </Checkbox>
            ))}
          <TextField label="Expires in days" description="From 1 to 365." value={days} onChange={setDays} />
          {error && !revoking && <Text role="alert">{error}</Text>}
        </FormCard>
      </Section>
      <Section title="Workspace keys" count={inventory.data.length}>
        {inventory.data.length === 0 ? (
          <Empty title="No keys issued yet.">Keys you create appear here with when they were last used.</Empty>
        ) : (
          <ItemList aria-label="Workspace keys">
            {inventory.data.map((k) => {
              // Use the inventory's refresh time to classify all rows consistently.
              const expired = Date.parse(k.expires_at) <= inventory.dataUpdatedAt;
              return (
                <Item
                  key={k.id}
                  title={k.name}
                  status={
                    k.revoked_at ? (
                      <StatusMark tone="neutral">Revoked</StatusMark>
                    ) : expired ? (
                      <StatusMark tone="neutral">Expired</StatusMark>
                    ) : (
                      <StatusMark tone="holds">Active</StatusMark>
                    )
                  }
                  meta={
                    <>
                      {k.project_id ? (projectName.get(k.project_id) ?? "Deleted project") : "All workspace projects"} ·{" "}
                      {grantSummary(k.grants)} ·{" "}
                      {k.revoked_at
                        ? `Revoked by ${k.revoked_by} on ${formatDate(k.revoked_at)}`
                        : `Expires ${formatDate(k.expires_at)} · Last used ${k.last_used_at ? formatDateTime(k.last_used_at) : "never"}`}
                      <Text as="div" size="xs" tone="faint">
                        {k.id} · Issued by {k.created_by}
                        {k.replaces && ` · Replaces ${k.replaces}`}
                      </Text>
                    </>
                  }
                  actions={
                    !k.revoked_at && (
                      <>
                        <Button
                          size="sm"
                          isDisabled={busy || expired}
                          onPress={() => void change(() => api.rotateKey(workspace, k.id))}
                        >
                          Issue replacement
                        </Button>
                        <Button
                          size="sm"
                          variant="quiet"
                          isDisabled={busy}
                          onPress={() => {
                            setError("");
                            setConfirm(k.id);
                          }}
                        >
                          Revoke key
                        </Button>
                      </>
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
          onOpenChange={() => {
            setError("");
            setConfirm("");
          }}
          title={`Revoke ${revoking.name}?`}
          confirmLabel="Revoke key"
          isPending={busy}
          onConfirm={() => void change(() => api.revokeKey(workspace, revoking.id))}
        >
          Clients using this key will lose access immediately.
          {error && <Text role="alert">{error}</Text>}
        </ConfirmDialog>
      )}
    </Page>
  );
}

/** A selectable field keeps the one-time value out of storage, URL history, and the query cache. */
function TextAreaSecret({ value }: { value: string }) {
  return <TextField label="One-time API key" value={value} isReadOnly autoComplete="off" />;
}
