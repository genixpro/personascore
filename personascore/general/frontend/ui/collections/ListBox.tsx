/** The kit's ListBox and ListBoxItem: React Aria's list with the brand's pick-list look (ListBox.css). */
import {
  ListBox as AriaListBox,
  ListBoxItem as AriaListBoxItem,
  type ListBoxItemProps,
  type ListBoxProps,
} from "react-aria-components";
import { withClass } from "@/general/frontend/ui/classes";
import "./ListBox.css";

/** A list to pick from: one tab stop, arrow keys between items, type-ahead. Needs an `aria-label`. */
export function ListBox<T extends object>({ className, ...props }: ListBoxProps<T>) {
  return <AriaListBox {...props} className={withClass("listbox", className)} />;
}

/** One option of a ListBox. Give it a `textValue` when its children are not plain text, for type-ahead. */
export function ListBoxItem<T extends object>({ className, ...props }: ListBoxItemProps<T>) {
  return <AriaListBoxItem {...props} className={withClass("listbox-item", className)} />;
}
