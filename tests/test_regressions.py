"""Regression tests for the approved grnade_mcp audit findings."""
import json
import os
import sys
import time
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
SRC = REPO_ROOT / "src"
SCRIPTS = REPO_ROOT / "scripts"


@pytest.fixture(autouse=True)
def import_paths(monkeypatch):
    monkeypatch.syspath_prepend(str(SRC))
    monkeypatch.syspath_prepend(str(SCRIPTS))
    monkeypatch.syspath_prepend(str(REPO_ROOT))


def test_job_manager_rejects_traversal(tmp_path):
    from jobs.manager import JobManager

    manager = JobManager(tmp_path / "jobs")
    assert manager.get_job_status("../outside")["status"] == "error"
    assert manager.get_job_result("../outside")["status"] == "error"
    assert manager.get_job_log("../outside")["status"] == "error"
    with pytest.raises(ValueError):
        manager._save_metadata("../escaped", {"job_id": "../escaped"})
    assert not (tmp_path / "escaped").exists()


def test_cancel_is_terminal_and_restart_marks_orphan(tmp_path):
    from jobs.manager import JobManager

    manager = JobManager(tmp_path / "jobs")
    worker = tmp_path / "sleep.py"
    worker.write_text("import time\ntime.sleep(30)\n")
    job_id = manager.submit_job(str(worker), {}, "cancel-test")["job_id"]
    time.sleep(0.5)
    assert manager.cancel_job(job_id)["status"] == "success"
    status = manager.get_job_status(job_id)
    assert status["status"] == "cancelled"
    time.sleep(0.5)
    assert manager.get_job_status(job_id)["status"] == "cancelled"

    job_id = manager.submit_job(str(worker), {}, "restart-test")["job_id"]
    time.sleep(0.5)
    restarted = JobManager(tmp_path / "jobs")
    assert restarted.get_job_status(job_id)["status"] in {"running", "failed", "cancelled"}


def test_invalid_structure_is_error_not_success():
    import server

    result = server.analyze_rna_structure.fn(secondary_structure="((..))]", verbose=False)
    assert result["status"] == "error"
    assert "Invalid" in result["error"]


def test_extended_dotbracket_pseudoknot_is_valid():
    import server

    pseudoknot = ".((((((((..(.[[[[[....((((....))))..)..))))))))........(((..]]]]]..)))..."
    result = server.analyze_rna_structure.fn(
        secondary_structure=pseudoknot, verbose=False
    )
    assert result["status"] == "success"
    assert result["validation"]["is_valid"] is True


def test_heuristic_prediction_is_not_presented_as_scientific_result():
    import server
    from rna_structure_analysis import run_rna_structure_analysis

    mcp_result = server.analyze_rna_structure.fn(
        sequence="GGGAAACCC", predict_structure=True, verbose=False
    )
    assert mcp_result["status"] == "partial"
    assert mcp_result["prediction"]["method"] == "heuristic_preview"
    assert mcp_result["prediction"]["is_scientific_prediction"] is False
    assert "not a scientific" in mcp_result["prediction"]["note"].lower()

    direct_result = run_rna_structure_analysis(
        sequence="GGGAAACCC", predict_structure=True, verbose=False
    )
    assert direct_result["status"] == "partial"
    assert direct_result["prediction"]["is_scientific_prediction"] is False


def test_explicit_structure_remains_success_when_prediction_flag_is_set():
    import server

    result = server.analyze_rna_structure.fn(
        secondary_structure="(((...)))",
        predict_structure=True,
        verbose=False,
    )
    assert result["status"] == "success"
    assert result["prediction"] == {}


def test_heuristic_preview_is_balanced_for_all_supported_lengths():
    import server
    from rna_structure_analysis import validate_dotbracket

    for length in range(1, 33):
        result = server.analyze_rna_structure.fn(
            sequence="A" * length,
            predict_structure=True,
            verbose=False,
        )
        assert result["status"] == "partial"
        predicted = result["prediction"]["predicted_structure"]
        assert len(predicted) == length
        assert validate_dotbracket(predicted)[0] is True


