/** The project team's preview, opt-in sharing channels and private review feedback. */
import { useAddressParams } from "@/general/frontend/navigation/addresses";
import { StatusMark } from "@/general/frontend/ui/display/Chips";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { api, transientReadFailure } from "@/general/frontend/backend_api/client";
import type { SharingState } from "@/general/frontend/backend_api/types";
import { Disclosure } from "@/general/frontend/ui/collections/Disclosure";
import { Button } from "@/general/frontend/ui/controls/Button";
import { Link } from "@/general/frontend/ui/controls/Link";
import { TextField } from "@/general/frontend/ui/forms/fields";
import { Inline, Stack } from "@/general/frontend/ui/layout/Layout";
import { Section } from "@/general/frontend/ui/layout/Section";
import { Page } from "@/general/frontend/ui/layout/Page";
import { RefreshNotice, ErrorState, Loading } from "@/general/frontend/ui/layout/States";
import { Text } from "@/general/frontend/ui/layout/Text";
import { ScreenHeader } from "@/general/frontend/ui/screen/ScreenHeader";
import { ProfilePreview } from "./profile/ProfilePreview";
import { directoryHref, personaHref, personasHref } from "./links";

/** All actions confirm the preview version so concurrent research cannot change a share silently. */
export function SharingScreen() {
  const { project = "", persona = "" } = useAddressParams();
  const [publisher, setPublisher] = useState("");
  const cache = useQueryClient();
  const queryKey = ["sharing", project, persona];
  const query = useQuery({ queryKey, queryFn: () => api.sharing(project, persona) });
  const change = useMutation({
    mutationFn: async (action: "revoke" | "link" | "submit") => {
      if (action === "revoke") {
        await api.revoke(project, persona);
        return null;
      }
      return api.share(project, persona, action, {
        publisher: publisher.trim(),
        snapshot_version: query.data!.preview.snapshot_version,
      });
    },
    onSuccess: async (data) => {
      await cache.cancelQueries({ queryKey, exact: true });
      if (data) {
        cache.setQueryData(queryKey, data);
        return;
      }
      cache.setQueryData<SharingState>(queryKey, (current) => current && { ...current, share_token: null });
      await cache.invalidateQueries({ queryKey, exact: true });
    },
  });
  const s = query.data;
  const disabled = change.isPending || !publisher.trim();
  return (
    <Page>
      {s && transientReadFailure(query.error) && <RefreshNotice query={query} />}
      {query.isError && (!s || !transientReadFailure(query.error)) ? (
        <ErrorState error={query.error} onRetry={() => void query.refetch()} />
      ) : !s ? (
        <Loading layout="detail" label="Loading persona details" />
      ) : (
        <>
          <ScreenHeader
            title={`Share ${s.preview.name}`}
            explain="Review the profile and evidence below before sharing with other signed-in users."
            trail={[
              { label: "Personas", href: personasHref(project) },
              { label: s.preview.name, href: personaHref(project, persona) },
            ]}
          />
          <Section title="Sharing" card>
            <Stack gap="md">
              <Inline>
                <StatusMark tone="neutral">{s.share_token ? "Unlisted link active" : "No unlisted link"}</StatusMark>
                <StatusMark tone={s.listing_id ? "holds" : "neutral"}>
                  {s.listing_id
                    ? "Listed in directory"
                    : s.pending
                      ? "Awaiting directory review"
                      : "Not listed in directory"}
                </StatusMark>
              </Inline>
              <TextField label="Publisher display name" value={publisher} onChange={setPublisher} maxLength={100} />
              <Inline>
                {s.share_token ? (
                  <>
                    <Link href={directoryHref(s.share_token)} iconEnd="forward">
                      Open unlisted link
                    </Link>
                    <Button onPress={() => change.mutate("revoke")} isDisabled={change.isPending}>
                      Revoke link
                    </Button>
                  </>
                ) : (
                  <Button onPress={() => change.mutate("link")} isDisabled={disabled}>
                    Create unlisted link
                  </Button>
                )}
                <Button
                  onPress={() => change.mutate("submit")}
                  isDisabled={disabled || !s.preview.research?.claims.length}
                >
                  Submit to directory
                </Button>
                {s.listing_id && (
                  <Link href={directoryHref(s.listing_id)} iconEnd="forward">
                    Open approved listing
                  </Link>
                )}
              </Inline>
              {s.share_token && (
                <TextField
                  label="Unlisted URL"
                  isReadOnly
                  value={new URL(directoryHref(s.share_token), window.location.origin).href}
                />
              )}
              {s.pending && (
                <>
                  <Text>Awaiting directory review.</Text>
                  <Disclosure title="View submitted version">
                    <ProfilePreview profile={s.pending} />
                  </Disclosure>
                </>
              )}
              {s.reason && <Text>Reviewer feedback: {s.reason}</Text>}
              {change.isError && <ErrorState error={change.error} />}
            </Stack>
          </Section>
          <Section title="What others will see">
            <ProfilePreview profile={{ ...s.preview, publisher: publisher.trim() }} />
          </Section>
        </>
      )}
    </Page>
  );
}
