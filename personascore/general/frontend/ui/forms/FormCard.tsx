/**
 * FormCard: a form that is a screen's content, in a card, with its actions in a footer row.
 *
 * Settings screens (API keys, Team, Agent consent) once laid their fields straight on the page, where each field and
 * its submit button stretched across the whole window. A FormCard keeps the form on a card (level 1 of
 * docs/design/visual-system.md), its fields at the form measure (fields.css caps every field), and its buttons in a
 * footer that sizes them to their labels.
 */
import type { ReactNode } from "react";
import type { FormProps } from "react-aria-components";
import { cx } from "@/general/frontend/ui/classes";
import { Panel } from "@/general/frontend/ui/layout/Panel";
import { Form } from "./fields";
import "./FormCard.css";

export interface FormCardProps extends Omit<FormProps, "children"> {
  /** The fields, in order. */
  children: ReactNode;
  /** The buttons at the foot of the card: the submit first, then any secondary or quiet ones. */
  actions: ReactNode;
}

/** A form in a card: fields at the form measure, then a footer row of actions that never stretch. */
export function FormCard({ children, actions, className, ...form }: FormCardProps) {
  return (
    <Panel padding="lg" className={cx("form-card", className)}>
      <Form {...form}>
        {children}
        <div className="form-card-foot">{actions}</div>
      </Form>
    </Panel>
  );
}

/**
 * The action row of a form that spans several cards (a committee: its details, members and weights), on the page
 * under the last card. A form that fits one card uses FormCard's footer instead. Its buttons size to their labels.
 */
export function FormActions({ children }: { children: ReactNode }) {
  return (
    <div role="group" aria-label="Form actions" className="l-form-actions">
      {children}
    </div>
  );
}
