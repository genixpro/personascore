/**
 * A persona's face as the Personas screen shows it in both layouts (docs/design/unified-personas.md#grid-and-list):
 * a square portrait heading a grid card, or a small one leading a row. The Grid · List switch itself is the kit's
 * (general/frontend/ui/controls/ViewSwitch.tsx).
 */
import type { PersonaCharacter, PersonaColor } from "@/general/frontend/backend_api/types";
import { initialsOf } from "@/general/frontend/ui/display/format";
import "./PersonasScreen.css";

/** What a portrait needs: the role title for its initials, the drawn character if any, and the project colour. */
export interface FaceSubject {
  name: string;
  character: PersonaCharacter | null;
  persona_color?: PersonaColor;
}

/**
 * A persona's face: the generated portrait, or the role's initials on the persona's colour while it is being drawn,
 * so a grid keeps its rhythm. `cover` fills a card's width as a square; `thumb` is a row's small square. The image
 * is decorative (`alt=""`): the name beside it, inside the same link, says who it is.
 */
export function PersonaFace({ subject, size }: { subject: FaceSubject; size: "cover" | "thumb" }) {
  if (subject.character)
    return (
      <img
        className="persona-face"
        data-size={size}
        data-color={subject.persona_color}
        src={subject.character.portrait}
        alt=""
        loading="lazy"
      />
    );
  return (
    <div className="persona-face" data-size={size} data-color={subject.persona_color} data-initials="">
      <span aria-hidden="true">{initialsOf(subject.name)}</span>
    </div>
  );
}
