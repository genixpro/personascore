import { useId, type ReactNode, type Ref } from "react";
import { cx } from "@/general/frontend/ui/classes";
import { Inline, Stack, type Space } from "./Layout";
import { Panel } from "./Panel";
import { Count, Heading, Text } from "./Text";
import "./Layout.css";

export interface SectionProps {
  /** The heading text; it also names the section for screen readers. */
  title: ReactNode;
  /** Lets the screen move focus to a newly revealed section without adding a Tab stop. */
  titleRef?: Ref<HTMLHeadingElement>;
  /** The heading's level in the page outline (2 by default). */
  level?: 2 | 3 | 4;
  /** A count shown after the heading in muted figures. */
  count?: number;
  /** Controls for the whole section, at the end of the heading row. */
  actions?: ReactNode;
  /** A short note under the heading. */
  note?: ReactNode;
  /** The 2px ink rule under the heading. */
  ruled?: boolean;
  /**
   * Put the content in a card (level 1 of the visual system), so the heading sits on the page above its card as
   * docs/design/visual-system.md asks. `flush` drops the card's padding, for a list or table whose rows run edge to
   * edge. Leave it off only when the content brings its own surface: a grid of cards, a table, an ItemList, a
   * FormCard or a Stat.
   */
  card?: boolean | "flush";
  /** The space between the heading row and each block of content. */
  gap?: Space;
  className?: string;
  children: ReactNode;
}

/**
 * A titled block of a page: heading (with count and actions), an optional note, then its content. The heading row
 * and note are page frame (classes `l-section-head` and `l-section-note`, which the design audit lets sit outside a
 * card); the content belongs in a card, given by `card` or by the content itself.
 */
export function Section({
  title,
  titleRef,
  level = 2,
  count,
  actions,
  note,
  ruled,
  gap = "sm",
  card,
  className,
  children,
}: SectionProps) {
  const id = useId();
  const heading = (
    <Heading level={level} id={id} ruled={ruled && !actions} ref={titleRef} tabIndex={titleRef ? -1 : undefined}>
      {title}
      {count !== undefined && <Count n={count} />}
    </Heading>
  );
  return (
    <Stack as="section" gap={gap} aria-labelledby={id} className={className}>
      {actions ? (
        <Inline justify="between" gap="md" className={cx("l-section-head", ruled && "l-section-ruled")}>
          {heading}
          <Inline gap="xs">{actions}</Inline>
        </Inline>
      ) : (
        heading
      )}
      {note && (
        <Text as="p" tone="muted" size="sm" className="l-section-note">
          {note}
        </Text>
      )}
      {card ? <Panel padding={card === "flush" ? "none" : "md"}>{children}</Panel> : children}
    </Stack>
  );
}
