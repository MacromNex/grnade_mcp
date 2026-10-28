"""Negative controls for parser and input-boundary fixes."""
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "scripts"), str(ROOT)]


def test_bracket_validator_negative_control():
    from rna_structure_analysis import validate_dotbracket
    assert validate_dotbracket("((..))")[0] is True
    assert validate_dotbracket("((..])")[0] is False
    assert validate_dotbracket(")")[0] is False
    pseudoknot = ".((((((((..(.[[[[[....((((....))))..)..))))))))........(((..]]]]]..)))..."
    assert validate_dotbracket(pseudoknot)[0] is True


def test_job_id_validator_negative_control():
    from jobs.manager import JobManager
    with pytest.raises(ValueError):
        JobManager._validate_job_id("../escape")
    assert JobManager._validate_job_id("abc123") == "abc123"
