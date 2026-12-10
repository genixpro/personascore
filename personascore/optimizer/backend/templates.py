# pyright: strict
"""Ready-made formats: the content founders most often want to optimize, with each platform's limits filled in.

A founder should rarely need the builder: most content they optimize is a hero, an ad, a subject line or pricing,
and the limits that matter for those are the platform's, which a template knows and a founder would have to look
up. Each template says where its limits come from (`LimitSource`), because a recommendation shown as if the
platform enforced it would be a false statement about the platform (docs/design/content-optimization.md, where the
sources are cited).

Limits are counted in characters as a person counts them. Two platforms count differently and the templates do not
model it: Google Ads counts a double-width character as two, and X counts any link as 23.
"""

from __future__ import annotations

from enum import StrEnum

from pydantic import Field

from personascore.general.backend.store.formats import ContentFormatDefinition, FormatField, Repeat
from personascore.ontology.backend.enums import FieldKind


class LimitSource(StrEnum):
    """Where a ready-made format's limits come from."""

    platform = "platform"
    """The platform's own: it rejects anything longer."""
    recommended = "recommended"
    """The platform's or the trade's advice: longer text is cut off, or simply does worse."""
    suggested = "suggested"
    """Ours: a sensible starting point with no platform behind it."""
    none = "none"
    """The format sets no limits."""


class FormatTemplate(ContentFormatDefinition):
    """One ready-made format, as offered at the start of an optimization."""

    id: str = Field(pattern=r"^[a-z][a-z0-9_]*$", description="The template's fixed name in code.")
    use: str = Field(description="When to pick it, in a line shown beside its name.")
    limits: LimitSource = Field(description="Where its limits come from.")
    limits_note: str = Field(default="", description="A sentence on its limits, shown with the format.")


def _text(
    label: str, instructions: str, most: int | None = None, *, long: bool = False, fewest: int | None = None
) -> FormatField:
    return FormatField(
        label=label, kind=FieldKind.text, instructions=instructions, max_length=most, min_length=fewest, long=long
    )


def _several(field: FormatField, at_least: int, at_most: int) -> FormatField:
    """The same field, taking several answers."""
    return field.model_copy(update={"repeat": Repeat(at_least=at_least, at_most=at_most)})


