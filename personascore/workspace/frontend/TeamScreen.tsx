/** The workspace roster, invitations and ownership controls. The API checks every management action. */
import { useAddressParams } from "@/general/frontend/navigation/addresses";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { useNavigate } from "react-router";
import { transientReadFailure, api, keys } from "@/general/frontend/backend_api/client";
import type { TeamView } from "@/general/frontend/backend_api/types";
import { Button } from "@/general/frontend/ui/controls/Button";
import { Item, ItemList } from "@/general/frontend/ui/collections/ItemList";
import { StatusMark } from "@/general/frontend/ui/display/Chips";
import { TextField } from "@/general/frontend/ui/forms/fields";
import { FormCard } from "@/general/frontend/ui/forms/FormCard";
import { Section } from "@/general/frontend/ui/layout/Section";
import { Page } from "@/general/frontend/ui/layout/Page";
import { RefreshNotice, ErrorState, Loading } from "@/general/frontend/ui/layout/States";
import { ScreenHeader } from "@/general/frontend/ui/screen/ScreenHeader";
import { ConfirmDialog } from "@/general/frontend/ui/overlays/ConfirmDialog";

/** Refresh permissions on focus so an owner returning after a handoff sees their current role. */
export function TeamScreen() {
  const { workspace = "" } = useAddressParams();
  const query = useQuery({
    queryKey: ["team", workspace],
    queryFn: () => api.team(workspace),
    refetchOnWindowFocus: "always",
    refetchInterval: 30000,
  });
  if (query.isError && (!query.data || !transientReadFailure(query.error)))
    return (
      <Page>
        {/* The frame and title stay in every state, so a founder still sees where they are (visual-system.md). */}
        <ScreenHeader title="Team" />
        <ErrorState error={query.error} title="Team unavailable" onRetry={() => void query.refetch()} />
      </Page>
    );
  if (!query.data)
    return (
      <Page>
        <ScreenHeader title="Team" />
        <Loading layout="list" label="Loading team" />
      </Page>
    );
  return (
    <>
      <Team key={workspace} workspace={workspace} team={query.data} />
      <RefreshNotice query={query} />
    </>
  );
}

interface Action {
  label: string;
  detail: string;
  run: () => Promise<void>;
}

