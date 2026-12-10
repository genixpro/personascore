/** Consent for a human account's first-party terminal. The only callback is on IPv4 loopback. */
import { useMutation, useQuery } from "@tanstack/react-query";
import { useSearchParams } from "react-router";
import { api, keys } from "@/general/frontend/backend_api/client";
import { Button } from "@/general/frontend/ui/controls/Button";
import { Page } from "@/general/frontend/ui/layout/Page";
import { Section } from "@/general/frontend/ui/layout/Section";
import { Inline, Stack } from "@/general/frontend/ui/layout/Layout";
import { Empty, ErrorState, Loading } from "@/general/frontend/ui/layout/States";
import { Facts, Fact } from "@/general/frontend/ui/layout/Text";
import { ScreenHeader } from "@/general/frontend/ui/screen/ScreenHeader";

export function CliLoginScreen() {
  const [search] = useSearchParams();
  const port = Number(search.get("port"));
  const challenge = search.get("challenge") ?? "";
  const state = search.get("state") ?? "";
  const valid =
    Number.isInteger(port) &&
    port >= 1024 &&
    port <= 65535 &&
    [challenge, state].every((value) => /^[a-zA-Z0-9_-]{43}$/.test(value));
  const me = useQuery({ queryKey: keys.me, queryFn: api.me, enabled: valid });
  // Construct the destination here so the query can only select a port on this computer.
  const finish = (result: { code: string } | { error: string }) => {
    const url = new URL(`http://127.0.0.1:${port}/callback`);
    url.search = new URLSearchParams({ ...result, state }).toString();
    window.location.replace(url.toString());
  };
  // Exchange belongs to the waiting terminal. Only the single-use approval code leaves this page.
  const approve = useMutation({
    mutationFn: () => api.approveTerminal(challenge),
    onSuccess: finish,
  });
  if (!valid) return <Empty title="Start a new sign-in with pscore login" />;
  if (me.isError) return <ErrorState error={me.error} />;
  if (!me.data) return <Loading label="Loading account" />;
  return (
    <Page>
      <ScreenHeader
        title="Connect your terminal"
        explain="Approve only if you just ran pscore login on this computer. The terminal will have your permissions in every workspace you can access."
      />
      <Section title="Terminal access" card>
        <Stack gap="md">
          <Facts>
            <Fact label="Account">{me.data.email ?? me.data.user_id}</Fact>
            <Fact label="Installation">{window.location.origin}</Fact>
          </Facts>
          <Inline gap="sm">
            <Button variant="pri" onPress={() => approve.mutate()} isDisabled={approve.isPending}>
              Connect terminal
            </Button>
            <Button variant="quiet" isDisabled={approve.isPending} onPress={() => finish({ error: "access_denied" })}>
              Cancel
            </Button>
          </Inline>
          {approve.isError && <ErrorState error={approve.error} />}
        </Stack>
      </Section>
    </Page>
  );
}

export function CliSessionsScreen() {
  const sessions = useQuery({ queryKey: ["cli-sessions"], queryFn: api.cliSessions });
  const revoke = useMutation({ mutationFn: api.disconnectTerminal, onSuccess: () => sessions.refetch() });
  return (
    <Page>
      <ScreenHeader title="Connected terminals" explain="Disconnect a terminal to end its access to your account." />
      {sessions.isError ? (
        <ErrorState error={sessions.error} />
      ) : !sessions.data ? (
        <Loading label="Loading terminals" />
      ) : sessions.data.length === 0 ? (
        <Empty title="No connected terminals" />
      ) : (
        sessions.data.map((item) => (
          <Section key={item.id} title={`Terminal connected ${new Date(item.created_at).toLocaleString()}`} card>
            <Button onPress={() => revoke.mutate(item.id)} isDisabled={revoke.isPending}>
              Disconnect terminal
            </Button>
          </Section>
        ))
      )}
      {revoke.isError && <ErrorState error={revoke.error} />}
    </Page>
  );
}
