"""The start-up prefetch reads what an import will need and can never stop the API from starting."""

import pytest

from personascore.general.backend import prefetch


@pytest.mark.unit
def test_reads_only_what_an_import_loads(tmp_path):
    (tmp_path / "pkg" / "__pycache__").mkdir(parents=True)
    (tmp_path / "pkg" / "__pycache__" / "a.cpython-313.pyc").write_bytes(b"12345")
    (tmp_path / "pkg" / "native.so").write_bytes(b"123")
    (tmp_path / "pkg" / "a.py").write_bytes(b"source is only checked, not read")
    assert prefetch.prefetch([tmp_path]) == (2, 8)


@pytest.mark.unit
def test_an_unreadable_file_or_missing_folder_is_skipped(tmp_path):
    (tmp_path / "gone.so").symlink_to(tmp_path / "nowhere")
    (tmp_path / "kept.so").write_bytes(b"1")
    assert prefetch.prefetch([tmp_path, tmp_path / "missing"]) == (1, 1)
