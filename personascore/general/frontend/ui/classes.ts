/** Class-name helpers for the kit's wrappers around React Aria components. */
import { composeRenderProps } from "react-aria-components";

/** Joins class names, skipping empty ones. */
export function cx(...names: (string | false | null | undefined)[]): string {
  return names.filter(Boolean).join(" "); // so `cond && "x"` can be passed without leaving "false" in the class
}

/**
 * Puts the kit's own class in front of whatever the caller passed, which React Aria allows to be a
 * string or a function of the component's state.
 */
export function withClass<S>(
  base: string,
  className: string | ((state: S & { defaultClassName: string | undefined }) => string) | undefined,
): (state: S & { defaultClassName: string | undefined }) => string {
  // composeRenderProps calls a function className with the component's state and passes a string through, so
  // the kit class is kept in both cases.
  return composeRenderProps(className ?? "", (extra) => cx(base, extra));
}
