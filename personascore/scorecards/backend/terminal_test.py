"""The in-process scoring entry point applies the page grader and preserves its evidence."""

from io import BytesIO

import pytest
from pypdf import PdfWriter

from personascore.general.backend.config import Settings
from personascore.general.backend.llm.llm_testing import replying
from personascore.general.backend.store.scorecards import CardContent
from personascore.ontology.backend.enums import CardTemplate
from personascore.scorecards.backend.grading import Finding, Grade
from personascore.scorecards.backend.templates import template_criteria
from personascore.scorecards.backend.terminal import grade_document

pytestmark = [pytest.mark.unit]


async def test_pdf_scoring_preserves_the_grade_and_evidence_digest():
    """A PDF input produces the same per-criterion findings as the shared grader."""
    writer = PdfWriter()
    writer.add_blank_page(width=100, height=100)
    stream = BytesIO()
    writer.write(stream)
    criteria = template_criteria(CardTemplate.first_impression)
    answer = Grade(
        findings=[
            Finding(criterion=c.id, score=70, page=1, evidence="Evidence on page one", improvement="Improve it")
            for c in criteria
        ]
    )
    llm, _ = replying(*(Grade(findings=[finding]) for finding in answer.findings))
    try:
        result = await grade_document(
            llm,
            Settings(grade_repeats=1),
            [CardContent(name="Buyer", criteria=criteria)],
            pdf=stream.getvalue(),
            source="sample.pdf",
        )
    finally:
        await llm.aclose()
    report = result.model_dump(mode="json")
    assert "cards" not in report
    evaluation = report["evaluations"][0]
    assert evaluation["score"] == 70 and evaluation["sample_scores"] == [70]
    assert evaluation["criterion_results"][0]["evidence"] == "Evidence on page one"
    assert evaluation["scorecard"]["name"] == "Buyer"
    assert evaluation["scorecard_revision_id"] is None
    assert result.pages == 1
    assert len(result.digest) == 64


def test_a_broken_pdf_is_rejected_before_it_can_be_graded():
    """Validation catches bytes that cannot be treated as PDF evidence."""
    from personascore.scorecards.backend.terminal import pdf_pages

    with pytest.raises(ValueError, match="readable PDF"):
        pdf_pages(b"Not a PDF")


def test_password_protected_evidence_is_refused():
    """Evidence must be readable without a password."""
    from personascore.scorecards.backend.terminal import pdf_pages

    writer = PdfWriter()
    writer.add_blank_page(width=100, height=100)
    writer.encrypt("secret")
    stream = BytesIO()
    writer.write(stream)
    with pytest.raises(ValueError, match="unencrypted PDF"):
        pdf_pages(stream.getvalue())


async def test_an_unusable_grade_keeps_the_card_failure_in_the_report():
    """A card with invalid model output reports why it received no score."""
    writer = PdfWriter()
    writer.add_blank_page(width=100, height=100)
    stream = BytesIO()
    writer.write(stream)
    criteria = template_criteria(CardTemplate.first_impression)
    llm, _ = replying(*[Grade(findings=[])] * 10)
    try:
        result = await grade_document(
            llm,
            Settings(grade_repeats=1),
            [CardContent(name="Buyer", criteria=criteria)],
            pdf=stream.getvalue(),
            source="sample.pdf",
        )
    finally:
        await llm.aclose()
    evaluation = result.evaluations[0]
    assert evaluation.score is None and evaluation.error
    assert not evaluation.sample_scores and not evaluation.criterion_results


def test_evidence_size_is_bounded_before_parsing(monkeypatch: pytest.MonkeyPatch):
    """A file over the configured byte limit is refused before opening a parser."""
    from personascore.scorecards.backend import terminal

    monkeypatch.setattr(terminal, "MAX_PDF_BYTES", 2)
    with pytest.raises(ValueError, match="exceeds"):
        terminal.pdf_pages(b"123")


def test_enforcing_the_page_limit_uses_the_document_page_count():
    """A valid PDF with no evidence pages cannot be graded."""
    from personascore.scorecards.backend.terminal import pdf_pages

    stream = BytesIO()
    PdfWriter().write(stream)
    with pytest.raises(ValueError, match="between 1 and"):
        pdf_pages(stream.getvalue())


async def test_archived_scorecards_cannot_be_graded():
    """An archived revision is rejected before preparing any evidence."""
    card = CardContent(name="Old card", criteria=template_criteria(CardTemplate.first_impression), archived=True)
    llm, _ = replying()
    try:
        with pytest.raises(ValueError, match="active scorecards"):
            await grade_document(llm, Settings(), [card], pdf=b"", source="sample.pdf")
    finally:
        await llm.aclose()


async def test_portable_scoring_needs_a_scorecard():
    llm, seen = replying()
    try:
        with pytest.raises(ValueError, match="Select between 1 and"):
            await grade_document(llm, Settings(), [], pdf=b"", source="sample.pdf")
        assert seen == []
    finally:
        await llm.aclose()


async def test_cli_checks_the_compatible_endpoint_before_sending_evidence():
    card = CardContent(name="Local", criteria=template_criteria(CardTemplate.first_impression))
    settings = Settings(
        deployment_preset="local", standard_judge_model="compatible:judge", compatible_base_url="http://localhost"
    )
    llm, _ = replying()
    try:
        with pytest.raises(ValueError, match="COMPATIBLE_PDF_INPUT"):
            await grade_document(llm, settings, [card], pdf=b"", source="sample.pdf")
    finally:
        await llm.aclose()