/** Keep editable fields local and derive privileges and membership from the current server response. */
function Team({ workspace, team }: { workspace: string; team: TeamView }) {
  const [email, setEmail] = useState("");
  const [name, setName] = useState(team.name);
  const [confirmation, setConfirmation] = useState<Action | null>(null);
  const [notice, setNotice] = useState("");
  const navigate = useNavigate();
  const cache = useQueryClient();
  // Refresh both the roster and the workspace navigation after any role or membership change.
  const change = useMutation({
    mutationFn: (run: () => Promise<void>) => run(),
    onMutate: () => setNotice(""),
    onSettled: async () => {
      setConfirmation(null);
      await Promise.all([
        cache.invalidateQueries({ queryKey: ["team", workspace] }),
        cache.invalidateQueries({ queryKey: keys.me }),
      ]);
    },
  });
  // Transport failure leaves the invitation usable via its link.
  const send = async (address: string) => {
    const invite = await api.inviteTeammate(workspace, address);
    setEmail("");
    setNotice(
      invite.delivery === "sent"
        ? "Invitation email sent."
        : "Email could not be sent. Copy the invitation link or resend it.",
    );
  };
  // Disable the final owner actions locally as well as checking the invariant in the database.
  const owners = team.members.filter((person) => person.role === "owner").length;
  return (
    <Page>
      <ScreenHeader title="Team" explain={`Who can work in ${team.name}, and who manages it.`} />
      {notice && <p role="status">{notice}</p>}
      {change.isError && <ErrorState error={change.error} title="Team action failed" />}
      {team.owner && (
        <Section title="Invite a teammate">
          <FormCard
            aria-label="Invite a teammate"
            onSubmit={(event) => {
              event.preventDefault();
              change.mutate(() => send(email));
            }}
            actions={
              <Button type="submit" variant="pri" isPending={change.isPending}>
                Send invitation
              </Button>
            }
          >
            <TextField
              type="email"
              label="Teammate email"
              description="Members can edit every project in this workspace and use its credits."
              value={email}
              onChange={setEmail}
              isRequired
            />
          </FormCard>
        </Section>
      )}
      <Section title="Members" count={team.members.length}>
        <ItemList aria-label="Members">
          {team.members.map((person) => {
            // Everyone can leave. Only owners may change another member’s access.
            const self = person.user_id === team.user_id;
            const owner = person.role === "owner";
            const locked = owner && owners === 1;
            const remove = self ? "Leave workspace" : "Remove member";
            const role = owner ? "Make member" : "Make owner";
            // Role changes and removal both go through the confirmation dialog, which says what the person loses.
            return (
              <Item
                key={person.user_id}
                title={`${person.label}${self ? " (you)" : ""}`}
                status={<StatusMark tone="neutral">{owner ? "Owner" : "Member"}</StatusMark>}
                meta={
                  (person.email && person.email !== person.label) || (locked && self) ? (
                    <>
                      {person.email && person.email !== person.label && <div>{person.email}</div>}
                      {locked && self && <div>Promote another owner before stepping down or leaving.</div>}
                    </>
                  ) : undefined
                }
                actions={
                  <>
                    {team.owner && (
                      <Button
                        size="sm"
                        isDisabled={locked}
                        onPress={() =>
                          setConfirmation({
                            label: role,
                            detail: owner
                              ? `${person.label} will keep project access and lose owner permissions.`
                              : `${person.label} will be able to manage the team, purchases, API keys, and agent connections.`,
                            run: () => api.changeRole(workspace, person.user_id, owner ? "member" : "owner"),
                          })
                        }
                      >
                        {role}
                      </Button>
                    )}
                    {(self || team.owner) && (
                      <Button
                        size="sm"
                        variant="quiet"
                        isDisabled={locked}
                        onPress={() =>
                          setConfirmation({
                            label: remove,
                            detail: `${person.label} will lose access to every project in ${team.name}.`,
                            run: async () => {
                              await api.removeMember(workspace, person.user_id);
                              if (self) {
                                // Home redirects based on /me. Refresh it before redirecting a departing founder.
                                await cache.query({ queryKey: keys.me, queryFn: api.me, staleTime: 0 });
                                cache.removeQueries({ type: "inactive" });
                                void navigate("/", { replace: true });
                              }
                            },
                          })
                        }
                      >
                        {remove}
                      </Button>
                    )}
                  </>
                }
              />
            );
          })}
        </ItemList>
      </Section>
      {/* Owners can recover from delivery failures without giving the recipient an unbound link. */}
      {team.owner && team.invitations.length > 0 && (
        <Section title="Pending invitations" count={team.invitations.length}>
          <ItemList aria-label="Pending invitations">
            {team.invitations.map((invite) => (
              <Item
                key={invite.token}
                title={invite.email}
                status={
                  invite.delivery === "failed" ? (
                    <StatusMark tone="not-hold">Email failed</StatusMark>
                  ) : (
                    <StatusMark tone="neutral">
                      {invite.delivery === "sent" ? "Email sent" : "Sending email"}
                    </StatusMark>
                  )
                }
                actions={
                  <>
                    <Button
                      size="sm"
                      onPress={() =>
                        change.mutate(async () => {
                          await navigator.clipboard.writeText(
                            new URL("/invite/" + invite.token, window.location.origin).href,
                          );
                          setNotice("Invitation link copied.");
                        })
                      }
                    >
                      Copy invitation link
                    </Button>
                    <Button
                      size="sm"
                      isDisabled={change.isPending}
                      onPress={() => change.mutate(() => send(invite.email))}
                    >
                      Resend
                    </Button>
                    <Button
                      size="sm"
                      variant="quiet"
                      onPress={() =>
                        setConfirmation({
                          label: "Revoke invitation",
                          detail: `The invitation for ${invite.email} will stop working.`,
                          run: () => api.revokeInvitation(workspace, invite.token),
                        })
                      }
                    >
                      Revoke
                    </Button>
                  </>
                }
              />
            ))}
          </ItemList>
        </Section>
      )}
      {team.owner && (
        <Section title="Workspace name">
          <FormCard
            aria-label="Workspace name"
            onSubmit={(event) => {
              event.preventDefault();
              change.mutate(() => api.renameWorkspace(workspace, name.trim()));
            }}
            actions={
              <Button type="submit" isDisabled={!name.trim() || name.trim() === team.name || change.isPending}>
                Rename workspace
              </Button>
            }
          >
            <TextField label="Name" value={name} onChange={setName} isRequired maxLength={120} />
          </FormCard>
        </Section>
      )}
      {confirmation && (
        <ConfirmDialog
          isOpen
          onOpenChange={() => setConfirmation(null)}
          title={confirmation.label + "?"}
          confirmLabel={confirmation.label}
          isPending={change.isPending}
          onConfirm={() => change.mutate(confirmation.run)}
        >
          {confirmation.detail}
        </ConfirmDialog>
      )}
    </Page>
  );
}
