"""README job lifecycle contract."""

from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def test_readme_documents_monitoring_cancel_and_no_native_pause_resume():
    readme = (ROOT / "README.md").read_text()
    assert "does not expose native pause/resume" in readme
    assert "get_job_status" in readme
    assert "get_job_log" in readme
    assert "cancel_job" in readme
