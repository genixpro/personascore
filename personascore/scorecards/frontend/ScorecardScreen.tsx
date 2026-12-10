/**
 * One revision of a scorecard: its name, what it measures and what informed it, then three tabs: its Questions with
 * their anchors, Score (send a page to be judged with it) and History (every page scored with it, across edits).
 * Scoring opens on the list of scorecards, and this page is where a card is used (user decision, 2026-12-09).
 *
 * The address names one immutable revision, so a past result's link still shows the questions it was graded on.
 * The current revision can be renamed, regenerated, archived or restored. Its questions are read-only.
 */
import { LastScore } from "@/general/frontend/ui/screen/ScoreReading";
import { useAddressParams } from "@/general/frontend/navigation/addresses";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { useNavigate, useSearchParams } from "react-router";
import { transientReadFailure, api, ApiError, keys, errorMessage } from "@/general/frontend/backend_api/client";
import { useProjectEvents } from "@/general/frontend/backend_api/live";
import type { CardDetail, CardEdit } from "@/general/frontend/backend_api/types";
import { Button, buttonClass } from "@/general/frontend/ui/controls/Button";
import { Link } from "@/general/frontend/ui/controls/Link";
import { Form, TextField } from "@/general/frontend/ui/forms/fields";
import { Inline, Stack } from "@/general/frontend/ui/layout/Layout";
import { Page } from "@/general/frontend/ui/layout/Page";
import { RefreshNotice, ErrorState, Loading } from "@/general/frontend/ui/layout/States";
import { Text } from "@/general/frontend/ui/layout/Text";
import { UiGlyph } from "@/general/frontend/ui/display/UiGlyph";
import { Menu, MenuItem } from "@/general/frontend/ui/overlays/Menu";
import { ScreenHeader } from "@/general/frontend/ui/screen/ScreenHeader";
import { SectionTabs } from "@/general/frontend/ui/screen/SectionTabs";
import { ScorecardQuestions } from "./ScorecardQuestions";
import { ScorecardSources } from "./ScorecardSources";
import { scorecardHref, scorecardRegenerateHref, scoringHref, type ScorecardTab } from "./links";
import { ScorecardAvatar } from "./ScorecardAvatar";
import { ScorecardHistoryTab } from "./ScorecardHistoryTab";
import "./ScorecardScreen.css";
import { ScorecardScoreTab } from "./ScorecardScoreTab";

/** The URL always identifies one immutable revision, including when reached from a past result. */
export function ScorecardScreen() {
  const { project = "", card = "" } = useAddressParams();
  const live = useProjectEvents(project);
  const query = useQuery({
    queryKey: keys.scorecard(project, card),
    queryFn: () => api.scorecard(project, card),
    refetchInterval: live ? false : 30000,
  });
  if (query.isPending)
    return (
      <Page>
        <Loading layout="detail" label="Loading scorecard" />
      </Page>
    );
  // A failed background refresh must leave an already-open draft on screen.
  if (!query.data || (query.error && !transientReadFailure(query.error)))
    return (
      <Page>
        <ErrorState title="Scorecard could not be loaded" error={query.error} onRetry={() => void query.refetch()} />
      </Page>
    );
  return (
    <>
      <CardView key={query.data.scorecard_revision_id} project={project} card={query.data} />
      <RefreshNotice query={query} />
    </>
  );
}

/** The page's sections, in order; Questions opens first (user decision, 2026-12-09). */
const CARD_TABS = [
  { id: "criteria", label: "Criteria" },
  { id: "score", label: "Score" },
  { id: "history", label: "History" },
] as const satisfies readonly { id: ScorecardTab; label: string }[];

/** The tab the address names, or Questions when it names none of them. */
function tabOf(value: string | null): ScorecardTab {
  return CARD_TABS.find((tab) => tab.id === value)?.id ?? "criteria";
}

