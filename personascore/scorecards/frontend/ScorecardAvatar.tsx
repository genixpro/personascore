/**
 * A scorecard's avatar: the small icon, drawn once from what the card judges, that makes it easy to pick out in the
 * library (docs/design/v1.md#scorecard-avatars), and the request that gets one drawn for a card that has none.
 */
import { useEffect, useRef } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { api, keys } from "@/general/frontend/backend_api/client";
import type { CardListing } from "@/general/frontend/backend_api/types";
import { initialsOf } from "@/general/frontend/ui/display/format";
import { isActive } from "@/general/frontend/ui/display/JobProgress";
import "./ScorecardAvatar.css";

/** What an avatar needs of a card: its picture, if drawn, and its name for the initials that hold its place. */
type Faced = Pick<CardListing, "name" | "avatar">;

/**
 * The card's avatar, or its initials on an inset tile until one is drawn, so a grid keeps its rhythm. `cover` heads
 * a grid card; `thumb` leads a list row; `hero` heads the card's own page, as a persona's portrait heads its profile.
 * Either way it is decoration (`alt=""`, hidden initials): the card's name beside it is what says which card this is.
 */
export function ScorecardAvatar({ card, size }: { card: Faced; size: "cover" | "thumb" | "hero" }) {
  if (card.avatar) return <img className="scorecard-avatar" data-size={size} src={card.avatar} alt="" loading="lazy" />;
  return (
    <div className="scorecard-avatar" data-size={size} data-initials="" aria-hidden="true">
      {initialsOf(card.name)}
    </div>
  );
}

/**
 * Ask for the avatar of every listed card that has none and none under way: a card made before avatars existed,
 * from a template during scoring, or whose last attempt failed. Each card is asked for once per visit to the
 * screen, whatever the answer, so a refusal (the workspace's daily cap, a job another tab just started) is never
 * retried in a loop. A refusal shows nothing: the card keeps its initials and works as before.
 */
export function useAvatarRequests(project: string, cards: CardListing[] | undefined) {
  const client = useQueryClient();
  // By scorecard_id, so a card edited during the visit (a new revision id) is still the card already asked for.
  const asked = useRef(new Set<string>());
  useEffect(() => {
    const missing = (cards ?? []).filter(
      (card) =>
        !card.avatar && !(card.avatar_job && isActive(card.avatar_job.state)) && !asked.current.has(card.scorecard_id),
    );
    if (missing.length === 0) return;
    for (const card of missing) asked.current.add(card.scorecard_id);
    // Read the list again once every request has an answer, so the jobs just started are followed to their end.
    void Promise.allSettled(missing.map((card) => api.drawScorecardAvatar(project, card.scorecard_revision_id))).then(
      () => client.invalidateQueries({ queryKey: keys.scorecards(project) }),
    );
  }, [cards, project, client]);
}
