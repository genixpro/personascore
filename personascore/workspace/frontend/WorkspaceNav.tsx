/**
 * The workspace's links in the app's sidebar, under a "Workspace" label: one per organisation the user belongs to,
 * each opening that organisation's projects, shown outside a project (inside one, the project switcher leads back to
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
import { orgHref } from "./links";

/** The sidebar links to each organisation's projects. Renders nothing until the user's organisations are known. */
export function WorkspaceNav() {
  // The same query the screens use, so the sidebar costs no request of its own. A failure is not shown here: the
  // screen beside the sidebar reports it, with a retry.
  const me = useQuery({ queryKey: keys.me, queryFn: api.me, refetchOnWindowFocus: "always" });
  const orgs = me.data?.orgs ?? [];
  // Inside a project the project switcher (general/frontend/ProjectNav.tsx) holds the way back to the projects, above
  // the project, where the level it leads to belongs; a second link below the project's pages would invert that.
  const inProject = useMatch("/p/:project/*") !== null;
  const inWorkspaceSection = useMatch("/o/:org/:section/*") !== null;
  const links = orgs.map((org) => (
    <Fragment key={org.id}>
      {!inProject && (
        <NavItem href={orgHref(org.url_segment ?? org.id)} end className="side-link">
          <UiGlyph name="briefcase" />
          {/* With one organisation its name adds nothing, so the link says what is behind it; with several, the
            name is what tells them apart. */}
          <span>{orgs.length === 1 ? "Projects" : org.name}</span>
        </NavItem>
      )}
      <NavItem href={`/o/${org.url_segment ?? org.id}/settings/members`} className="side-link">
        <UiGlyph name="team" />
        <span>{orgs.length === 1 ? "Team" : `${org.name} team`}</span>
      </NavItem>
      <NavItem href={`/o/${org.url_segment ?? org.id}/judges`} className="side-link">
        <UiGlyph name="chart" />
        <span>{orgs.length === 1 ? "Judges" : `${org.name} Judges`}</span>
      </NavItem>
      <NavItem href={`/o/${org.url_segment ?? org.id}/billing`} className="side-link">
        <UiGlyph name="chart" />
        <span>{orgs.length === 1 ? "Billing & usage" : `${org.name} billing & usage`}</span>
      </NavItem>
      {org.manage_api_keys && (
        <>
          <NavItem href={`/o/${org.url_segment ?? org.id}/settings/api-keys`} className="side-link">
            <UiGlyph name="key" />
            <span>{orgs.length === 1 ? "API keys" : `${org.name} API keys`}</span>
          </NavItem>
          <NavItem href={`/o/${org.url_segment ?? org.id}/settings/agent-connections`} className="side-link">
            <UiGlyph name="team" />
            <span>{orgs.length === 1 ? "Agent connections" : `${org.name} agent connections`}</span>
          </NavItem>
        </>
      )}
    </Fragment>
  ));
  if (orgs.length === 0) return null;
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
