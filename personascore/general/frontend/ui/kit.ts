/**
 * The rule that keeps the UI kit the one way to build controls. Every interactive element comes from
 * general/frontend/ui/ (which wraps React Aria Components), so focus, keyboard, hover, press and
 * selection behave the same everywhere and pick up the brand's styles. Pages outside ui/ must not:
 */
const KIT_RULES: readonly { pattern: RegExp; instead: string }[] = [
  { pattern: /<progress[\s>/]/, instead: "use the kit’s JobProgress for a running job" },
  {
    // Lower case only: JSX elements in lower case are raw HTML, while the kit's components are capitalised
    // (<Button>). The trailing [\s>/] stops a longer tag name that merely starts with one of these from matching.
    pattern: /<(button|select|input|textarea|details|summary)[\s>/]/,
    instead: "use the kit's Button, Select, TextField, TextArea, SearchField, Checkbox, DatePicker or Disclosure",
  },
  {
    // A value import from React Aria; `import type` is allowed because types add no unstyled component.
    pattern: /^import\s+(?!type\b)[^;]*from\s+"react-aria-components"/m,
    instead: "import from general/frontend/ui/ (type-only imports are fine)",
  },
  {
    // react-router's own links would bypass the kit's styles and React Aria's press handling.
    pattern: /^import\s+\{[^}]*\b(Link|NavLink)\b[^}]*\}\s+from\s+"react-router"/m,
    instead: "use the kit's Link or NavItem, which take an href and route through react-router",
  },
  // The rules below keep screens looking alike, not only behaving alike: each class named is the kit's own
  // styling, so a page writing it by hand drifts from the kit as soon as either changes. A class counts when it
  // opens a className string (`className="card summary"`) or stands alone in one (`"state state-error"`).
  {
    // The page frame. A hand-made one escapes the gutter and full width every screen shares.
    pattern: /className=["'`](page|page-wide|page-narrow)(["'`\s])/,
    instead: "wrap the screen in the kit's Page",
  },
  {
    // The screen header, which also sets the browser tab's title.
    pattern: /className=["'`](page-head|screen-head)(["'`\s])/,
    instead: "use the kit's ScreenHeader (title, explain, actions, children)",
  },
  {
    pattern: /className=["'`](card|banner)(["'`\s])/,
    instead: 'use the kit\'s Panel (padding="lg" for a card; ruled, padding="sm" for a notice)',
  },
  {
    // Loading, error and empty boxes: hand-made ones miss the roles, live regions and retry the kit's give.
    pattern: /className=["'`](state|state-[a-z-]+)(["'`\s])/,
    instead: "use the kit's Loading, ErrorState or Empty",
  },
  {
    // A screen's section tabs: one underlined row on every screen, whether each section is a page or they share
    // one.
    pattern: /className=["'`](section-tabs?|section-nav(-link)?)(["'`\s])/,
    instead: "use the kit's SectionNav (a page per section) or SectionTabs (sections on one page)",
  },
];

/**
 * The rules a source file breaks, with what to do instead. kit_test.ts runs it over every page's .tsx outside ui/,
 * so a raw control fails the tests rather than only a review. It matches text, not the syntax tree, so it is a
 * guard against habit, not a proof.
 */
export function kitViolations(source: string): string[] {
  return KIT_RULES.filter((rule) => rule.pattern.test(source)).map((rule) => `${rule.pattern.source}: ${rule.instead}`);
}
