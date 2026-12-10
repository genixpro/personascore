/**
 * Choosing a saved committee as a scorecard's judges (personas/frontend/Committees.tsx defines them). Behind the
 * `committees` flag, which its callers check.
 */
import { useQuery } from "@tanstack/react-query";
import { api, keys, transientReadFailure } from "@/general/frontend/backend_api/client";
import { Link } from "@/general/frontend/ui/controls/Link";
import { Select } from "@/general/frontend/ui/forms/fields";
import { Inline, Stack } from "@/general/frontend/ui/layout/Layout";
import { Empty, ErrorState, Loading, RefreshNotice } from "@/general/frontend/ui/layout/States";
import { newCommitteeHref, personasHref } from "@/personas/frontend/links";

/**
 * The project's saved committees to choose from, and, with `returnTo`, a way to make one: the new committee's form
 * sends the founder back there with it chosen. Shared by the wizard, whose draft survives the trip, and the card's
 * editor, whose unsaved edits would not, so it gives no `returnTo`.
 */
export function CommitteeChoice({
  projectId,
  value,
  onChange,
  returnTo,
}: {
  projectId: string;
  value: string | null;
  onChange: (committee: string) => void;
  returnTo?: string;
}) {
  const query = useQuery({ queryKey: keys.committees(projectId), queryFn: () => api.committees(projectId) });
  const create = returnTo && (
    <Link button="sec" size="sm" href={newCommitteeHref(projectId, returnTo)}>
      New committee
    </Link>
  );
  if (query.isPending) return <Loading compact label="Loading committees" />;
  if (!query.data || (query.error && !transientReadFailure(query.error)))
    return <ErrorState error={query.error} onRetry={() => void query.refetch()} />;
  // A committee with no one left on it cannot judge, so it is not offered.
  const usable = query.data.filter(
    (c) => c.members.length > 0 && c.members.every((m) => m.available || m.persona_ref?.kind !== "shared"),
  );
  const unavailable = query.data.filter((c) => c.members.some((m) => !m.available && m.persona_ref?.kind === "shared"));
  const update = unavailable.length > 0 && (
    <Link href={personasHref(projectId)}>Update committees with unavailable shared personas</Link>
  );
  if (usable.length === 0) {
    return (
      <>
        <RefreshNotice query={query} />
        <Empty title="No committees yet" action={create || undefined}>
          Choose a committee with at least one available member.
        </Empty>
        {update}
      </>
    );
  }
  return (
    <Stack gap="sm">
      <RefreshNotice query={query} />
      <Select
        label="Committee"
        options={usable.map((c) => ({ id: c.id, label: `${c.name} · ${c.members.map((m) => m.name).join(", ")}` }))}
        value={usable.some((c) => c.id === value) ? value : null}
        onChange={(key) => onChange(String(key))}
        placeholder="Choose a committee"
      />
      {create && <Inline>{create}</Inline>}
      {update}
    </Stack>
  );
}
