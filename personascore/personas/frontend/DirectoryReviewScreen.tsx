/** Moderators inspect each frozen version and confirm a decision against that version. */
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { useSearchParams } from "react-router";
import { transientReadFailure, api } from "@/general/frontend/backend_api/client";
import type { ReviewItem, ReviewRequest } from "@/general/frontend/backend_api/types";
import { PersonaChip, StatusMark } from "@/general/frontend/ui/display/Chips";
import { Disclosure } from "@/general/frontend/ui/collections/Disclosure";
import { Button } from "@/general/frontend/ui/controls/Button";
import { TextField } from "@/general/frontend/ui/forms/fields";
import { Inline, Stack } from "@/general/frontend/ui/layout/Layout";
import { Page } from "@/general/frontend/ui/layout/Page";
import { RefreshNotice, Empty, ErrorState, Loading } from "@/general/frontend/ui/layout/States";
import { ScreenHeader } from "@/general/frontend/ui/screen/ScreenHeader";
import { personasHref } from "./links";
import { ProfilePreview } from "./profile/ProfilePreview";

/** Keep feedback tied to the displayed version even when another reviewer acts. */
function Review({ item }: { item: ReviewItem }) {
  const [reason, setReason] = useState("");
  const cache = useQueryClient();
  const decision = useMutation({
    mutationFn: (action: ReviewRequest["decision"]) =>
      api.review(item.id, { decision: action, snapshot_version: item.snapshot_version, reason }),
    onSuccess: async () => {
      await Promise.all(
        [["directory-review"], ["directory"], ["directory-entry", item.id], ["sharing"]].map((queryKey) =>
          cache.invalidateQueries({ queryKey }),
        ),
      );
    },
  });
  return (
    <Disclosure
      title={
        <Inline as="span">
          <PersonaChip character={item.character} name={item.name} />
          <StatusMark tone={item.status === "pending" ? "open" : "holds"}>{item.status}</StatusMark>
        </Inline>
      }
    >
      <Stack>
        <ProfilePreview profile={item} />
        <TextField label="Feedback for publisher" value={reason} onChange={setReason} maxLength={1000} />
        <Inline>
          {item.status === "pending" ? (
            <>
              <Button isDisabled={decision.isPending} onPress={() => decision.mutate("approve")}>
                Approve
              </Button>
              <Button isDisabled={!reason.trim() || decision.isPending} onPress={() => decision.mutate("decline")}>
                Decline
              </Button>
            </>
          ) : (
            <Button isDisabled={decision.isPending} onPress={() => decision.mutate("withdraw")}>
              Withdraw listing
            </Button>
          )}
        </Inline>
        {decision.isError && <ErrorState error={decision.error} />}
      </Stack>
    </Disclosure>
  );
}

/** Pending and approved versions can coexist for a listing while its update is being reviewed. */
export function DirectoryReviewScreen() {
  const query = useQuery({ queryKey: ["directory-review"], queryFn: api.reviews });
  // The project whose Personas screen opened the queue, if the address says (directoryReviewHref).
  const from = useSearchParams()[0].get("project");
  return (
    <Page>
      <ScreenHeader
        title="Review directory listings"
        trail={from ? [{ label: "Personas", href: personasHref(from) }] : undefined}
      />
      <RefreshNotice query={query} />
      {query.isPending ? (
        <Loading layout="list" label="Loading directory submissions" />
      ) : !query.data || (query.error && !transientReadFailure(query.error)) ? (
        <ErrorState error={query.error} />
      ) : query.data.length === 0 ? (
        <Empty title="No listings to review" />
      ) : (
        query.data.map((item) => <Review key={item.id + item.status + item.snapshot_version} item={item} />)
      )}
    </Page>
  );
}