TEMPLATES: list[FormatTemplate] = [
    FormatTemplate(
        id="plain_text",
        name="Plain text",
        use="Anything written as one piece: a tagline, a paragraph, a short pitch.",
        description="One piece of writing.",
        limits=LimitSource.none,
        fields=[_text("Text", "The whole piece of writing.", long=True)],
    ),
    FormatTemplate(
        id="hero",
        name="Hero section",
        use="The headline, supporting line and button at the top of a page.",
        description="The first thing a visitor reads at the top of a web page.",
        limits=LimitSource.suggested,
        limits_note="The limits are our suggestion for a hero that fits on one screen. Change them to suit your page.",
        fields=[
            _text("Headline", "The main promise, in one short line.", 60),
            _text("Subheadline", "One or two sentences that say what the product does and for whom.", 140),
            _text("Button label", "What the main button says.", 25),
        ],
    ),
    FormatTemplate(
        id="pricing",
        name="Pricing plans",
        use="Two to four plans, each with a price and what it includes.",
        description="The plans on a pricing page, cheapest first.",
        limits=LimitSource.suggested,
        limits_note="The limits are our suggestion. Change the fields to match how you charge.",
        fields=[
            _several(
                FormatField(
                    label="Plans",
                    kind=FieldKind.group,
                    instructions="One plan a customer can choose.",
                    fields=[
                        _text("Name", "The plan's name.", 20),
                        FormatField(
                            label="Monthly price",
                            kind=FieldKind.number,
                            instructions="The price per month in the product's currency. 0 for a free plan.",
                            minimum=0,
                        ),
                        _text("Who it is for", "One line on who should pick this plan.", 80),
                        _several(_text("Features", "One thing this plan includes.", 60), 3, 6),
                        _text("Button label", "What this plan's button says.", 25),
                    ],
                ),
                2,
                4,
            )
        ],
    ),
    FormatTemplate(
        id="benefits",
        name="Benefits list",
        use="Three to six reasons to choose the product, each with a line of explanation.",
        description="A list of benefits on a product or landing page.",
        limits=LimitSource.suggested,
        limits_note="The limits are our suggestion.",
        fields=[
            _several(
                FormatField(
                    label="Benefits",
                    kind=FieldKind.group,
                    instructions="One benefit to the customer, not a feature of the product.",
                    fields=[
                        _text("Title", "The benefit in a few words.", 40),
                        _text("Description", "One or two sentences on what changes for the customer.", 160),
                    ],
                ),
                3,
                6,
            )
        ],
    ),
    FormatTemplate(
        id="faq",
        name="FAQ",
        use="The questions a buyer asks before committing, each with its answer.",
        description="Frequently asked questions near the bottom of a product or pricing page.",
        limits=LimitSource.suggested,
        limits_note="The limits are our suggestion.",
        fields=[
            _several(
                FormatField(
                    label="Questions",
                    kind=FieldKind.group,
                    instructions="One question a buyer would really ask, and its answer.",
                    fields=[
                        _text("Question", "The question, as the buyer would word it.", 100),
                        _text("Answer", "A direct answer in two or three sentences.", 400, long=True),
                    ],
                ),
                3,
                8,
            )
        ],
    ),
    FormatTemplate(
        id="google_search_ad",
        name="Google search ad",
        use="Headlines and descriptions for a responsive search ad.",
        description="A Google Ads responsive search ad. Google shows up to three headlines and two descriptions at once.",
        limits=LimitSource.platform,
        limits_note="Google Ads rejects a headline over 30 characters or a description over 90. It counts a "
        "double-width character as two; this format counts every character as one.",
        fields=[
            _several(_text("Headlines", "One headline. Each must make sense alone and beside any other.", 30), 3, 15),
            _several(_text("Descriptions", "One description. Each must make sense alone.", 90), 2, 4),
        ],
    ),
    FormatTemplate(
        id="facebook_feed_ad",
        name="Facebook feed ad",
        use="The text above a Facebook feed ad's image, and its headline.",
        description="A Facebook feed ad with one image.",
        limits=LimitSource.recommended,
        limits_note="Meta recommends these lengths; longer text is cut off with a link to read more.",
        fields=[
            _text("Primary text", "The text shown above the image.", 125, long=True),
            _text("Headline", "The bold line under the image.", 27),
        ],
    ),
    FormatTemplate(
        id="linkedin_ad",
        name="LinkedIn ad",
        use="The introductory text and headline of a single-image sponsored post.",
        description="A LinkedIn single-image sponsored post.",
        limits=LimitSource.recommended,
        limits_note="LinkedIn recommends these lengths so the text is not cut off; it accepts far longer.",
        fields=[
            _text("Introductory text", "The text shown above the image.", 150, long=True),
            _text("Headline", "The line under the image.", 70),
        ],
    ),
    FormatTemplate(
        id="email_subject",
        name="Email subject and preview",
        use="A subject line and the preview text an inbox shows after it.",
        description="The subject line and preview text of a marketing email, as they appear in an inbox.",
        limits=LimitSource.recommended,
        limits_note="Recommended lengths: inboxes cut off longer subject lines, and phones show less still.",
        fields=[
            _text("Subject line", "What the recipient reads before opening.", 60),
            _text("Preview text", "The line an inbox shows after the subject. It should add to it, not repeat it.", 90),
        ],
    ),
    FormatTemplate(
        id="search_result",
        name="Search result",
        use="A page's title and description as a search engine shows them.",
        description="A web page's title and meta description, as shown in a search engine's results.",
        limits=LimitSource.recommended,
        limits_note="Common practice, not a rule: Google states no limit and cuts off whatever does not fit the screen.",
        fields=[
            _text("Page title", "The blue link a searcher reads first.", 60),
            _text("Meta description", "The two lines under the link. Say what the page gives the searcher.", 155),
        ],
    ),
    FormatTemplate(
        id="app_store",
        name="App Store listing",
        use="An app's name, subtitle and promotional text.",
        description="The top of an app's page on Apple's App Store.",
        limits=LimitSource.platform,
        limits_note="Apple rejects anything longer than these limits.",
        fields=[
            _text("Name", "The app's name.", 30),
            _text("Subtitle", "A short summary shown under the name.", 30),
            _text("Promotional text", "The lines at the top of the description.", 170, long=True),
        ],
    ),
    FormatTemplate(
        id="x_post",
        name="X post",
        use="One post of up to 280 characters.",
        description="A post on X.",
        limits=LimitSource.platform,
        limits_note="X rejects a post over 280 characters. It counts any link as 23 and most emoji as 2; this "
        "format counts every character as one.",
        fields=[_text("Post", "The whole post.", 280, long=True)],
    ),
]

_BY_ID = {t.id: t for t in TEMPLATES}


def template(template_id: str) -> FormatTemplate | None:
    """The ready-made format with this id, or None."""
    return _BY_ID.get(template_id)
