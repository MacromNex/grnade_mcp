"""Configured output-root alias contracts."""

from pathlib import Path
import sys

import pytest


ROOT = Path(__file__).resolve().parents[1]
for path in (ROOT / "src", ROOT / "scripts"):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))


def test_output_dir_allows_configured_symlink_alias(tmp_path, monkeypatch):
    import server

    primary = tmp_path / "primary"
    alias = tmp_path / "alias"
    primary.mkdir()
    alias.mkdir()
    link = primary / "linked"
    link.symlink_to(alias, target_is_directory=True)
    monkeypatch.setattr(server, "OUTPUT_ROOTS", (primary, alias), raising=False)

    resolved = server._resolve_output_dir(str(link / "job-output"))

    assert resolved == (alias / "job-output").resolve()


def test_output_dir_rejects_unconfigured_symlink_target(tmp_path, monkeypatch):
    import server

    primary = tmp_path / "primary"
    outside = tmp_path / "outside"
    primary.mkdir()
    outside.mkdir()
    link = primary / "linked"
    link.symlink_to(outside, target_is_directory=True)
    monkeypatch.setattr(server, "OUTPUT_ROOTS", (primary,), raising=False)

    with pytest.raises(ValueError):
        server._resolve_output_dir(str(link / "job-output"))