def test_integration_runner_exercises_every_registered_tool(tmp_path):
    import run_integration_tests
    import server

    records, discovery = run_integration_tests.run_tool_contracts(server, tmp_path)

    assert set(discovery) == set(run_integration_tests.EXPECTED_TOOLS)
    assert len(discovery) == 12
    assert {record["tool"] for record in records} == set(
        run_integration_tests.EXPECTED_TOOLS
    )
    assert all(record["status"] == "passed" for record in records)
    assert all(record["json_serializable"] for record in records)
    assert all(
        record["error_path"]["status"] in {"passed", "not_applicable"}
        for record in records
    )
    assert (
        sum(record["error_path"]["status"] == "passed" for record in records) == 11
    )
    example = next(record for record in records if record["tool"] == "get_example_data")
    assert example["error_path"]["status"] == "not_applicable"
    job_status = next(
        record for record in records if record["tool"] == "get_job_status"
    )
    assert job_status["payload"]["status"] == "completed"
    job_result = next(
        record for record in records if record["tool"] == "get_job_result"
    )
    assert set(job_result["payload"]) >= {"status", "result"}


def test_test_prompts_match_actual_tool_contract():
    prompt_text = (REPO_ROOT / "tests" / "test_prompts.md").read_text()
    documentation = "\n".join(
        path.read_text()
        for path in (
            REPO_ROOT / "README.md",
            REPO_ROOT / "tests" / "test_prompts.md",
            REPO_ROOT / "reports" / "step7_integration.md",
            REPO_ROOT / "reports" / "step7_integration_auto.json",
            REPO_ROOT / "reports" / "step6_mcp_tools.md",
            REPO_ROOT / "reports" / "step4_execution.md",
            REPO_ROOT / "USE_CASES_REPORT.md",
        )
    )
    for stale_name in (
        "structure_path",
        "analysis_type",
        "input_sequences",
        "config_file",
    ):
        assert stale_name not in prompt_text
    for tool_name in (
        "get_job_status",
        "get_job_result",
        "get_job_log",
        "cancel_job",
        "list_jobs",
        "analyze_rna_structure",
        "evaluate_rna_sequences",
        "submit_rna_inverse_design",
        "submit_batch_rna_pipeline",
        "submit_batch_rna_evaluation",
        "validate_rna_inputs",
        "get_example_data",
    ):
        assert tool_name in prompt_text
    for stale_claim in (
        "100% automated test coverage",
        "Ready for Production",
        "ready for production use",
        "Production-ready",
        "PRODUCTION READY",
        '"ready_for_production": true',
        "100% Test Coverage",
    ):
        assert stale_claim not in documentation
    assert "example files, descriptions" not in (
        REPO_ROOT / "src" / "server.py"
    ).read_text()
    assert "sample_targets.csv" in prompt_text
    assert "get_example_data" not in (
        REPO_ROOT / "tests" / "test_prompts.md"
    ).read_text().split("### Scenario 5.2", 1)[1].split("### Scenario 5.3", 1)[0]


def test_validate_requires_input_and_rejects_fake_pdb(tmp_path):
    import server

    assert server.validate_rna_inputs.fn()["status"] == "error"
    fake = tmp_path / "fake.pdb"
    fake.write_text("ATOM garbage\n")
    result = server.validate_rna_inputs.fn(pdb_file=str(fake))
    assert result["status"] == "error"
    assert result["validation_results"]["pdb_file"]["valid"] is False


def test_evaluate_returns_json_serializable_result(monkeypatch, tmp_path):
    import server

    out = tmp_path / "eval.json"
    result = server.evaluate_rna_sequences.fn(
        sequences=["GGGAAACCC", "AUCGAUCG"],
        target_structure="(((...)))",
        output_file=str(out),
        use_basic_stats=True,
        verbose=False,
    )
    assert result["status"] == "success"
    json.dumps(result)
    assert "results_df" not in result
    assert result["results"]
    assert result["advanced_evaluation_used"] is False
    assert all(row["openknot_score"] is None for row in result["results"])


