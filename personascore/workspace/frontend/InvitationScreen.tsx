/** Review an email-bound invitation after signing in at its original URL. */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useNavigate, useParams } from "react-router";
import { useSession } from "@/general/frontend/auth/AuthProvider";
import { api, keys } from "@/general/frontend/backend_api/client";
import { Button } from "@/general/frontend/ui/controls/Button";
import { FormCard } from "@/general/frontend/ui/forms/FormCard";
import { Stack } from "@/general/frontend/ui/layout/Layout";
import { Page } from "@/general/frontend/ui/layout/Page";
import { Section } from "@/general/frontend/ui/layout/Section";
import { ErrorState, Loading } from "@/general/frontend/ui/layout/States";
import { ScreenHeader } from "@/general/frontend/ui/screen/ScreenHeader";
import { Text } from "@/general/frontend/ui/layout/Text";
import { workspaceHref } from "./links";

/** Only pressing Join grants access. Switching accounts preserves the link through sign-in. */
export function InvitationScreen() {
  const { token = "" } = useParams();
  const session = useSession();
  const cache = useQueryClient();
  const navigate = useNavigate();
  const preview = useQuery({
    queryKey: ["invitation", token, session.user_id],
    queryFn: () => api.previewInvitation(token),
    retry: false,
  });
  // Mailbox verification and joining are separate user gestures.
  const verification = useMutation({
    mutationFn: async () => {
      await session.verifyEmail?.();
    },
  });
  const join = useMutation({
    mutationFn: () => api.joinWorkspace(token),
    onSuccess: async (workspace) => {
      await cache.invalidateQueries({ queryKey: keys.me });
      void navigate(workspaceHref(workspace.workspace_id), { replace: true });
    },
  });
  // Joining is the screen's one action, in a FormCard; the account card below lets a wrong account switch.
  return (
    <Page>
      <ScreenHeader title={preview.data ? `Join ${preview.data.name}?` : "Workspace invitation"} />
      {preview.isPending ? (
        <Loading compact label="Loading invitation" />
      ) : preview.isError ? (
        <ErrorState error={preview.error} title="Invitation unavailable" />
      ) : (
        <FormCard
          aria-label="Join workspace"
          onSubmit={(event) => {
            event.preventDefault();
            if (!join.isPending) join.mutate();
          }}
          actions={
            <Button type="submit" variant="pri" isPending={join.isPending}>
              Join workspace
            </Button>
          }
        >
          <Text>
            Members can edit every current and future project and use workspace credits for research and scoring.
          </Text>
          {join.isError && <ErrorState error={join.error} title="Could not join workspace" />}
        </FormCard>
      )}
      {/* The account the invitation is checked against, and the ways to change it when it is the wrong one. */}
      <Section title="Your account" card>
        <Stack gap="sm" align="start">
          <Text>Signed in as {session.email ?? session.user_id}</Text>
          {preview.isError && session.verifyEmail && (
            <Button
              isPending={verification.isPending}
              isDisabled={verification.isSuccess}
              onPress={() => verification.mutate()}
            >
              Send verification email
            </Button>
          )}
          {verification.isSuccess && (
            <Text>Check your inbox to verify your address, then sign in again using this invitation.</Text>
          )}
          {verification.isError && <ErrorState title="Could not send verification email" error={verification.error} />}
          {session.signOut && (
            <Button variant="quiet" onPress={() => void session.signOut?.()}>
              Switch account
            </Button>
          )}
        </Stack>
      </Section>
    </Page>
  );
}
