/**
 * The workspace's links in the app's sidebar, under a "Workspace" label: one per workspace the user belongs to,
 * each opening that workspace's projects, shown outside a project (inside one, the project switcher leads back to
 * them), the team roster and billing for all members, and settings each workspace owner can manage. App.tsx hands it to the kit's Shell,
 * which cannot import a module itself.
 */
import { Fragment } from "react";
import { useQuery } from "@tanstack/react-query";
import { useMatch } from "react-router";
import { api, keys } from "@/general/frontend/backend_api/client";
import { Disclosure } from "@/general/frontend/ui/collections/Disclosure";
import { NavItem } from "@/general/frontend/ui/controls/Link";
import { UiGlyph } from "@/general/frontend/ui/display/UiGlyph";
import { workspaceHref } from "./links";

/** The sidebar links to each workspace's projects. Renders nothing until the user's workspaces are known. */
export function WorkspaceNav() {
  // The same query the screens use, so the sidebar costs no request of its own. A failure is not shown here: the
  // screen beside the sidebar reports it, with a retry.
  const me = useQuery({ queryKey: keys.me, queryFn: api.me, refetchOnWindowFocus: "always" });
  const workspaces = me.data?.workspaces ?? [];
  // Inside a project the project switcher (general/frontend/ProjectNav.tsx) holds the way back to the projects, above
  // the project, where the level it leads to belongs; a second link below the project's pages would invert that.
  const inProject = useMatch("/p/:project/*") !== null;
  const inWorkspaceSection = useMatch("/w/:workspace/:section/*") !== null;
  const links = workspaces.map((workspace) => (
    <Fragment key={workspace.id}>
      {!inProject && (
        <NavItem href={workspaceHref(workspace.url_segment ?? workspace.id)} end className="side-link">
          <UiGlyph name="briefcase" />
          {/* With one workspace its name adds nothing, so the link says what is behind it; with several, the
            name is what tells them apart. */}
          <span>{workspaces.length === 1 ? "Projects" : workspace.name}</span>
        </NavItem>
      )}
      <NavItem href={`/w/${workspace.url_segment ?? workspace.id}/settings/members`} className="side-link">
        <UiGlyph name="team" />
        <span>{workspaces.length === 1 ? "Team" : `${workspace.name} team`}</span>
      </NavItem>
      <NavItem href={`/w/${workspace.url_segment ?? workspace.id}/judges`} className="side-link">
        <UiGlyph name="chart" />
        <span>{workspaces.length === 1 ? "Judges" : `${workspace.name} Judges`}</span>
      </NavItem>
      <NavItem href={`/w/${workspace.url_segment ?? workspace.id}/billing`} className="side-link">
        <UiGlyph name="chart" />
        <span>{workspaces.length === 1 ? "Billing & usage" : `${workspace.name} billing & usage`}</span>
      </NavItem>
      {workspace.manage_api_keys && (
        <>
          <NavItem href={`/w/${workspace.url_segment ?? workspace.id}/settings/api-keys`} className="side-link">
            <UiGlyph name="key" />
            <span>{workspaces.length === 1 ? "API keys" : `${workspace.name} API keys`}</span>
          </NavItem>
          <NavItem
            href={`/w/${workspace.url_segment ?? workspace.id}/settings/agent-connections`}
            className="side-link"
          >
            <UiGlyph name="team" />
            <span>{workspaces.length === 1 ? "Agent connections" : `${workspace.name} agent connections`}</span>
          </NavItem>
        </>
      )}
    </Fragment>
  ));
  if (workspaces.length === 0) return null;
  // Crossing into workspace pages reveals the active link. Returning to project work resets the disclosure.
  return (
    <Disclosure
      key={inWorkspaceSection ? "workspace" : "projects"}
      title="Workspace"
      defaultExpanded={inWorkspaceSection}
      triggerClassName="workspace-nav-toggle"
      panelClassName="workspace-nav-links"
    >
      {links}
    </Disclosure>
  );
}
