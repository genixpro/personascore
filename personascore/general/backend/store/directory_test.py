"""A snapshot cannot carry hidden evidence or citations that fail to resolve."""

import pytest
from pydantic import ValidationError

from personascore.general.backend.store.directory import SharedPersonaSnapshot
from personascore.general.backend.store.store_testing import claim, source
from personascore.ontology.backend.stored import now

pytestmark = [pytest.mark.unit]


def test_shared_evidence_contains_only_referenced_sources_and_supported_statements():
    fields = {
        "name": "Buyer",
        "segment": "",
        "buying_role": "user",
        "description": "",
        "snapshot_version": "preview",
        "publisher": "Team",
        "origin": "community",
        "researched_at": now(),
        "model": "research",
        "role_summary": "",
        "role_source_ids": [],
        "claims": [claim()],
        "sources": [source(excerpts=[])],
    }
    assert SharedPersonaSnapshot.model_validate(fields).claims
    for bad in [
        {"role_summary": "Private summary"},
        {"claims": [claim(source_ids=[])]},
        {"sources": [source(excerpts=["private text"])]},
        {"sources": []},
        {"sources": [source(excerpts=[]), source("src_unused", excerpts=[])]},
    ]:
        with pytest.raises(ValidationError):
            SharedPersonaSnapshot.model_validate(fields | bad)


def test_a_listing_with_the_default_sections_keeps_the_version_it_had_before_sections_existed():
    """Previews and reviews name a snapshot_version; adding a field must not quietly change every existing listing's."""
    fields = {
        "name": "Buyer",
        "segment": "",
        "buying_role": "user",
        "description": "",
        "snapshot_version": "",
        "publisher": "Team",
        "origin": "community",
        "researched_at": None,
        "model": "",
        "role_summary": "",
        "role_source_ids": [],
        "claims": [],
        "sources": [],
    }
    plain = SharedPersonaSnapshot.model_validate(fields)
    assert plain.versioned().snapshot_version == "9db8ff1b057c1995ae4eb99027081ea8032bdfaa69b4b2b4859151bc70341624"
    consumer = SharedPersonaSnapshot.model_validate(fields | {"purchase_context": "consumer"})
    assert consumer.versioned().snapshot_version != plain.versioned().snapshot_version
    chosen = SharedPersonaSnapshot.model_validate(fields | {"researched_modules": ["role", "tools"]})
    assert chosen.versioned().snapshot_version != plain.versioned().snapshot_version
