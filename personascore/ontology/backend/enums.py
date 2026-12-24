# pyright: strict
"""The vocabularies every module shares: how a claim is backed, and the part a persona plays in a purchase.

String enums, so MongoDB stores and queries the plain value and the API's JSON schema lists the choices.
"""

from __future__ import annotations

from enum import StrEnum


class PersonaColor(StrEnum):
    """Persona identity in permanent project assignment order."""

    coral = "coral"
    teal = "teal"
    butter = "butter"
    lilac = "lilac"


class Backing(StrEnum):
    """How a researched claim is backed, decided by code from the sources the model provider tied to it."""

    first_hand = "first_hand"
    """At least one of its sources is a place where people speak for themselves: a forum or a review site."""
    cited = "cited"
    """It has sources, none of them first-hand: articles, vendor pages, anything else."""
    none = "none"
    """The provider tied no source to it. It is kept as a hypothesis, never shown as a finding."""


class ClaimKind(StrEnum):
    """What a researched claim about a persona says."""

    pain = "pain"
    """Something that goes wrong or costs them in their work."""
    trigger = "trigger"
    """An event that makes them look for a new tool."""
    objection = "objection"
    """A reason they hesitate to buy."""
    demographic = "demographic"
    """A published fact about people in the role: seniority, team size, typical background."""
    psychographic = "psychographic"
    """How people in the role tend to think and decide: their values, motivations, attitudes and decision style."""
    tool = "tool"
    """A tool they use or a part of how their working week runs."""
    buying_step = "buying_step"
    """How they evaluate and buy: who they involve, where they look, what they need to see."""


class ResearchModule(StrEnum):
    """A part of a persona its research covers. The user chooses them; the role is always one (sections.py)."""

    role = "role"
    """What the person is responsible for, in a few sentences."""
    pains = "pains"
    """What goes wrong or costs them in their work."""
    triggers = "triggers"
    """Events that make them look for a new tool."""
    objections = "objections"
    """Reasons they hesitate to buy."""
    demographics = "demographics"
    """Published facts about people in the role."""
    psychographics = "psychographics"
    """How people in the role tend to think, what they value and how they decide."""
    tools = "tools"
    """The tools they use and how their week runs."""
    buying = "buying"
    """How they evaluate and buy products."""


class EvidenceKind(StrEnum):
    """What sort of source a piece of evidence is, which decides how much it can prove.

    Research sorts a source by its site alone, from a fixed list: a known forum or review site is a practitioner
    account, and everything else is `other` until something better than a guess can place it.
    """

    practitioner_account = "practitioner_account"
    """A person who does the work describing it: an interview, a forum post, a review."""
    survey = "survey"
    """A published survey or study with a stated population."""
    official = "official"
    """Official statistics, filings, standards or regulations."""
    job_post = "job_post"
    """A vacancy or role description."""
    vendor_page = "vendor_page"
    """A company's own marketing or documentation."""
    user_note = "user_note"
    """First-party text the user pasted: interview notes, support tickets, their own reviews."""
    other = "other"
    """Anything else, such as news or a blog with no first-hand account."""


class PurchaseContext(StrEnum):
    """Whether the buyer acts for an organization or for personal or household needs."""

    professional = "professional"
    consumer = "consumer"


class BuyingRole(StrEnum):
    """The part a persona plays when the product is bought."""

    budget_owner = "budget_owner"
    """Signs off the spend."""
    evaluator = "evaluator"
    """Runs the trial and whose verdict counts."""
    user = "user"
    """Uses the product day to day."""
    gatekeeper = "gatekeeper"
    """Can stop the purchase alone: security, privacy, compliance, procurement."""
    influencer = "influencer"
    """Is consulted and decides nothing."""


class MemberRole(StrEnum):
    """What a member may do in a workspace."""

    owner = "owner"
    """Manages members and settings as well as everything a member can do."""
    member = "member"
    """Creates and works on the workspace's projects."""


class Viewport(StrEnum):
    """The screen size a page is captured and judged at."""

    desktop = "desktop"
    """A laptop-sized window, 1440 by 900."""
    phone = "phone"
    """A phone held upright, 390 by 844."""


