/**
 * Who is in the workspace: one list of members and pending invitations, led by the row that invites someone
 * (docs/design/v1.md#team). The API checks every management action.
 */
import { useAddressParams } from "@/general/frontend/navigation/addresses";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { useNavigate } from "react-router";
import { transientReadFailure, api, keys } from "@/general/frontend/backend_api/client";
import type { TeamView } from "@/general/frontend/backend_api/types";
import { AddTile } from "@/general/frontend/ui/controls/AddTile";
import { Button } from "@/general/frontend/ui/controls/Button";
import { Item, ItemList, type ItemProps } from "@/general/frontend/ui/collections/ItemList";
import { Avatar } from "@/general/frontend/ui/display/Avatar";
import { StatusMark } from "@/general/frontend/ui/display/Chips";
import { TextField } from "@/general/frontend/ui/forms/fields";
import { Page } from "@/general/frontend/ui/layout/Page";
import { RefreshNotice, ErrorState, Loading } from "@/general/frontend/ui/layout/States";
import { ScreenHeader } from "@/general/frontend/ui/screen/ScreenHeader";
import { ConfirmDialog } from "@/general/frontend/ui/overlays/ConfirmDialog";
import { FormDialog } from "@/general/frontend/ui/overlays/FormDialog";
import { MenuItem, RowMenu } from "@/general/frontend/ui/overlays/Menu";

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

type Person = TeamView["members"][number];
type Invitation = TeamView["invitations"][number];

/** A change that waits for a yes: the question, what it does to the person, and the button that does it. */
interface Action {
  title: string;
  label: string;
  detail: string;
  /** Giving someone a role is routine; taking access away is not. */
  variant: "pri" | "danger";
  run: () => Promise<void>;
}

/** Derive privileges and membership from the current server response; only the open dialog is local. */
function Team({ workspace, team }: { workspace: string; team: TeamView }) {
  const [form, setForm] = useState<"invite" | "rename" | null>(null);
  const [confirmation, setConfirmation] = useState<Action | null>(null);
  const [notice, setNotice] = useState("");
  const navigate = useNavigate();
  const cache = useQueryClient();
  // Refresh both the roster and the workspace navigation after any role, membership or name change.
  const refresh = () =>
    Promise.all([
      cache.invalidateQueries({ queryKey: ["team", workspace] }),
      cache.invalidateQueries({ queryKey: keys.me }),
    ]);
  const change = useMutation({
    mutationFn: (run: () => Promise<void>) => run(),
    onMutate: () => setNotice(""),
    onSettled: async () => {
      setConfirmation(null);
      await refresh();
    },
  });
  const open = (next: "invite" | "rename") => {
    // An earlier action's outcome is not about this form.
    change.reset();
    setNotice("");
    setForm(next);
  };
  const announceDelivery = (invite: Invitation) =>
    setNotice(
      invite.delivery === "sent"
        ? `Invitation sent to ${invite.email}.`
        : "Email could not be sent. Copy the invitation link or resend it.",
    );
  // The API refuses to leave a workspace without an owner; the last one is offered no way to try.
  const owners = team.members.filter((person) => person.role === "owner").length;

  const changeRole = (person: Person): Action => {
    const owner = person.role === "owner";
    return {
      title: owner ? `Make ${person.label} a member?` : `Make ${person.label} an owner?`,
      label: owner ? "Make member" : "Make owner",
      detail: owner
        ? `${person.label} will keep project access and lose owner permissions.`
        : `${person.label} will be able to manage the team, purchases, API keys, and agent connections.`,
      variant: owner ? "danger" : "pri",
      run: () => api.changeRole(workspace, person.user_id, owner ? "member" : "owner"),
    };
  };
  const removePerson = (person: Person): Action => {
    const self = person.user_id === team.user_id;
    return {
      title: self ? `Leave ${team.name}?` : `Remove ${person.label}?`,
      label: self ? "Leave workspace" : "Remove member",
      detail: `${self ? "You" : person.label} will lose access to every project in ${team.name}.`,
      variant: "danger",
      run: async () => {
        await api.removeMember(workspace, person.user_id);
        if (self) {
          // Home redirects based on /me. Refresh it before redirecting a departing founder.
          await cache.query({ queryKey: keys.me, queryFn: api.me, staleTime: 0 });
          cache.removeQueries({ type: "inactive" });
          void navigate("/", { replace: true });
        }
      },
    };
  };

  /** What the viewer may do to this person: owners manage everyone, and anyone else can only leave. */
  const personActions = (person: Person): Pick<ItemProps, "actions" | "menu"> => {
    if (person.role === "owner" && owners === 1) return {};
    const remove = removePerson(person);
    if (!team.owner)
      return {
        actions: person.user_id === team.user_id && (
          <Button size="sm" variant="quiet" onPress={() => setConfirmation(remove)}>
            {remove.label}
          </Button>
        ),
      };
    const role = changeRole(person);
    return {
      menu: (
        <RowMenu label={`Actions for ${person.label}`}>
          <MenuItem onAction={() => setConfirmation(role)}>{role.label}</MenuItem>
          <MenuItem onAction={() => setConfirmation(remove)}>{remove.label}</MenuItem>
        </RowMenu>
      ),
    };
  };

  return (
    <Page>
      <ScreenHeader
        title="Team"
        explain={`Who can work in ${team.name}, and who manages it.`}
        secondary={team.owner && <Button onPress={() => open("rename")}>Rename workspace</Button>}
      />
      {notice && <p role="status">{notice}</p>}
      {change.isError && <ErrorState error={change.error} title="Team action failed" />}
      <ItemList aria-label="Team">
        {team.owner && (
          <AddTile view="list" onPress={() => open("invite")}>
            Invite a teammate
          </AddTile>
        )}
        {team.members.map((person) => {
          const self = person.user_id === team.user_id;
          const owner = person.role === "owner";
          const email = person.email && person.email !== person.label ? person.email : null;
          // Said only when there is someone to promote; alone, there is nothing to step down from.
          const last = self && owner && owners === 1 && team.members.length > 1;
          return (
            <Item
              key={person.user_id}
              lead={<Avatar name={person.label} />}
              title={`${person.label}${self ? " (you)" : ""}`}
              status={<StatusMark tone="neutral">{owner ? "Owner" : "Member"}</StatusMark>}
              meta={
                (email ?? last) ? (
                  <>
                    {email && <div>{email}</div>}
                    {last && <div>Make someone else an owner before you step down or leave.</div>}
                  </>
                ) : undefined
              }
              {...personActions(person)}
            />
          );
        })}
        {/* The API sends invitations to owners only. A failed email can still be shared as a link. */}
        {team.invitations.map((invite) => (
          <Item
            key={invite.token}
            lead={<Avatar name={invite.email} pending />}
            title={invite.email}
            status={
              invite.delivery === "failed" ? (
                <StatusMark tone="not-hold">Email failed</StatusMark>
              ) : (
                <StatusMark tone="open">Invited</StatusMark>
              )
            }
            meta={INVITATION_STATE[invite.delivery]}
            actions={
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
            }
            menu={
              <RowMenu label={`Actions for ${invite.email}`}>
                <MenuItem
                  isDisabled={change.isPending}
                  onAction={() =>
                    change.mutate(async () => announceDelivery(await api.inviteTeammate(workspace, invite.email)))
                  }
                >
                  Resend email
                </MenuItem>
                <MenuItem
                  onAction={() =>
                    setConfirmation({
                      title: "Revoke invitation?",
                      label: "Revoke invitation",
                      detail: `The invitation for ${invite.email} will stop working.`,
                      variant: "danger",
                      run: () => api.revokeInvitation(workspace, invite.token),
                    })
                  }
                >
                  Revoke invitation
                </MenuItem>
              </RowMenu>
            }
          />
        ))}
      </ItemList>
      {form === "invite" && (
        <InviteDialog
          workspace={workspace}
          onClose={() => setForm(null)}
          onInvited={(invite) => {
            announceDelivery(invite);
            void refresh();
          }}
        />
      )}
      {form === "rename" && (
        <RenameDialog
          workspace={workspace}
          current={team.name}
          onClose={() => setForm(null)}
          onRenamed={() => void refresh()}
        />
      )}
      {confirmation && (
        <ConfirmDialog
          isOpen
          onOpenChange={() => setConfirmation(null)}
          title={confirmation.title}
          confirmLabel={confirmation.label}
          variant={confirmation.variant}
          isPending={change.isPending}
          onConfirm={() => change.mutate(confirmation.run)}
        >
          {confirmation.detail}
        </ConfirmDialog>
      )}
    </Page>
  );
}