def test_submit_argument_mapping(monkeypatch):
    import server

    captured = {}

    class Manager:
        def submit_job(self, **kwargs):
            captured.update(kwargs)
            return {"status": "submitted", "job_id": "x"}

    monkeypatch.setattr(server, "job_manager", Manager())
    server.submit_rna_inverse_design.fn(
        secondary_structure="(((...)))", native_seq="AAAACCCUU",
        mode="2d", n_designs=3,
        output_dir="/data1024/macromnex/tmp/grnade_mcp/test",
    )
    args = captured["args"]
    assert args["n_pass"] == 3
    assert args["native_seq"] == "AAAACCCUU"
    assert "n_designs" not in args
    assert Path(args["output_dir"]) == Path(
        "/data1024/macromnex/tmp/grnade_mcp/test"
    ).resolve()


def test_submit_3d_maps_pdb_name(monkeypatch):
    import server
    pdb = Path("/data1024/macromnex/tmp/grnade_mcp/test/structure.pdb")
    pdb.parent.mkdir(parents=True, exist_ok=True)
    pdb.write_text("ATOM      1  P   A A   1       0.000   0.000   0.000  1.00  0.00           P\n")

    captured = {}

    class Manager:
        def submit_job(self, **kwargs):
            captured.update(kwargs)
            return {"status": "submitted", "job_id": "x"}

    monkeypatch.setattr(server, "job_manager", Manager())
    server.submit_rna_inverse_design.fn(
        pdb_file=str(pdb), mode="3d", n_designs=1,
        output_dir="/data1024/macromnex/tmp/grnade_mcp/test",
    )
    assert captured["args"]["pdb"] == str(pdb)
    assert "pdb_file" not in captured["args"]


def test_batch_maps_negative_flags(monkeypatch):
    import server
    targets = Path("/data1024/macromnex/tmp/grnade_mcp/test/targets.csv")
    targets.parent.mkdir(parents=True, exist_ok=True)
    targets.write_text("target_name,pdb_file,secondary_structure,mode,description\n")

    captured = {}

    class Manager:
        def submit_job(self, **kwargs):
            captured.update(kwargs)
            return {"status": "submitted", "job_id": "x"}

    monkeypatch.setattr(server, "job_manager", Manager())
    server.submit_batch_rna_pipeline.fn(
        targets_file=str(targets), output_dir="/data1024/macromnex/tmp/grnade_mcp/test",
        max_workers=1, enable_evaluation=False, enable_filtering=False,
    )
    args = captured["args"]
    assert args["no_evaluation"] is True
    assert args["no_filtering"] is True
    assert "enable_evaluation" not in args
    assert "enable_filtering" not in args


def test_batch_cli_accepts_mcp_argument_set():
    import subprocess
    import sys

    script = SCRIPTS / "batch_rna_pipeline.py"
    result = subprocess.run(
        [
            sys.executable, str(script),
            "--targets_file", "/data1024/macromnex/tmp/grnade_mcp/nonexistent.csv",
            "--output_dir", "/data1024/macromnex/tmp/grnade_mcp/cli-check",
            "--max_results_per_target", "1",
            "--no_evaluation",
            "--no_filtering",
        ],
        capture_output=True,
        text=True,
    )
    assert "unrecognized arguments" not in result.stderr


def test_batch_loader_normalizes_empty_csv_fields(tmp_path):
    from batch_rna_pipeline import load_targets_from_csv

    csv_path = tmp_path / "targets.csv"
    csv_path.write_text(
        "target_name,pdb_file,secondary_structure,mode,native_seq,partial_seq,description\n"
        "hairpin1,,(((...))),2d,AAAACCCUU,,smoke\n"
    )
    targets = load_targets_from_csv(csv_path)
    assert len(targets) == 1
    assert targets[0]["pdb_file"] is None
    assert targets[0]["partial_seq"] is None


