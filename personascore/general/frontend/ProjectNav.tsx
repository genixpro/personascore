/**
 * The open project's part of the sidebar: a switcher that names the project and opens a menu of the workspace's
 * other projects, and beneath it the project's own pages, indented on a rail so they read as the project's. The same
 * order holds on desktop and in the mobile drawer.
 */
import { useQuery } from "@tanstack/react-query";
import { useMatch } from "react-router";
import { api, keys } from "@/general/frontend/backend_api/client";
import type { ProjectOut } from "@/general/frontend/backend_api/types";
import { useAddressSegment } from "@/general/frontend/navigation/addresses";
import { NavItem } from "@/general/frontend/ui/controls/Link";
import { UiGlyph } from "@/general/frontend/ui/display/UiGlyph";
import { Menu, MenuItem, MenuSection, MenuSeparator } from "@/general/frontend/ui/overlays/Menu";
import { personasHref } from "@/personas/frontend/links";
import { improveHref, scoringHref } from "@/scorecards/frontend/links";
import { workspaceHref, projectHref } from "@/workspace/frontend/links";

/** Draws nothing outside a project: workspace and directory pages have no project to switch from. */
export function ProjectNav() {
  const project = useMatch("/p/:project/*")?.params.project;
  return project ? <ProjectLinks project={project} /> : null;
}

/** The switcher and the project's pages. A run's page, under the old Scoring address, stays inside Scoring. */
function ProjectLinks({ project }: { project: string }) {
  // The same query the overview uses, so the sidebar costs no request of its own once the screen has loaded it.
  const info = useQuery({ queryKey: keys.project(project), queryFn: () => api.project(project) });
  // Scoring opens on the scorecards, so its own link marks those pages; a run's page sits under the old address.
  const run = useMatch("/p/:project/scores/*");
  const name = info.data?.name ?? "Project";
  const segment = useAddressSegment("project", project);
  return (
    <div className="project-nav">
      <span className="project-nav-label" aria-hidden="true">
        Project
      </span>
      {info.data ? <ProjectSwitcher current={info.data} /> : <span className="project-switcher">{name}</span>}
      {/* The group is named by the project, so a screen reader hears whose pages these are. */}
      <div className="project-pages" role="group" aria-label={name}>
        <NavItem href={projectHref(segment)} end className="side-link">
          <UiGlyph name="overview" />
          Overview
        </NavItem>
        <NavItem href={personasHref(segment)} className="side-link">
          <UiGlyph name="team" />
          Personas
        </NavItem>
        <NavItem href={scoringHref(segment)} aria-current={run ? "page" : undefined} className="side-link">
          <UiGlyph name="chart" />
          Scoring
        </NavItem>
        <NavItem href={improveHref(segment)} className="side-link">
          <UiGlyph name="improve" />
          Improve
        </NavItem>
      </div>
    </div>
  );
}

/**
 * The project's name as a button that opens the workspace's other projects and the way back to all of them. It
 * replaces a separate "Projects" link, so the level above the project sits above it rather than below its pages.
 */
function ProjectSwitcher({ current }: { current: ProjectOut }) {
  // The list the workspace's projects screen loads; until it arrives the menu still offers All projects.
  const projects = useQuery({
    queryKey: keys.projects(current.workspace_id),
    queryFn: () => api.projects(current.workspace_id),
  });
  const others = (projects.data ?? []).filter((p) => p.id !== current.id);
  return (
    <Menu
      label={`${current.name}, switch project`}
      triggerClassName="project-switcher"
      trigger={
        <>
          <span className="project-switcher-name">{current.name}</span>
          <UiGlyph name="chevron-updown" />
        </>
      }
    >
      {others.length > 0 && (
        <>
          <MenuSection title="Other projects">
            {others.map((p) => (
              <MenuItem key={p.id} id={p.id} href={projectHref(p.url_segment ?? p.id)}>
                {p.name}
              </MenuItem>
            ))}
          </MenuSection>
          <MenuSeparator />
        </>
      )}
      <MenuItem id="all-projects" href={workspaceHref(current.workspace_id)}>
        All projects
      </MenuItem>
    </Menu>
  );
}
