"""The visual system's per-screen rules, checked on every rendered screen by the browser audit.

docs/design/visual-system.md asks four things of every screen that lint cannot see, because they depend on how the
kit's parts are put together rather than on any one stylesheet:

- at most one primary action, so a reader can tell what the screen is for;
- at most one featured surface (the hard-shadowed card or the paper sheet), so the one thing a view leads with
  stands out;
- content sits in a card, never straight on the page. Text, fields and buttons laid on the page are what makes a
  screen look flat and thrown together, and the earlier checks only caught surfaces drawn wrongly, not surfaces
  left out;
- fields and buttons stay within the form measure, instead of stretching into bars across a wide window;
- the screen header's actions are laid out the same way everywhere: default-size buttons in the header's slots, the
  primary only in the primary slot, at most three secondaries. The way back is the header's trail, so a link laid
  straight on the page is bare content.

The browser driver measures what is visible with COUNT_SCRIPT; this module decides, so each rule is tested without a
browser. A screen that predates a rule and has not been moved onto the kit yet is excused that one rule in
ALLOWANCES. An allowance may only shrink: once its screen keeps the rule, the audit fails until it is removed.
"""

from dataclasses import dataclass

SPEC = "docs/design/visual-system.md"
SURFACES = f"{SPEC}#surfaces-and-elevation"
HEADER = f"{SPEC}#the-screen-header"
FRAME = f"{SPEC}#the-screen-frame"
SOURCE = "personascore/general/developer_cli/src/pscore/ui/design_rules.py"

# Rule names, as used in ALLOWANCES and in the audit's record of what each scene broke.
BARE_CONTENT = "bare-content"
WIDE_CONTROL = "wide-control"

# Wider than this an entry box or a button reads as a bar. Entry boxes stop at 40rem (640px) in fields.css; the
# margin keeps the rule about stretched controls, not about a field a few pixels over.
FIELD_MAX_PX = 720
BUTTON_MAX_PX = 400

# More secondary actions than this crowd the title; the rest go in a Menu.
MAX_SECONDARY_ACTIONS = 3

# Counted in the rendered page by the browser driver. A primary action inside a dialog belongs to the dialog, not the
# screen, so it is left out; so is anything hidden, such as a closed menu's contents.
#
# Bare content is visible text, or a visible control without text, in the page column that has no home: a home is a
# surface (card, sheet, table, dialog, or the dashed item that adds to a collection), or a part of the screen frame
# the spec places on the page itself (the screen header, section headings and their notes and actions, section tabs
# and step strips, the filter row, loading, empty and error states, status messages, and the action row of a form
# spanning several cards). A link straight on the page has no home: the way back is the header's trail.
#
# Header controls are the links and buttons in the header's action row, each with the slot it sits in
# (ScreenHeader.tsx) and how it is drawn.
COUNT_SCRIPT = (
    """() => {
  const visible = (el) => el.getClientRects().length > 0 && getComputedStyle(el).visibility !== 'hidden';
  const outsideDialogs = (el) => !el.closest('[role=dialog], [role=alertdialog]');
  const homes = [
    '.l-panel', '.l-tile', '.add-tile', '.p-sheet', '.table-wrap', 'table', '[role=grid]', '[role=dialog]',
    '[role=alertdialog]', '.screen-head', 'h1', 'h2', 'h3', 'h4', '.l-section-head', '.l-section-note',
    '.section-tabs', '.step-strip', '.page-outline', '[role=toolbar]', '.l-filters', '.state', '.state-region',
    '[data-skeleton-layout]', '.l-form-actions', '[role=status]', '[role=alert]', '.visually-hidden',
  ].join(', ');
  const page = document.querySelector('.page');
  const bare = [];
  if (page) {
    const walker = document.createTreeWalker(page, NodeFilter.SHOW_TEXT);
    for (let node = walker.nextNode(); node; node = walker.nextNode()) {
      const el = node.parentElement;
      if (node.textContent.trim() && visible(el) && !el.closest(homes)) bare.push(node.textContent.trim().slice(0, 40));
    }
    for (const el of page.querySelectorAll('input:not([type=hidden]), textarea, select, button')) {
      if (visible(el) && !el.closest(homes) && !el.textContent.trim()) bare.push('<' + el.tagName.toLowerCase() + '>');
    }
  }
  const wide = [];
  for (const el of document.querySelectorAll('.page .field-box, .page .field input, .page .field textarea, .page .btn')) {
    const width = Math.round(el.getBoundingClientRect().width);
    const limit = el.matches('.btn') ? """
    + str(BUTTON_MAX_PX)
    + """ : """
    + str(FIELD_MAX_PX)
    + """;
    if (!visible(el) || width <= limit) continue;
    const name = (el.textContent || el.getAttribute('aria-label') || '').trim().slice(0, 30);
    wide.push((el.matches('.btn') ? 'button' : 'field') + ' ' + width + "px '" + name + "'");
  }
  const slots = {'screen-view': 'view', 'screen-secondary': 'secondary', 'screen-primary': 'primary'};
  const header_controls = [...document.querySelectorAll('.screen-head .screen-actions :is(a, button)')]
    .filter(visible)
    .map((el) => {
      const box = el.closest('.screen-view, .screen-secondary, .screen-primary');
      return {
        name: (el.textContent || el.getAttribute('aria-label') || '').trim().slice(0, 30),
        slot: box ? slots[[...box.classList].find((c) => c in slots)] : '',
        link: !el.matches('.btn'),
        small: el.matches('.btn-sm'),
        primary: el.matches('.btn-pri'),
      };
    });
  return {
    // Every state of a screen, its errors included, keeps the page frame and the header's title.
    framed: document.querySelector('.page') !== null,
    titled: document.querySelector('.page h1') !== null,
    header_controls,
    primary_actions: [...document.querySelectorAll('.btn-pri')].filter(visible).filter(outsideDialogs).length,
    featured_surfaces: [...document.querySelectorAll('.l-panel[data-featured], .p-sheet')].filter(visible).length,
    bare_content: [...new Set(bare)],
    wide_controls: [...new Set(wide)],
  };
}"""
)

