"""Static previews resolve only bundled resource paths."""

from pathlib import Path

import pytest

from personascore.sites.backend.local_preview import ORIGIN, preview_path

pytestmark = [pytest.mark.unit]


def test_local_preview_loads_bundled_styles_and_refuses_outside_targets(tmp_path: Path):
    """Outside files stay inaccessible even through an in-bundle symlink."""
    bundle = tmp_path / "bundle"
    bundle.mkdir()
    entry = bundle / "index.html"
    entry.write_text("<h1>Hello</h1>")
    styles = bundle / "styles.css"
    styles.write_text("h1 { color: red }")
    outside = tmp_path / "outside.css"
    outside.write_text("h1 { color: blue }")
    (bundle / "outside.css").symlink_to(outside)
    assert preview_path(entry, f"{ORIGIN}/styles.css", "stylesheet") == styles.resolve()
    assert preview_path(entry, f"{ORIGIN}/outside.css", "stylesheet") is None
    assert preview_path(entry, "https://example.com/styles.css", "stylesheet") is None


@pytest.mark.subprocess
@pytest.mark.slow
async def test_static_preview_captures_the_page_without_running_its_script(tmp_path: Path):
    """Static capture never executes the embedded script and still produces screen evidence."""
    from personascore.ontology.backend.enums import Viewport
    from personascore.sites.backend.local_preview import capture_html

    entry = tmp_path / "index.html"
    entry.write_text("<h1>Visible offer</h1><script>document.body.remove()</script>")
    captured = await capture_html(entry, Viewport.desktop)
    assert captured.text == "Visible offer"
    assert captured.pdf and captured.pdf.startswith(b"%PDF-")


@pytest.mark.subprocess
@pytest.mark.slow
def test_terminal_preview_writes_pdf_and_preserves_existing_output(tmp_path, monkeypatch):
    """The terminal can upload the rendered PDF and a retry cannot overwrite another file."""
    import sys

    from personascore.sites.backend.local_preview import main

    entry = tmp_path / "offer.html"
    entry.write_text("<h1>Seasonal offer</h1>")
    output = tmp_path / "offer.pdf"
    monkeypatch.setattr(sys, "argv", ["local_preview", str(entry), str(output), "desktop"])
    main()
    assert output.read_bytes().startswith(b"%PDF-")
    output.write_bytes(b"keep")
    with pytest.raises(FileExistsError):
        main()
    assert output.read_bytes() == b"keep"
