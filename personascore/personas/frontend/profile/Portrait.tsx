/** A persona's portrait, or its initials until one is drawn: the head of its profile and of its preview. */
import { characterLabel, faceOf } from "@/general/frontend/ui/display/Chips";
import { initialsOf } from "@/general/frontend/ui/display/format";
import type { ProfileSubject } from "./subject";
import "./profile.css";

/**
 * The persona's portrait, the generated artwork, framed in its project colour. Until one is drawn (a directory
 * listing, a persona whose illustration is still being made or failed) the role's initials hold its place, so the
 * header keeps the shape of a profile either way. Large atop the profile, showing the whole portrait; small atop a
 * preview, showing the head alone.
 */
export function Portrait({ subject, size = "lg" }: { subject: ProfileSubject; size?: "lg" | "sm" }) {
  if (subject.character) {
    return (
      <img
        className="persona-portrait"
        data-size={size}
        data-color={subject.persona_color}
        src={size === "sm" ? faceOf(subject.character) : subject.character.portrait}
        alt={`Portrait of ${characterLabel(subject.name, subject.character)}`}
      />
    );
  }
  // Hidden from screen readers: the heading beside it already says the name.
  return (
    <div
      className="persona-portrait"
      data-size={size}
      data-avatar=""
      data-color={subject.persona_color}
      aria-hidden="true"
    >
      <span>{initialsOf(subject.name)}</span>
    </div>
  );
}
