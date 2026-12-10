/**
 * The path to a project's first score, shown until one exists: four steps, each done by what the project holds,
 * with the next one as the page's featured card and its one primary action. Done steps stay quiet so the open one
 * draws the eye, and the region below says what the page will show once there is a score.
 */
import type { CardListing, PersonaOut } from "@/general/frontend/backend_api/types";
import { Link } from "@/general/frontend/ui/controls/Link";
import { StatusMark } from "@/general/frontend/ui/display/Chips";
import { Grid, Inline, Stack } from "@/general/frontend/ui/layout/Layout";
import { Panel } from "@/general/frontend/ui/layout/Panel";
import { Section } from "@/general/frontend/ui/layout/Section";
import { Empty } from "@/general/frontend/ui/layout/States";
import { Heading, Text } from "@/general/frontend/ui/layout/Text";
import { newPersonaHref, personaHref } from "@/personas/frontend/links";
import { scoreRunHref, scorecardWizardHref } from "@/scorecards/frontend/links";
import { firstScoreHref } from "./addresses";
import type { Overview, StepId } from "./overview";

/** Each step in a founder's words: what to do, and what it gives them. */
const WORDS: Record<StepId, { title: string; detail: string }> = {
  // The first two build the panel; the last two turn it into a grade.
  persona: {
    title: "Add a persona",
    detail: "Describe someone your product is for: their role, where they work and what they care about.",
  },
  research: {
    title: "Research them",
    detail: "Find their pains, triggers and objections, each with the source it came from.",
  },
  // A scorecard can also be built from a template, which is why a project may reach these two first.
  scorecard: {
    title: "Build a scorecard",
    detail: "Turn what they care about into the questions a page is graded on.",
  },
  score: {
    title: "Score a page",
    detail: "Your panel reads the page a visitor lands on and grades it, with what to improve.",
  },
};

export function FirstScore({
  project,
  overview,
  personas,
  cards,
}: {
  project: string;
  overview: Overview;
  personas: PersonaOut[];
  cards: CardListing[];
}) {
  // The count is of the project's own records, so it moves when a teammate or an agent does a step elsewhere.
  const done = overview.steps.filter((step) => step.done).length;
  const unresearched = personas.find((persona) => !persona.researched_at);
  const active = overview.active;
  // Only the next step's action is drawn; each goes straight to where the step is done, not to a list to pick from.
  const actions: Record<StepId, { label: string; href: string }> = {
    persona: { label: "Add a persona", href: newPersonaHref(project) },
    research: unresearched
      ? {
          label: `Research ${unresearched.name}`,
          href: personaHref(project, unresearched.url_segment ?? unresearched.id),
        }
      : { label: "Add a persona", href: newPersonaHref(project) },
    scorecard: { label: "Build a scorecard", href: scorecardWizardHref(project) },
    score: active
      ? { label: "Watch it score", href: scoreRunHref(project, active.url_segment ?? active.id) }
      : {
          label: "Score a page",
          href: firstScoreHref(
            project,
            cards.filter((card) => !card.archived),
          ),
        },
  };
  return (
    <>
      <Section title="Get your first score" note={`${done} of ${overview.steps.length} done`}>
        <Grid as="ol" min="sm" className="overview-steps">
          {overview.steps.map((step, i) => {
            const current = step.id === overview.nextStep;
            return (
              <Panel
                as="li"
                key={step.id}
                padding="lg"
                featured={current}
                aria-current={current ? "step" : undefined}
                className="overview-step"
                data-state={current ? "current" : step.done ? "done" : "upcoming"}
              >
                <Stack gap="sm">
                  <Inline justify="between">
                    <Text size="sm" weight="semibold" tone="muted">
                      Step {i + 1}
                    </Text>
                    {current ? (
                      <StatusMark tone="open">Next</StatusMark>
                    ) : (
                      step.done && <StatusMark tone="holds">Done</StatusMark>
                    )}
                  </Inline>
                  <Heading level={3}>{WORDS[step.id].title}</Heading>
                  <Text as="p" tone="muted" size="sm">
                    {WORDS[step.id].detail}
                  </Text>
                  {current && (
                    <Inline>
                      <Link button="pri" href={actions[step.id].href} iconEnd="forward">
                        {actions[step.id].label}
                      </Link>
                    </Inline>
                  )}
                </Stack>
              </Panel>
            );
          })}
        </Grid>
      </Section>
      <Empty title="Your scores will appear here">
        After the first score, this page shows each scorecard&rsquo;s score, what changed since the last run, and what
        to do next.
      </Empty>
    </>
  );
}