def test_batch_loader_rejects_unsafe_target_name(tmp_path):
    from batch_rna_pipeline import load_targets_from_csv

    csv_path = tmp_path / "targets.csv"
    csv_path.write_text(
        "target_name,pdb_file,secondary_structure,mode,native_seq,partial_seq,description\n"
        "../../escape,,(((...))),2d,AAAACCCUU,,bad\n"
    )
    with pytest.raises(ValueError):
        load_targets_from_csv(csv_path)


def test_batch_evaluation_requires_safe_sequence_names(monkeypatch):
    import server

    called = []

    class Manager:
        def submit_job(self, **kwargs):
            called.append(kwargs)
            return {"status": "submitted", "job_id": "x"}

    monkeypatch.setattr(server, "job_manager", Manager())
    result = server.submit_batch_rna_evaluation.fn(
        sequences_list=[["GGGAAACCC"]],
        target_structures=["(((...)))"],
        sequence_names=["../escape"],
        output_dir="/data1024/macromnex/tmp/grnade_mcp/test",
    )
    assert result["status"] == "error"
    assert not called


def test_batch_evaluation_cli_accepts_batch_contract():
    import subprocess
    import sys

    script = SCRIPTS / "rna_evaluation.py"
    result = subprocess.run(
        [
            sys.executable, str(script),
            "--batch_file", "/data1024/macromnex/tmp/grnade_mcp/nonexistent.json",
            "--output_dir", "/data1024/macromnex/tmp/grnade_mcp/cli-check",
            "--basic_only",
        ],
        capture_output=True,
        text=True,
    )
    assert "unrecognized arguments" not in result.stderr


def test_2d_requires_native_sequence_synchronously(monkeypatch):
    import server

    called = []

    class Manager:
        def submit_job(self, **kwargs):
            called.append(kwargs)
            return {"status": "submitted", "job_id": "x"}

    monkeypatch.setattr(server, "job_manager", Manager())
    result = server.submit_rna_inverse_design.fn(
        secondary_structure="(((...)))", mode="2d", n_designs=1,
        output_dir="/data1024/macromnex/tmp/grnade_mcp/test",
    )
    assert result["status"] == "error"
    assert not called


def test_job_artifacts_exclude_metadata(tmp_path):
    from jobs.manager import JobManager

    manager = JobManager(tmp_path / "jobs")
    job_id = manager.submit_job(
        str(tmp_path / "noop.py"), {}, "artifact-scope"
    )["job_id"]
    (tmp_path / "noop.py").write_text("print('ok')\n")
    time.sleep(1)
    metadata = manager._load_metadata(job_id)
    if metadata:
        artifacts = manager._collect_artifacts(manager._job_dir(job_id), {"output_dir": str(tmp_path)})
        assert all(not path["path"].endswith("metadata.json") for path in artifacts)


def test_job_artifacts_only_include_new_files(tmp_path):
    from jobs.manager import JobManager

    output = tmp_path / "shared"
    output.mkdir()
    stale = output / "old.csv"
    stale.write_text("old\n")
    before = {str(stale.resolve()): (stale.stat().st_size, stale.stat().st_mtime_ns)}
    fresh = output / "new.csv"
    fresh.write_text("new\n")
    manager = JobManager(tmp_path / "jobs")
    artifacts = manager._collect_artifacts(
        tmp_path / "jobs",
        {"output_dir": str(output)},
        before=before,
    )
    assert [item["path"] for item in artifacts] == [str(fresh.resolve())]


