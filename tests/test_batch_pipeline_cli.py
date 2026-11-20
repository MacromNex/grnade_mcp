"""Batch pipeline CLI failure semantics."""

import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
for path in (ROOT / "src", ROOT / "scripts"):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))


def test_batch_pipeline_cli_fails_when_no_targets_are_eligible(monkeypatch, tmp_path):
    import batch_rna_pipeline

    monkeypatch.setattr(
        batch_rna_pipeline,
        "run_batch_rna_pipeline",
        lambda **kwargs: {
            "summary": {
                "successful_designs": 0,
                "total_targets": 0,
            },
            "output_dir": str(tmp_path),
        },
    )
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "batch_rna_pipeline.py",
            "--targets",
            "[]",
            "--output_dir",
            str(tmp_path),
        ],
    )

    assert batch_rna_pipeline.main() == 1