/** Keep the edit form mounted when a live update marks its base revision historical. */
function CardView({ project, card }: { project: string; card: CardDetail }) {
  const [editing, setEditing] = useState(false);
  const [params, setParams] = useSearchParams();
  const tab = tabOf(params.get("tab"));
  const current = card.current_revision_id === card.scorecard_revision_id;
  const editable = current && !editing;
  /** Keep the chosen tab in the address, beside the page and improvement a score was asked for with. */
  const choose = (next: string) =>
    setParams(
      (now) => {
        const updated = new URLSearchParams(now);
        updated.set("tab", next);
        return updated;
      },
      { replace: true },
    );
  return (
    <Page>
      {/* Headed as a persona's profile is: the card's avatar large at the top left, the face the library showed, and
          its name and what it measures beside it. */}
      <div className="scorecard-hero">
        <ScorecardAvatar card={card} size="hero" />
        <ScreenHeader
          trail={[{ label: "Scoring", href: scoringHref(project) }]}
          title={card.name}
          label="Scorecard"
          // Scoring is what the page is for, so it is the one action shown; the card's upkeep, done now and then,
          // waits in a menu beside it (user decision, 2026-12-09).
          secondary={
            editable && (
              <CardMenu
                project={project}
                card={card}
                onRename={() => {
                  setEditing(true);
                  choose("criteria");
                }}
              />
            )
          }
          // The Score tab holds the scoring form and its own primary action, so the header's steps aside there.
          primary={
            editable &&
            tab !== "score" &&
            !card.archived && (
              <Button variant="pri" onPress={() => choose("score")}>
                Score a page
              </Button>
            )
          }
        >
          <Stack gap="xs" className="scorecard-hero-text">
            {card.last_score && <LastScore project={project} card={card} />}
            {card.description && <Text as="p">{card.description}</Text>}
            <Inline gap="xs">
              <Text tone="muted">Based on</Text>
              <ScorecardSources {...card} />
            </Inline>
            <Inline gap="xs">
              <Text tone="muted">
                Revision {card.revision_number}
                {current ? "" : " · Historical revision"}
                {card.archived ? " · Archived" : ""}
              </Text>
              {/* A historical revision is a fact about this page, so the way to the current one sits beside it. */}
              {!current && (
                <Link
                  href={scorecardHref(project, card.current_revision_id)}
                  target={editing ? "_blank" : undefined}
                  iconEnd={editing ? "external" : "forward"}
                >
                  Open current scorecard
                </Link>
              )}
            </Inline>
          </Stack>
        </ScreenHeader>
      </div>
      {!current && editing && (
        <Text role="status">A newer revision is available. Your draft is still here for comparison.</Text>
      )}
      <SectionTabs screen="Scorecard" sections={CARD_TABS} selected={tab} onChange={choose}>
        {tab === "score" ? (
          <ScorecardScoreTab project={project} card={card} />
        ) : tab === "history" ? (
          <ScorecardHistoryTab project={project} card={card} />
        ) : editing ? (
          <Rename project={project} card={card} onCancel={() => setEditing(false)} />
        ) : (
          <ScorecardQuestions criteria={card.criteria} />
        )}
      </SectionTabs>
    </Page>
  );
}

/** Save `edit` as a new revision of `card` and open it; a conflict re-reads the base so its current link updates. */
function useSave(project: string, card: CardDetail) {
  const navigate = useNavigate();
  const cache = useQueryClient();
  return useMutation({
    mutationFn: (edit: Pick<CardEdit, "name">) =>
      api.saveScorecard(project, card.scorecard_id, {
        ...edit,
        base_scorecard_revision_id: card.scorecard_revision_id,
      }),
    onSuccess: (next) => {
      void cache.invalidateQueries({ queryKey: keys.scorecards(project) });
      cache.setQueryData(keys.scorecard(project, next.scorecard_revision_id), next);
      void navigate(scorecardHref(project, next.url_segment ?? next.scorecard_revision_id));
    },
    // Re-read the pinned revision after a conflict so the comparison link leads to the winner.
    onError: (error) => {
      if (error instanceof ApiError && error.status === 409)
        void cache.invalidateQueries({ queryKey: keys.scorecard(project, card.scorecard_revision_id) });
    },
  });
}

/**
 * The card's upkeep behind one button: rename it, regenerate its questions, or archive it (hidden from the library and
 * from scoring) or restore it. Renaming opens the form on the page, and archiving keeps the revision.
 */
function CardMenu({ project, card, onRename }: { project: string; card: CardDetail; onRename: () => void }) {
  const { card: routeScorecard = card.url_segment } = useAddressParams();
  const cache = useQueryClient();
  const change = useMutation({
    mutationFn: () => api.archiveScorecard(project, card.scorecard_id, { archived: !card.archived }),
    onSuccess: (next) => {
      void cache.invalidateQueries({ queryKey: keys.scorecards(project), exact: true });
      cache.setQueryData(keys.scorecard(project, routeScorecard), { ...card, archived: next.archived });
    },
  });
  return (
    <>
      <Menu
        label="More scorecard actions"
        trigger={<UiGlyph name="more" />}
        triggerClassName={buttonClass("sec", undefined, true)}
        placement="bottom end"
      >
        <MenuItem id="rename" onAction={onRename}>
          Rename
        </MenuItem>
        <MenuItem
          id="regenerate"
          href={scorecardRegenerateHref(project, "authoring-source", card.scorecard_revision_id)}
        >
          Regenerate
        </MenuItem>
        <MenuItem id="archive" onAction={() => change.mutate()} isDisabled={change.isPending}>
          {card.archived ? "Restore" : "Archive"}
        </MenuItem>
      </Menu>
      {change.isError && <Text role="alert">{errorMessage(change.error)}</Text>}
    </>
  );
}

/** Rename the pinned revision, leaving its calibrated rubric intact. */
function Rename({ project, card, onCancel }: { project: string; card: CardDetail; onCancel: () => void }) {
  const [name, setName] = useState(card.name);
  const save = useSave(project, card);
  return (
    <Form
      aria-label="Rename scorecard"
      onSubmit={(event) => {
        event.preventDefault();
        save.mutate({ name: name.trim() });
      }}
    >
      <Stack>
        <TextField label="Name" value={name} onChange={setName} isRequired maxLength={120} autoFocus />
        {save.isError && <Text role="alert">{errorMessage(save.error)}</Text>}
        <Inline>
          <Button
            variant="pri"
            type="submit"
            isDisabled={!name.trim() || card.current_revision_id !== card.scorecard_revision_id}
            isPending={save.isPending}
          >
            Save name
          </Button>
          <Button onPress={onCancel}>Cancel</Button>
        </Inline>
      </Stack>
    </Form>
  );
}
