/**
 * The shape of a screen registration. It lives apart from registry.ts so a module's `screens.ts` can name the type
 * without importing the registry that imports the module (which would be an import cycle).
 */
import type { ComponentType } from "react";

/** One screen of the app: the address it answers at and the component shown there. */
export interface ScreenEntry {
  /** A stable name for the screen, unique across the app; it names the screen in errors and keys its route. */
  readonly id: string;
  /** The screen's absolute route pattern, with react-router parameters: `/w/:workspace`. */
  readonly path: string;
  /** Optional screen-specific shell shown while its code loads. */
  readonly pending?: ComponentType;
  /** The screen's component; registered through `lazyScreen` so its code loads on first visit. */
  readonly component: ComponentType;
}
