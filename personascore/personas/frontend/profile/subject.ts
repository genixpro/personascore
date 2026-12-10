/** What a persona profile shows of a persona, kept apart so the profile and its tabs can share it without a cycle. */
import type { DirectoryDetail, PersonaColor } from "@/general/frontend/backend_api/types";

/**
 * The fields a project persona and a directory listing share. A project persona adds its colour and default committee weight; a
 * listing has neither.
 */
export type ProfileSubject = Pick<
  DirectoryDetail,
  "name" | "segment" | "description" | "buying_role" | "character" | "research"
> & { persona_color?: PersonaColor; default_committee_weight?: number };