# Screens excused one rule while they are moved onto the kit's surfaces, keyed by scene name in scenes.json, such as
# {"team": frozenset({BARE_CONTENT})}. Every screen kept both rules on 2026-12-09, so it is empty. An entry is a
# debt with a date: remove it in the change that fixes the screen; the audit fails while an unneeded one remains.
ALLOWANCES: dict[str, frozenset[str]] = {}


@dataclass(frozen=True)
class HeaderControl:
    """A link or button in a screen header's action row, as the audit found it."""

    name: str
    # The ScreenHeader slot it sits in: "view", "secondary" or "primary", or "" when it is in none of them.
    slot: str
    # Drawn as a plain text link rather than as a button.
    link: bool = False
    # Drawn at the small button size.
    small: bool = False
    # Drawn as the primary action.
    primary: bool = False


def header_findings(controls: tuple[HeaderControl, ...]) -> list[str]:
    """Each way a header's action row departs from the one layout every screen shares.

    The view switch is a segmented control rather than an action, so only its slot is checked.
    """
    findings: list[str] = []
    for control in controls:
        what = f"design: header action '{control.name}'"
        if not control.slot:
            findings.append(f"{what} is outside the header's slots ({HEADER})")
            continue
        if control.slot == "view":
            continue
        if control.link:
            findings.append(f"{what} is a text link; header actions are buttons ({HEADER})")
        if control.small:
            findings.append(f"{what} is small; header actions are the default size ({HEADER})")
        if control.primary and control.slot != "primary":
            findings.append(f"{what} is primary but not in the primary slot ({HEADER})")
        if control.slot == "primary" and not control.primary:
            findings.append(f"{what} is in the primary slot but is not primary ({HEADER})")
    secondaries = sum(control.slot == "secondary" for control in controls)
    if secondaries > MAX_SECONDARY_ACTIONS:
        findings.append(
            f"design: {secondaries} secondary actions in the header, at most {MAX_SECONDARY_ACTIONS}; "
            f"put the rest in a Menu ({HEADER})"
        )
    return findings


@dataclass(frozen=True)
class ScreenCounts:
    """What one rendered screen shows that the visual system limits."""

    primary_actions: int
    featured_surfaces: int
    bare_content: tuple[str, ...] = ()
    wide_controls: tuple[str, ...] = ()
    header_controls: tuple[HeaderControl, ...] = ()
    framed: bool = True
    titled: bool = True


def broken_rules(counts: ScreenCounts) -> set[str]:
    """The allowable rules a screen breaks, before any allowance: the audit's record for finding stale allowances."""
    return {rule for rule, hits in ((BARE_CONTENT, counts.bare_content), (WIDE_CONTROL, counts.wide_controls)) if hits}


def design_findings(counts: ScreenCounts, allowed: frozenset[str] = frozenset()) -> list[str]:
    """Each rule the screen breaks and is not excused, as a line for the audit's failure list; empty when it keeps them."""
    findings: list[str] = []
    # Without the frame there is no title either; one finding says what to fix first.
    if not counts.framed:
        findings.append(f"design: the screen is not inside the page frame (Page) ({FRAME})")
    elif not counts.titled:
        findings.append(f"design: the screen has no title; keep its ScreenHeader in every state ({FRAME})")
    if counts.primary_actions > 1:
        findings.append(f"design: {counts.primary_actions} primary actions, at most 1 per screen ({SPEC})")
    if counts.featured_surfaces > 1:
        findings.append(f"design: {counts.featured_surfaces} featured surfaces, at most 1 per screen ({SPEC})")
    if counts.bare_content and BARE_CONTENT not in allowed:
        n = len(counts.bare_content)
        quoted = ", ".join(f"'{text}'" for text in counts.bare_content[:4])
        what = "piece of content sits" if n == 1 else "pieces of content sit"
        findings.append(f"design: {n} {what} on the page outside a card, e.g. {quoted} ({SURFACES})")
    if counts.wide_controls and WIDE_CONTROL not in allowed:
        n = len(counts.wide_controls)
        listed = ", ".join(counts.wide_controls[:4])
        findings.append(f"design: {n} control{'s' if n > 1 else ''} wider than the form measure: {listed} ({SURFACES})")
    findings.extend(header_findings(counts.header_controls))
    return findings


def stale_allowances(broken: set[tuple[str, str]], allowances: dict[str, frozenset[str]] = ALLOWANCES) -> list[str]:
    """Each allowance no rendering of its scene needed, given every (scene, rule) the audit saw broken."""
    return [
        f"{scene}: allowance for {rule} is no longer needed; remove it from ALLOWANCES ({SOURCE})"
        for scene, rules in allowances.items()
        for rule in sorted(rules)
        if (scene, rule) not in broken
    ]