class JobKind(StrEnum):
    """What a piece of long-running work does."""

    score_run = "score_run"
    """Capture a site and have every persona grade it."""
    research = "research"
    """Research one persona on the web and write up what was found, with its sources."""
    product_analysis = "product_analysis"
    """Read the product's website and propose how to describe the product."""
    persona_character = "persona_character"
    """Invent and illustrate one fictional persona character."""
    persona_suggestions = "persona_suggestions"
    """Propose the personas a project should study, from its product's description."""
    scorecard_draft = "scorecard_draft"
    """Propose a scorecard's questions, weights and anchors from a founder's description of it."""
    scorecard_avatar = "scorecard_avatar"
    """Choose and draw the icon one scorecard is recognised by."""
    ai_improvement = "ai_improvement"
    """Write versions of a piece of content, have scorecards judge them, and refine the best over several rounds."""


class JobState(StrEnum):
    """Where a piece of long-running work stands. `done` and `failed` are final."""

    queued = "queued"
    running = "running"
    done = "done"
    failed = "failed"


class CaptureOutcome(StrEnum):
    """How an attempt to capture a page ended. Only `ok` leaves a capture that can be graded."""

    ok = "ok"
    refused = "refused"
    """The address is not one the server will open: not a public web address."""
    refused_by_robots = "refused_by_robots"
    """The site's robots.txt asks automated visitors to keep out of this page."""
    blocked = "blocked"
    """The site answered 401, 403 or 429: it turns automated visitors away."""
    http_error = "http_error"
    """The site answered with any other error status."""
    failed = "failed"
    """The page could not be loaded or drawn: a timeout, a crash, no such host."""


class CardTemplate(StrEnum):
    """Which fixed set of criteria a scorecard uses. Fixed criteria are what make two sites' scores comparable."""

    first_impression = "first_impression"
    """A first visit to one page, about two minutes, deciding whether the product is worth a closer look."""


class ScorecardSourceKind(StrEnum):
    """Where the scorecard's author drew its criteria from."""

    personas = "personas"
    """Selected personas and their research."""
    none = "none"
    """An independently authored scorecard."""
    committee = "committee"
    """A saved committee and the research of its members."""


class CardOrigin(StrEnum):
    """How a scorecard's first revision was made."""

    described = "described"
    """The founder described it in their own words and the model proposed questions the founder kept or edited."""
    template = "template"
    """Copied from one of the fixed templates."""
    blank = "blank"
    """Written by hand from an empty card."""
    migrated = "migrated"
    """A card written for one persona before scorecards stood on their own."""


class FieldKind(StrEnum):
    """What one field of a content format holds: the whole vocabulary a founder builds a format from.

    There is no list kind. Any field may allow more than one answer (store/formats.py, `Repeat`), so "a list of
    benefits" is a text field that repeats and "pricing plans" is a group that repeats.
    """

    text = "text"
    """Words: a headline, a sentence, a paragraph."""
    number = "number"
    """A figure, such as a price or a number of seats."""
    choice = "choice"
    """Exactly one of the choices the format lists."""
    yes_no = "yes_no"
    """Yes or no."""
    group = "group"
    """A few fields that belong together, such as one pricing plan's name, price and features."""


class TextFormat(StrEnum):
    """A particular form a text field's words must take, checked by code."""

    plain = "plain"
    """Any words."""
    url = "url"
    """A web address starting with http:// or https://."""
    email = "email"
    """An email address."""


class ImprovementMode(StrEnum):
    """Who makes an improvement's new versions (docs/design/improve.md)."""

    human = "human"
    """You revise: the team changes the page and scores each version."""
    ai = "ai"
    """AI writes: Persona Score writes versions to a format, judges them and refines the best over rounds."""


class VersionOrigin(StrEnum):
    """Where one version of an improvement came from."""

    starting = "starting"
    """The starting version: the first score (You revise), or the founder's own text (AI writes)."""
    revised = "revised"
    """A later score of the same page, made after the team changed it (You revise)."""
    fresh = "fresh"
    """Written from the goal alone, before any version had a score."""
    refined = "refined"
    """Written from earlier versions, their scores and what the judges said would improve them."""


class ImprovementSize(StrEnum):
    """How much work an AI writes improvement does: how many rounds, and how many new versions in each."""

    quick = "quick"
    standard = "standard"
    thorough = "thorough"
