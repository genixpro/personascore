/** Workspace balance, prepaid pack checkout, and score history. */
import { useAddressParams } from "@/general/frontend/navigation/addresses";
import { useMutation, useQuery } from "@tanstack/react-query";
import { useRef, useState } from "react";
import { useSearchParams } from "react-router";
import { transientReadFailure, api, errorMessage } from "@/general/frontend/backend_api/client";
import { Button } from "@/general/frontend/ui/controls/Button";
import { Link } from "@/general/frontend/ui/controls/Link";
import { Columns, Grid, Stack } from "@/general/frontend/ui/layout/Layout";
import { Panel } from "@/general/frontend/ui/layout/Panel";
import { Page } from "@/general/frontend/ui/layout/Page";
import { Section } from "@/general/frontend/ui/layout/Section";
import { Empty, RefreshNotice, Loading, ErrorState } from "@/general/frontend/ui/layout/States";
import { Heading, Text } from "@/general/frontend/ui/layout/Text";
import { Stat } from "@/general/frontend/ui/display/Stat";
import { ScreenHeader } from "@/general/frontend/ui/screen/ScreenHeader";
import { Cell, Column, Row, Table, TableBody, TableHeader } from "@/general/frontend/ui/collections/Table";
import { formatDate } from "@/general/frontend/ui/display/format";
import { activityDetail, activityTitle, signedCredits } from "./creditActivity";

const dollars = new Intl.NumberFormat("en-US", { style: "currency", currency: "USD" });

/** Accept only scoring routes, while keeping the selected cards and draft parameters in their original order. */
function scoringReturn(candidate: string | null): string | null {
  if (!candidate) return null;
  const queryStart = candidate.indexOf("?");
  if (queryStart < 0) return null;
  const path = candidate.slice(0, queryStart);
  const query = new URLSearchParams(candidate.slice(queryStart + 1));
  const panel = /^\/p\/[\w-]+\/scorecards$/.test(path) && query.get("panel") === "1";
  const scorecard = /^\/p\/[\w-]+\/scorecards\/[\w-]+(?:@[\w-]+)?$/.test(path) && query.get("tab") === "score";
  return panel || scorecard ? candidate : null;
}

