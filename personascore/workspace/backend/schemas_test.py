"""What the new-project form accepts: trimmed text, an optional web address, and nothing it did not ask for."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from personascore.workspace.backend.schemas import NAME_MAX, PRODUCT_DESCRIPTION_MAX, ProjectCreate

pytestmark = pytest.mark.unit


def test_text_is_trimmed_and_optional_fields_default():
    body = ProjectCreate.model_validate({"name": "  Acme onboarding  "})
    assert body.name == "Acme onboarding"
    assert body.product.url is None
    assert body.product.description == ""


@pytest.mark.parametrize("blank", ["", "   ", None])
def test_an_empty_address_means_none_was_given(blank: str | None):
    assert ProjectCreate.model_validate({"name": "Acme", "product": {"url": blank}}).product.url is None


@pytest.mark.parametrize("url", ["https://acme.example", "http://acme.example/pricing", "  HTTPS://ACME.EXAMPLE  "])
def test_http_and_https_addresses_are_kept(url: str):
    assert ProjectCreate.model_validate({"name": "Acme", "product": {"url": url}}).product.url == url.strip()


@pytest.mark.parametrize("url", ["acme.example", "file:///etc/passwd", "javascript:alert(1)", "ftp://acme.example"])
def test_any_other_address_is_refused(url: str):
    with pytest.raises(ValidationError, match="http:// or https://"):
        ProjectCreate.model_validate({"name": "Acme", "product": {"url": url}})


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"name": "   "},
        {"name": "x" * (NAME_MAX + 1)},
        {"name": "Acme", "product": {"description": "x" * (PRODUCT_DESCRIPTION_MAX + 1)}},
        {"name": "Acme", "workspace_id": "workspace_other"},
    ],
    ids=["no-name", "blank-name", "name-too-long", "brief-too-long", "unknown-field"],
)
def test_a_malformed_body_is_refused(body: dict[str, str]):
    with pytest.raises(ValidationError):
        ProjectCreate.model_validate(body)
