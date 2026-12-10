/** The kit's links: Link for any link, NavItem for navigation that shows which page is current. */
import { Link as AriaLink, composeRenderProps, type LinkProps as AriaLinkProps } from "react-aria-components";
import { useMatch } from "react-router";
import { cx, withClass } from "@/general/frontend/ui/classes";
import { UiGlyph, type UiGlyphName } from "@/general/frontend/ui/display/UiGlyph";
import { buttonClass, type ButtonVariant } from "./Button";
import "./Button.css";
import "./Link.css";
import "@/general/frontend/ui/layout/Panel.css";

/** React Aria's link props plus the kit's looks. With neither `button` nor `look` it is a text link. */
export interface LinkProps extends AriaLinkProps {
  /** Set the link as a button, for a link that is the action of a panel or an empty state. */
  button?: ButtonVariant;
  /** The button's small size; it only has an effect together with `button`. */
  size?: "sm";
  /** `tile`: the whole link is a framed card, such as a count that opens its screen. */
  look?: "tile";
  /** A glyph before the label, saying what the link does or which way it goes: `back`, `plus`, `edit`. */
  icon?: UiGlyphName;
  /** A glyph after the label: `forward` for a link on to another screen, `external` for one that leaves the app. */
  iconEnd?: UiGlyphName;
}

/**
 * Every link in the app. In-app paths navigate through react-router (see `AppProviders`); a path
 * without a leading slash, such as `?persona=F-1`, is relative to the current page.
 */
export function Link({ button, size, look, icon, iconEnd, className, children, ...props }: LinkProps) {
  const glyph = icon !== undefined || iconEnd !== undefined;
  // `button` wins over `look`: a link is drawn either as a button or as a tile, never both. The button classes come
  // from Button.tsx, so a link and a button of the same variant look identical. A link given neither, and no class
  // of its own, is the kit's text link; one that brings a class brings its whole look (a card's head, a chip).
  const base = button
    ? buttonClass(button, size)
    : look === "tile"
      ? "l-tile"
      : cx((glyph || className === undefined) && "link", glyph && "link-glyph");
  return (
    <AriaLink {...props} className={base ? withClass(base, className) : className}>
      {glyph
        ? // The glyphs are decoration (aria-hidden), so the link is still named by its words alone.
          composeRenderProps(children, (label) => (
            <>
              {icon && <UiGlyph name={icon} />}
              <span className="link-label">{label}</span>
              {iconEnd && <UiGlyph name={iconEnd} />}
            </>
          ))
        : children}
    </AriaLink>
  );
}

/** A Link whose `href` is required, since it is also the pattern matched against the current address. */
export interface NavItemProps extends Omit<LinkProps, "href"> {
  href: string;
  /** Only the exact path counts as current, not the pages below it. */
  end?: boolean;
}

/** A navigation link that marks itself `aria-current="page"` while its page is showing. */
export function NavItem({ href, end = false, ...props }: NavItemProps) {
  // The href is used as the match pattern; it holds no `:params`, so it matches only itself (and, without `end`, the
  // pages below it). aria-current is the standard way to tell assistive technology which link is the current page.
  const current = useMatch({ path: href, end }) !== null;
  return <Link {...props} href={href} aria-current={current ? "page" : props["aria-current"]} />;
}
