/**
 * The old address of Scoring (`/p/:project/scores`), kept so bookmarks and links from before the redesign still
 * land: it opens the scorecards, with whatever page and loop the address carried (ScorecardsScreen passes them on).
 */
import { Navigate, useLocation, useParams } from "react-router";
import { scoringHref } from "./links";

/** Replace the old address with Scoring's landing page, keeping its query. */
export function ScoringRedirect() {
  const { project = "" } = useParams();
  const { search } = useLocation();
  return <Navigate to={scoringHref(project) + search} replace />;
}
