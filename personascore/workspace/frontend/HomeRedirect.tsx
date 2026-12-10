/**
 * The app's root address (`/`): it has no page of its own and sends the signed-in user to the projects of their
 * first workspace. Everyone has at least one, because the API creates a personal workspace the first time
 * it is asked who the user is.
 */
import { useQuery } from "@tanstack/react-query";
import { Navigate } from "react-router";
import { api, keys } from "@/general/frontend/backend_api/client";
import { Page } from "@/general/frontend/ui/layout/Page";
import { ErrorState, Loading } from "@/general/frontend/ui/layout/States";
import { workspaceHref } from "./links";

/** Loads the user's workspaces, then redirects to the first one's projects. */
export function HomeRedirect() {
  const me = useQuery({ queryKey: keys.me, queryFn: api.me });
  if (me.isPending) {
    return (
      <Page>
        <Loading compact label="Opening your projects" />
      </Page>
    );
  }
  // No workspace would leave nowhere to go; the API promises one, so an empty list is reported as a failure
  // to retry rather than sending the user to an address that cannot exist.
  const first = me.data?.workspaces[0];
  if (!first) {
    return (
      <Page>
        <ErrorState title="Your projects could not be opened" error={me.error} onRetry={() => void me.refetch()} />
      </Page>
    );
  }
  // `replace`, so `/` does not stay in history and Back does not bounce through this redirect again.
  return <Navigate to={workspaceHref(first.url_segment ?? first.id)} replace />;
}
