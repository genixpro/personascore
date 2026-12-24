/**
 * The kit's Menu: a button that opens a short list of actions and links in a popover, such as the sidebar's
 * project switcher and account menu. Built on React Aria's MenuTrigger, so arrow keys, typeahead, Escape and focus
 * return behave like a native menu, and a link item navigates through the app's router (see `AppProviders`).
 */
import type { ReactNode } from "react";
import {
  Button as AriaButton,
  Header,
  Menu as AriaMenu,
  MenuItem as AriaMenuItem,
  type MenuItemProps as AriaMenuItemProps,
  MenuSection as AriaMenuSection,
  MenuTrigger,
  Popover,
  Separator,
} from "react-aria-components";
import { withClass } from "@/general/frontend/ui/classes";
import { UiGlyph } from "@/general/frontend/ui/display/UiGlyph";
import "@/general/frontend/ui/controls/IconButton.css";
import "@/general/frontend/ui/forms/fields.css";
import "./Menu.css";

export interface MenuProps {
  /**
   * The trigger's accessible name. It must say what pressing does ("Acme, switch project"), since the trigger's
   * visible content may only be a name or an icon.
   */
  label: string;
  /** What the trigger shows: text, a glyph, or both. */
  trigger: ReactNode;
  /** Classes for the trigger, which otherwise has no look of its own beyond the kit's focus ring. */
  triggerClassName?: string;
  /** Where the menu opens relative to the trigger. */
  placement?: "bottom start" | "bottom end" | "top start" | "top end";
  /** MenuItem, MenuSection and MenuSeparator elements. */
  children: ReactNode;
}

/** A button that opens a menu of `children`. The menu is at least as wide as the trigger. */
export function Menu({ label, trigger, triggerClassName, placement = "bottom start", children }: MenuProps) {
  return (
    <MenuTrigger>
      <AriaButton aria-label={label} className={withClass("menu-trigger", triggerClassName)}>
        {trigger}
      </AriaButton>
      <Popover className="popover menu-popover" placement={placement} offset={4}>
        <AriaMenu className="menu">{children}</AriaMenu>
      </Popover>
    </MenuTrigger>
  );
}

/** The three dots at the end of a list row, opening that row's actions. The label names the row's subject. */
export function RowMenu({ label, children }: Pick<MenuProps, "label" | "children">) {
  return (
    <Menu label={label} trigger={<UiGlyph name="more" />} triggerClassName="icon-btn" placement="bottom end">
      {children}
    </Menu>
  );
}

export interface MenuItemProps extends Omit<AriaMenuItemProps, "className" | "children"> {
  /** The item's text, optionally after a glyph; the text is also what typeahead matches. */
  children: ReactNode;
  /** The text typeahead and assistive technology use, when `children` holds more than plain text. */
  textValue?: string;
}

/** One entry: a link when given `href`, otherwise an action run by `onAction`. Either closes the menu. */
export function MenuItem({ children, textValue, ...props }: MenuItemProps) {
  return (
    <AriaMenuItem
      {...props}
      textValue={textValue ?? (typeof children === "string" ? children : undefined)}
      className="menu-item"
    >
      {children}
    </AriaMenuItem>
  );
}

/** A titled group of items. The title is shown and names the group for assistive technology. */
export function MenuSection({ title, children }: { title: string; children: ReactNode }) {
  return (
    <AriaMenuSection className="menu-section" aria-label={title}>
      <Header className="menu-heading">{title}</Header>
      {children}
    </AriaMenuSection>
  );
}

/** A rule between groups of items. */
export function MenuSeparator() {
  return <Separator className="menu-separator" />;
}