/** Where an invitation stands, under the address it went to. */
const INVITATION_STATE: Record<Invitation["delivery"], string> = {
  pending: "Sending the email",
  sent: "Email sent. They have not joined yet.",
  failed: "Copy the link and send it yourself, or resend the email.",
};

/** Ask for the address. A refusal stays in the dialog; an invitation whose email failed still counts as made. */
function InviteDialog({
  workspace,
  onClose,
  onInvited,
}: {
  workspace: string;
  onClose: () => void;
  onInvited: (invite: Invitation) => void;
}) {
  const [email, setEmail] = useState("");
  // Its own mutation, so a refusal shows here and not as a failed action on the page behind.
  const invite = useMutation({
    mutationFn: () => api.inviteTeammate(workspace, email),
    onSuccess: (sent) => {
      onInvited(sent);
      onClose();
    },
  });
  return (
    <FormDialog
      title="Invite a teammate"
      submitLabel="Send invitation"
      onClose={onClose}
      onSubmit={() => invite.mutate()}
      isPending={invite.isPending}
      error={invite.error}
    >
      <TextField
        type="email"
        label="Teammate email"
        description="Members can edit every project in this workspace and use its credits."
        value={email}
        onChange={setEmail}
        isRequired
        autoFocus
      />
    </FormDialog>
  );
}

/** Change the name members and invitees see, starting from the current one. */
function RenameDialog({
  workspace,
  current,
  onClose,
  onRenamed,
}: {
  workspace: string;
  current: string;
  onClose: () => void;
  onRenamed: () => void;
}) {
  // Read once: a background refresh of the roster must not replace what is being typed.
  const [name, setName] = useState(current);
  const rename = useMutation({
    mutationFn: () => api.renameWorkspace(workspace, name.trim()),
    onSuccess: () => {
      onRenamed();
      onClose();
    },
  });
  return (
    <FormDialog
      title="Rename workspace"
      submitLabel="Save name"
      onClose={onClose}
      onSubmit={() => rename.mutate()}
      isSubmitDisabled={!name.trim() || name.trim() === current}
      isPending={rename.isPending}
      error={rename.error}
    >
      <TextField label="Workspace name" value={name} onChange={setName} isRequired maxLength={120} autoFocus />
    </FormDialog>
  );
}