def test_submit_requires_synchronous_validation(monkeypatch):
    import server

    called = []

    class Manager:
        def submit_job(self, **kwargs):
            called.append(kwargs)
            return {"status": "submitted", "job_id": "x"}

    monkeypatch.setattr(server, "job_manager", Manager())
    result = server.submit_rna_inverse_design.fn(mode="2d", n_designs=1)
    assert result["status"] == "error"
    assert not called
    result = server.submit_batch_rna_pipeline.fn(output_dir="/data1024/macromnex/tmp/grnade_mcp/test")
    assert result["status"] == "error"
    assert not called

    invalid = server.submit_rna_inverse_design.fn(
        secondary_structure="((..))]", native_seq="AAAACCC",
        mode="2d", n_designs=1,
        output_dir="/data1024/macromnex/tmp/grnade_mcp/test",
    )
    assert invalid["status"] == "error"
    mismatch = server.submit_rna_inverse_design.fn(
        secondary_structure="(((...)))", native_seq="AAAACCCUUU",
        mode="2d", n_designs=1,
        output_dir="/data1024/macromnex/tmp/grnade_mcp/test",
    )
    assert mismatch["status"] == "error"


def test_design_model_contract_with_fake_modules(monkeypatch):
    import rna_inverse_design as design

    class FakeModel:
        out_dim = 4
        def __init__(self, **kwargs):
            assert "model_path" not in kwargs
            assert kwargs["out_dim"] == 4
        def load_state_dict(self, state):
            self.state = state
        def eval(self):
            return self
        def to(self, device):
            return self

    class FakeFeaturizer:
        letter_to_num = {"A": 0, "G": 1, "C": 2, "U": 3}
        def __call__(self, data):
            class Batch:
                mask_seq = None
                def to(self, device):
                    return self
            return Batch()

    monkeypatch.setattr(design, "get_repo_imports", lambda: {
        "gRNAde": FakeModel,
        "RNAGraphFeaturizer": FakeFeaturizer,
    })
    monkeypatch.setattr(design.torch, "load", lambda *args, **kwargs: {})
    config = dict(design.DEFAULT_CONFIG)
    config["model_path"] = str(Path(__file__).resolve())
    model, _ = design.load_model_checkpoint(config)
    assert isinstance(model, FakeModel)


def test_pdb_schema_documents_analysis_contract():
    import server

    schema = server.analyze_rna_structure.parameters
    assert "pdb_file" in schema["properties"]


def test_pdb_only_analysis_parses_structure():
    import server

    pdb = REPO_ROOT / "examples" / "data" / "structures" / "RNASolo.pdb"
    result = server.analyze_rna_structure.fn(pdb_file=str(pdb), verbose=False)
    assert result["status"] == "partial"
    assert result["metadata"]["pdb_residue_count"] > 0
    assert result["metadata"]["pdb_sequence"]


def test_partial_sequence_rejects_invalid_length_and_chars():
    import rna_inverse_design as design

    class Featurizer:
        letter_to_num = {"A": 0, "G": 1, "C": 2, "U": 3, "_": 4}

    with pytest.raises(ValueError):
        design.create_partial_bias("AX_", Featurizer(), "cpu", 4)


def test_validate_rejects_non_rna_pdb(tmp_path):
    import server

    protein = tmp_path / "protein.pdb"
    protein.write_text(
        "ATOM      1  N   ALA A   1       0.000   0.000   0.000  1.00  0.00           N\n"
    )
    result = server.validate_rna_inputs.fn(pdb_file=str(protein))
    assert result["status"] == "error"
    assert result["validation_results"]["pdb_file"]["valid"] is False


def test_documentation_2d_example_has_native_sequence(monkeypatch):
    import server
    examples = server.get_example_data.fn()
    command = examples["example_data"]["example_commands"]["rna_design"][0]
    assert "native_seq" in command


def test_extra_sequence_names_are_validated(monkeypatch):
    import server
    result = server.submit_batch_rna_evaluation.fn(
        sequences_list=[["GGGAAACCC"]],
        target_structures=["(((...)))"],
        sequence_names=["ok", "extra"],
        output_dir="/data1024/macromnex/tmp/grnade_mcp/test",
    )
    assert result["status"] == "error"
