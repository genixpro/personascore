/**
 * Improve's old "Optimize content" addresses, kept so a bookmark or a shared link still opens: the section itself
 * opens Improve, its wizard opens the new wizard, and one optimization opens as the improvement it
 * became (the records kept their ids, docs/design/improve.md).
 */
import { Navigate, useParams } from "react-router";
import { improveHref, improveWizardHref, improvementHref } from "./links";

export function OldAddress() {
  const { project = "", rest } = useParams();
  if (!rest) return <Navigate to={improveHref(project)} replace />;
  if (rest === "new") return <Navigate to={improveWizardHref(project)} replace />;
  return <Navigate to={improvementHref(project, rest)} replace />;
}