/** Only a credited purchase ends the pending state after a Checkout return. */
export function BillingScreen() {
  const { workspace = "" } = useAddressParams();
  const [params] = useSearchParams();
  const purchase = params.get("purchase");
  const cart = params.get("cart") === "credits";
  // Stripe returns to workspace billing on success or cancellation. Keep this tab's scoring draft across that trip.
  const storageKey = `scoring-return:${workspace}`;
  const returnTo = scoringReturn(cart ? params.get("return") : sessionStorage.getItem(storageKey));
  const [before, setBefore] = useState<number>();
  const query = useQuery({
    queryKey: ["workspace", workspace, "billing", purchase, before],
    queryFn: () => api.billing(workspace, purchase, before),
    refetchInterval: (q) => (purchase && !q.state.data?.confirmed ? 2500 : false),
  });
  const attempt = useRef<{ pack: string; id: string } | null>(null);
  const buy = useMutation({
    mutationFn: (pack: string) => {
      if (attempt.current?.pack !== pack) attempt.current = { pack, id: crypto.randomUUID() };
      return api.checkout(workspace, pack, attempt.current.id);
    },
    onSuccess: (result) => {
      if (cart && returnTo) sessionStorage.setItem(storageKey, returnTo);
      else sessionStorage.removeItem(storageKey);
      window.location.assign(result.url);
    },
  });
  const wallet = query.data;
  if (query.isError && (!query.data || !transientReadFailure(query.error)))
    return (
      <Page>
        {/* The frame and title stay in every state, so a founder still sees where they are (visual-system.md). */}
        <ScreenHeader title={cart ? "Choose a credit pack" : "Workspace billing"} />
        <ErrorState title="Billing could not be loaded" error={query.error} onRetry={() => void query.refetch()} />
      </Page>
    );
  const heading = (
    <ScreenHeader
      title={cart ? "Choose a credit pack" : "Workspace billing"}
      explain={wallet?.checkout_mode === "test" ? "Stripe sandbox · Test purchases only" : undefined}
      // Billing is reached from a checkout on Scoring, or from the workspace's projects; the trail leads back there.
      trail={[
        returnTo
          ? { label: "Scoring", href: returnTo, onPress: () => sessionStorage.removeItem(storageKey) }
          : { label: "Projects", href: `/w/${workspace}` },
      ]}
    />
  );
  if (!wallet)
    return (
      <Page>
        {heading}
        <Loading layout="detail" label="Loading billing" />
      </Page>
    );
  const packs =
    wallet.checkout_mode === "disabled" ? (
      <Section title={cart ? "Available packs" : "Buy credits"}>
        <Text tone="muted">Score purchases are unavailable.</Text>
      </Section>
    ) : (
      <Section
        title={cart ? "Available packs" : "Buy credits"}
        note={wallet.owner ? undefined : "Ask a workspace owner to buy credits."}
      >
        <Grid min="xs" gap="sm">
          {wallet.packs.map((pack) => (
            <Panel key={pack.id}>
              <Stack gap="sm" align="start">
                <Heading level={3}>{Number(pack.credits).toLocaleString()} credits</Heading>
                <Stack gap="2xs">
                  <Text size="xl" weight="semibold">
                    {dollars.format(pack.cents / 100)}
                  </Text>
                  <Text size="sm" tone="muted">
                    USD · {pack.cents / Number(pack.credits)}¢ per credit
                  </Text>
                </Stack>
                {wallet.owner && (
                  <Button
                    aria-label={`Buy pack of ${Number(pack.credits).toLocaleString()} credits`}
                    isDisabled={buy.isPending}
                    onPress={() => buy.mutate(pack.id)}
                  >
                    Buy pack
                  </Button>
                )}
              </Stack>
            </Panel>
          ))}
        </Grid>
        {buy.isError && <Text role="alert">{errorMessage(buy.error)}</Text>}
      </Section>
    );
  return (
    <Page>
      <RefreshNotice query={query} />
      {heading}
      {/* The balance leads, as the view's one featured surface, with the packs that top it up beside it. In the
          cart (a shortfall sent the person here) the packs are the whole screen. */}
      {wallet.billing_mode === "unmetered" ? (
        <Text>This installation uses your configured provider.</Text>
      ) : cart ? (
        packs
      ) : (
        <Columns layout="1:2" collapse="md">
          <Section title="Balance">
            <Stat
              featured
              label="Credits available"
              value={Number(wallet.balance_credits).toLocaleString()}
              note={
                <>
                  {wallet.free_research
                    ? "Your first persona research is free."
                    : "The free research allowance is in use or redeemed."}
                  {purchase && (
                    <Text as="span" role="status">
                      {" "}
                      {wallet.confirmed ? "Purchase credited." : "Waiting for payment confirmation…"}
                    </Text>
                  )}
                </>
              }
            />
          </Section>
          {packs}
        </Columns>
      )}
      {!cart && (
        <Section
          title="Billing history"
          actions={
            <>
              {before !== undefined && (
                <Button size="sm" variant="quiet" onPress={() => setBefore(undefined)}>
                  Latest activity
                </Button>
              )}
              {wallet.history.length === 100 && (
                <Button size="sm" onPress={() => setBefore(wallet.history.at(-1)?.sequence)}>
                  Older activity
                </Button>
              )}
            </>
          }
        >
          {wallet.history.length === 0 ? (
            <Empty title="No activity yet">Each job and what it cost, and every pack bought, appear here.</Empty>
          ) : (
            // The table is the card's only content, so the card's edge is its frame (visual-system.md, Table).
            <Panel padding="none">
              <Table aria-label="Billing history">
                <TableHeader>
                  <Column isRowHeader>Activity</Column>
                  <Column className="num">Credits</Column>
                </TableHeader>
                <TableBody items={wallet.history}>
                  {(row) => (
                    <Row id={row.sequence}>
                      <Cell>
                        <div>{activityTitle(row)}</div>
                        {/* Two columns at every width: the project, date and cost explanation share one muted line,
                            so the table never overflows a phone. */}
                        <Text size="sm" tone="muted">
                          {row.project_id && (
                            <>
                              {row.project_name ? (
                                <Link href={`/p/${row.project_id}`}>{row.project_name}</Link>
                              ) : (
                                "Deleted project"
                              )}
                              {" · "}
                            </>
                          )}
                          {formatDate(row.created_at)}
                          {activityDetail(row) && ` · ${activityDetail(row)}`}
                        </Text>
                      </Cell>
                      <Cell className="num fig">{signedCredits(Number(row.credit_change))}</Cell>
                    </Row>
                  )}
                </TableBody>
              </Table>
            </Panel>
          )}
        </Section>
      )}
    </Page>
  );
}
