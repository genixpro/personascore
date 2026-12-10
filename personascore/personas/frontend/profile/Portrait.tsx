/** A persona's portrait, or its initials until one is drawn: the head of its profile and of its preview. */
import { characterLabel } from "@/general/frontend/ui/display/Chips";
import { initialsOf } from "@/general/frontend/ui/display/format";
import type { ProfileSubject } from "./subject";
import "./profile.css";

/**
 * The persona's portrait, the generated artwork, framed in its project colour. Until one is drawn (a directory
 * listing, a persona whose illustration is still being made or failed) the role's initials hold its place, so the
 * header keeps the shape of a profile either way. Large atop the profile; small atop a preview.
 */
export function Portrait({ subject, size = "lg" }: { subject: ProfileSubject; size?: "lg" | "sm" }) {
  if (subject.character) {
    return (
      <img
        className="persona-portrait"
        data-size={size}
        data-color={subject.persona_color}
        src={subject.character.portrait}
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
