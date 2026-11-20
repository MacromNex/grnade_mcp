"""MCP Server for gRNAde

Provides both synchronous and asynchronous (submit) APIs for RNA structure analysis,
evaluation, inverse design, and batch processing.
"""

from fastmcp import FastMCP
from pathlib import Path
from typing import Optional, List, Union, Dict, Any
from datetime import datetime
import sys
import json
import re
import os

# Setup paths
SCRIPT_DIR = Path(__file__).parent.resolve()
MCP_ROOT = SCRIPT_DIR.parent
SCRIPTS_DIR = MCP_ROOT / "scripts"
sys.path.insert(0, str(SCRIPT_DIR))
sys.path.insert(0, str(SCRIPTS_DIR))

from jobs.manager import job_manager

# Create MCP server
mcp = FastMCP("grnade")

DATA_ROOT = Path("/data1024/macromnex")
DEFAULT_OUTPUT_ROOT = DATA_ROOT / "tmp" / "grnade_mcp" / "mcp-outputs"
OUTPUT_ROOTS = tuple(
    Path(item).expanduser()
    for item in os.environ.get(
        "GRNADE_OUTPUT_ROOTS",
        f"{DATA_ROOT}{os.pathsep}/data1030/macromnex",
    ).split(os.pathsep)
    if item
)


def _resolve_output_dir(output_dir: Optional[str]) -> Path:
    path = Path(output_dir).expanduser() if output_dir else (
        DEFAULT_OUTPUT_ROOT / datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    )
    path = path.resolve()
    allowed_roots = tuple(root.resolve() for root in OUTPUT_ROOTS)
    if not any(path == root or root in path.parents for root in allowed_roots):
        raise ValueError(
            "output_dir must resolve under one of: "
            + ", ".join(str(root) for root in allowed_roots)
        )
    return path


def _error(message: str) -> dict:
    return {"status": "error", "error": message}

# ==============================================================================
# Job Management Tools (for async operations)
# ==============================================================================

@mcp.tool()
def get_job_status(job_id: str) -> dict:
    """
    Get the status of a submitted job.

    Args:
        job_id: The job ID returned from a submit_* function

    Returns:
        Dictionary with job status, timestamps, and any errors
    """
    return job_manager.get_job_status(job_id)


@mcp.tool()
def get_job_result(job_id: str) -> dict:
    """
    Get the results of a completed job.

    Args:
        job_id: The job ID of a completed job

    Returns:
        Dictionary with the job results or error if not completed
    """
    return job_manager.get_job_result(job_id)


@mcp.tool()
def get_job_log(job_id: str, tail: int = 50) -> dict:
    """
    Get log output from a running or completed job.

    Args:
        job_id: The job ID to get logs for
        tail: Number of lines from end (default: 50, use 0 for all)

    Returns:
        Dictionary with log lines and total line count
    """
    return job_manager.get_job_log(job_id, tail)


@mcp.tool()
def cancel_job(job_id: str) -> dict:
    """
    Cancel a running job.

    Args:
        job_id: The job ID to cancel

    Returns:
        Success or error message
    """
    return job_manager.cancel_job(job_id)


@mcp.tool()
def list_jobs(status: Optional[str] = None) -> dict:
    """
    List all submitted jobs.

    Args:
        status: Filter by status (pending, running, completed, failed, cancelled)

    Returns:
        List of jobs with their status
    """
    return job_manager.list_jobs(status)

# ==============================================================================
# Synchronous Tools (for fast operations < 10 min)
# ==============================================================================

@mcp.tool()
def analyze_rna_structure(
    secondary_structure: Optional[str] = None,
    sequence: Optional[str] = None,
    pdb_file: Optional[str] = None,
    predict_structure: bool = False,
    output_file: Optional[str] = None,
    verbose: bool = True
) -> dict:
    """
    Analyze RNA secondary structure properties and statistics.

    Fast operation suitable for single sequences (~30 seconds).
    Fully independent tool that validates dot-bracket notation and calculates
    structure statistics including base pairs, stems, loops, and pseudoknots.

    Args:
        secondary_structure: Secondary structure in dot-bracket notation
        sequence: RNA sequence (for structure prediction)
        pdb_file: Optional PDB file whose RNA sequence is analyzed
        predict_structure: Whether to predict structure from sequence
        output_file: Optional path to save results as JSON
        verbose: Include detailed analysis output

    Returns:
        Dictionary with structure analysis results, validation, and statistics

    Example:
        analyze_rna_structure(secondary_structure="(((...)))")
        analyze_rna_structure(sequence="GGGAAACCC", predict_structure=True)
    """
    # Import the script's main function
    try:
        from rna_structure_analysis import run_rna_structure_analysis

        result = run_rna_structure_analysis(
            secondary_structure=secondary_structure,
            sequence=sequence,
            pdb_file=pdb_file,
            predict_structure=predict_structure,
            output_file=output_file,
            verbose=verbose
        )
        if result.get("success") is False:
            return _error(result.get("error", "Structure analysis failed"))
        if result.get("status") == "partial":
            return {
                "status": "partial",
                "message": result.get("message"),
                **{k: v for k, v in result.items() if k not in {"status", "message"}},
            }
        if result.get("validation") and not result["validation"].get("is_valid", True):
            return _error(result["validation"].get("message", "Invalid structure"))
        return {"status": "success", **result}
    except ImportError as e:
        return {"status": "error", "error": f"Failed to import script: {e}"}
    except FileNotFoundError as e:
        return {"status": "error", "error": f"File not found: {e}"}
    except ValueError as e:
        return {"status": "error", "error": f"Invalid input: {e}"}
    except Exception as e:
        return {"status": "error", "error": f"Analysis failed: {str(e)}"}


@mcp.tool()
def evaluate_rna_sequences(
    sequences: Union[List[str], str],
    target_structure: str,
    native_sequence: Optional[str] = None,
    output_file: Optional[str] = None,
    use_basic_stats: bool = True,
    verbose: bool = True
) -> dict:
    """
    Evaluate RNA sequences using computational metrics.

    Fast operation suitable for small sequence sets (~1-2 minutes for <100 sequences).
    Uses graceful fallback to basic statistics when advanced models are unavailable.

    Args:
        sequences: List of RNA sequences or comma-separated string
        target_structure: Target secondary structure in dot-bracket notation
        native_sequence: Optional native sequence for SHAPE consistency
        output_file: Optional path to save results as CSV
        use_basic_stats: Whether to use basic statistics mode
        verbose: Include detailed evaluation output

    Returns:
        Dictionary with evaluation results and summary statistics

    Example:
        evaluate_rna_sequences(["GGGAAACCC", "AUCGAUCG"], "(((...)))")
        evaluate_rna_sequences("GGGAAACCC,AUCGAUCG", "(((...)))")
    """
    try:
        from rna_evaluation import run_rna_evaluation

        # Handle comma-separated string input
        if isinstance(sequences, str):
            sequences = [s.strip() for s in sequences.split(",")]

        result = run_rna_evaluation(
            sequences=sequences,
            target_structure=target_structure,
            native_sequence=native_sequence,
            output_file=output_file,
            config={"use_basic_stats": use_basic_stats, "verbose": verbose},
        )
        advanced = bool(result.get("advanced_evaluation_used", False))
        rows = []
        for row in result.get("rows", []):
            converted = dict(row)
            for key in (
                "openknot_score",
                "sc_score_ribonanzanet",
                "sc_score_ribonanzanet_ss",
            ):
                converted[key] = row.get(key) if advanced else None
            rows.append(converted)
        return {
            "status": "success",
            "results": rows,
            "summary_stats": result.get("summary_stats", {}),
            "advanced_evaluation_used": advanced,
            "output_file": result.get("output_file"),
            "metadata": result.get("metadata", {}),
        }
    except ImportError as e:
        return {"status": "error", "error": f"Failed to import script: {e}"}
    except FileNotFoundError as e:
        return {"status": "error", "error": f"File not found: {e}"}
    except ValueError as e:
        return {"status": "error", "error": f"Invalid input: {e}"}
    except Exception as e:
        return {"status": "error", "error": f"Evaluation failed: {str(e)}"}

# ==============================================================================
# Submit Tools (for long-running operations > 10 min)
# ==============================================================================

@mcp.tool()
def submit_rna_inverse_design(
    secondary_structure: Optional[str] = None,
    pdb_file: Optional[str] = None,
    mode: str = "2d",
    n_designs: int = 10,
    native_seq: Optional[str] = None,
    partial_seq: Optional[str] = None,
    temperature_min: float = 0.1,
    temperature_max: float = 1.0,
    output_dir: Optional[str] = None,
    job_name: Optional[str] = None
) -> dict:
    """
    Submit RNA inverse design for background processing.

    This operation generates RNA sequences that fold into specified 2D/3D structures
    using gRNAde models. May take >10 minutes depending on design complexity.

    Args:
        secondary_structure: Secondary structure in dot-bracket notation (2D mode)
        pdb_file: Path to PDB file (3D mode)
        mode: Design mode - "2d" or "3d"
        n_designs: Number of sequences to generate (default: 10)
        partial_seq: Partial sequence constraints (optional)
        temperature_min: Minimum sampling temperature (default: 0.1)
        temperature_max: Maximum sampling temperature (default: 1.0)
        output_dir: Directory to save outputs
        job_name: Optional name for the job (for easier tracking)

    Returns:
        Dictionary with job_id for tracking. Use:
        - get_job_status(job_id) to check progress
        - get_job_result(job_id) to get results when completed
        - get_job_log(job_id) to see execution logs

    Example:
        submit_rna_inverse_design(secondary_structure="(((...)))", native_seq="AAAACCCUU", mode="2d", n_designs=20)
        submit_rna_inverse_design(pdb_file="structure.pdb", mode="3d", n_designs=50)
    """
    if mode not in {"2d", "3d"}:
        return _error("mode must be '2d' or '3d'")
    if not isinstance(n_designs, int) or isinstance(n_designs, bool) or n_designs < 1:
        return _error("n_designs must be a positive integer")
    if n_designs > 1000:
        return _error("n_designs must not exceed 1000")
    if mode == "2d" and not secondary_structure:
        return _error("secondary_structure is required for 2d mode")
    if mode == "2d" and not native_seq:
        return _error("native_seq is required for 2d mode")
    if mode == "2d":
        from rna_structure_analysis import validate_dotbracket
        valid, message = validate_dotbracket(secondary_structure)
        if not valid:
            return _error(f"Invalid secondary_structure: {message}")
        if len(native_seq) != len(secondary_structure):
            return _error("native_seq length must match secondary_structure length")
        if set(native_seq.upper()) - set("ACGU"):
            return _error("native_seq may contain only A, C, G, U")
    if partial_seq:
        structure = secondary_structure or (
            None if not pdb_file else None
        )
        if structure and len(partial_seq) != len(structure):
            return _error("partial_seq length must match secondary_structure length")
        if set(partial_seq) - set("ACGU_"):
            return _error("partial_seq may contain only A, C, G, U, _")
    if mode == "3d" and not pdb_file:
        return _error("pdb_file is required for 3d mode")
    if pdb_file and not Path(pdb_file).is_file():
        return _error(f"PDB file not found: {pdb_file}")
    if not (0.0 < temperature_min <= temperature_max):
        return _error("temperatures must satisfy 0 < temperature_min <= temperature_max")
    try:
        resolved_output = _resolve_output_dir(output_dir)
    except ValueError as exc:
        return _error(str(exc))

    script_path = str(SCRIPTS_DIR / "rna_inverse_design.py")

    args = {
        "mode": mode,
        "total_samples": n_designs,
        "n_pass": n_designs,
        "n_samples": min(n_designs, 32),
        "temperature_min": temperature_min,
        "temperature_max": temperature_max,
        "output_dir": str(resolved_output),
    }

    if secondary_structure:
        args["secondary_structure"] = secondary_structure
    if pdb_file:
        args["pdb"] = pdb_file
    if native_seq:
        args["native_seq"] = native_seq
    if partial_seq:
        args["partial_seq"] = partial_seq

    return job_manager.submit_job(
        script_path=script_path,
        args=args,
        job_name=job_name or f"rna_design_{mode}_{n_designs}_sequences"
    )


@mcp.tool()
def submit_batch_rna_pipeline(
    targets_file: Optional[str] = None,
    pdb_dir: Optional[str] = None,
    targets: Optional[List[Dict[str, Any]]] = None,
    output_dir: Optional[str] = None,
    n_designs_per_target: int = 50,
    max_workers: Optional[int] = None,
    enable_evaluation: bool = True,
    enable_filtering: bool = True,
    max_results_per_target: int = 10,
    job_name: Optional[str] = None
) -> dict:
    """
    Submit batch RNA design pipeline for multiple targets.

    This operation runs high-throughput RNA design for multiple targets with
    evaluation and filtering. Can take >30 minutes for large datasets.

    Args:
        targets_file: Path to CSV file with target specifications
        pdb_dir: Directory containing PDB files to process
        targets: List of target dictionaries (alternative to files)
        output_dir: Directory to save all outputs
        n_designs_per_target: Number of sequences to generate per target (default: 50)
        max_workers: Maximum number of parallel workers (default: auto)
        enable_evaluation: Whether to run evaluation phase (default: True)
        enable_filtering: Whether to run filtering phase (default: True)
        max_results_per_target: Maximum results to keep per target (default: 10)
        job_name: Optional name for the job

    Returns:
        Dictionary with job_id for tracking the batch pipeline

    Example:
        submit_batch_rna_pipeline(targets_file="targets.csv", output_dir="results/batch")
        submit_batch_rna_pipeline(pdb_dir="structures/", n_designs_per_target=100)
    """
    if sum(bool(value) for value in (targets_file, pdb_dir, targets)) != 1:
        return _error("Exactly one of targets_file, pdb_dir, or targets is required")
    if targets_file and not Path(targets_file).is_file():
        return _error(f"Targets file not found: {targets_file}")
    if pdb_dir and not Path(pdb_dir).is_dir():
        return _error(f"PDB directory not found: {pdb_dir}")
    if not isinstance(n_designs_per_target, int) or n_designs_per_target < 1:
        return _error("n_designs_per_target must be a positive integer")
    if max_workers is not None and (not isinstance(max_workers, int) or max_workers < 1):
        return _error("max_workers must be a positive integer")
    if not isinstance(max_results_per_target, int) or max_results_per_target < 1:
        return _error("max_results_per_target must be a positive integer")
    try:
        resolved_output = _resolve_output_dir(output_dir)
    except ValueError as exc:
        return _error(str(exc))

    script_path = str(SCRIPTS_DIR / "batch_rna_pipeline.py")

    args = {
        "n_designs_per_target": n_designs_per_target,
        "no_evaluation": not enable_evaluation,
        "no_filtering": not enable_filtering,
        "max_results_per_target": max_results_per_target,
    }
    args["output_dir"] = str(resolved_output)

    if targets_file:
        args["targets_file"] = targets_file
    elif pdb_dir:
        args["pdb_dir"] = pdb_dir
    elif targets:
        import csv
        import re as _re
        resolved_output.mkdir(parents=True, exist_ok=True)
        target_file = resolved_output / "targets.csv"
        fieldnames = [
            "target_name", "pdb_file", "secondary_structure", "mode",
            "native_seq", "partial_seq", "description",
        ]
        with target_file.open("w", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=fieldnames)
            writer.writeheader()
            for item in targets:
                name = item.get("name") or item.get("target_name")
                if not isinstance(name, str) or not _re.fullmatch(r"[A-Za-z0-9_.-]{1,128}", name):
                    raise ValueError("target names may contain only letters, digits, dot, underscore, hyphen")
                writer.writerow({
                    "target_name": name,
                    "pdb_file": item.get("pdb_file", ""),
                    "secondary_structure": item.get("secondary_structure", ""),
                    "mode": item.get("mode", "2d"),
                    "native_seq": item.get("native_seq", ""),
                    "partial_seq": item.get("partial_seq", ""),
                    "description": item.get("description", ""),
                })
        args["targets_file"] = str(target_file)

    if max_workers:
        args["max_workers"] = max_workers

    return job_manager.submit_job(
        script_path=script_path,
        args=args,
        job_name=job_name or f"batch_pipeline_{n_designs_per_target}_per_target"
    )

# ==============================================================================
# Batch Processing Tools
# ==============================================================================

@mcp.tool()
def submit_batch_rna_evaluation(
    sequences_list: List[List[str]],
    target_structures: List[str],
    sequence_names: Optional[List[str]] = None,
    output_dir: Optional[str] = None,
    use_basic_stats: bool = True,
    job_name: Optional[str] = None
) -> dict:
    """
    Submit batch RNA sequence evaluation for multiple sequence sets.

    Processes multiple sets of sequences with their target structures in a single job.
    Suitable for evaluating sequences from multiple design runs.

    Args:
        sequences_list: List of sequence lists (one list per target)
        target_structures: List of target structures (one per sequence list)
        sequence_names: Optional names for each sequence set
        output_dir: Directory to save all outputs
        use_basic_stats: Whether to use basic statistics mode
        job_name: Optional name for the batch job

    Returns:
        Dictionary with job_id for tracking the batch evaluation

    Example:
        submit_batch_rna_evaluation(
            sequences_list=[["GGGAAACCC", "AUCGAUCG"], ["CCCCAAAAGGG"]],
            target_structures=["(((...)))", "((((...))))"]
        )
    """
    if not sequences_list or not target_structures:
        return _error("sequences_list and target_structures must be non-empty")
    if len(sequences_list) != len(target_structures):
        return _error("sequences_list and target_structures must have equal length")
    if any(not group for group in sequences_list):
        return _error("Each sequence set must be non-empty")
    if sequence_names is not None:
        if len(sequence_names) != len(sequences_list):
            return _error("sequence_names must match sequences_list length")
        if any(
            not isinstance(name, str) or not re.fullmatch(r"[A-Za-z0-9_.-]{1,128}", name)
            for name in sequence_names
        ):
            return _error(
                "sequence_names may contain only letters, digits, dot, underscore, hyphen"
            )
    try:
        resolved_output = _resolve_output_dir(output_dir)
    except ValueError as exc:
        return _error(str(exc))

    import tempfile
    resolved_output.mkdir(parents=True, exist_ok=True)

    # Create temporary input file
    batch_data = {
        "sequences_list": sequences_list,
        "target_structures": target_structures,
        "sequence_names": sequence_names or [f"set_{i}" for i in range(len(sequences_list))]
    }

    with tempfile.NamedTemporaryFile(
        mode='w', suffix='.json', dir=str(resolved_output), delete=False
    ) as f:
        json.dump(batch_data, f)
        batch_file = f.name

    script_path = str(SCRIPTS_DIR / "rna_evaluation.py")

    args = {
        "batch_file": batch_file,
        "output_dir": str(resolved_output),
        "basic_only": use_basic_stats,
        "target_structure": target_structures[0],
    }

    return job_manager.submit_job(
        script_path=script_path,
        args=args,
        job_name=job_name or f"batch_eval_{len(sequences_list)}_targets"
    )

# ==============================================================================
# Utility Tools
# ==============================================================================

@mcp.tool()
def validate_rna_inputs(
    sequence: Optional[str] = None,
    secondary_structure: Optional[str] = None,
    pdb_file: Optional[str] = None
) -> dict:
    """
    Validate RNA inputs before processing.

    Args:
        sequence: RNA sequence to validate
        secondary_structure: Secondary structure to validate
        pdb_file: PDB file path to validate

    Returns:
        Dictionary with validation results for each input
    """
    if not any((sequence, secondary_structure, pdb_file)):
        return _error("At least one RNA input is required")

    results = {"status": "success", "validation_results": {}}

    try:
        # Validate sequence
        if sequence:
            valid_bases = set("AUGC")
            sequence = sequence.upper().replace("T", "U")  # Convert DNA to RNA
            invalid_bases = set(sequence) - valid_bases

            if invalid_bases:
                results["validation_results"]["sequence"] = {
                    "valid": False,
                    "error": f"Invalid bases found: {invalid_bases}"
                }
            else:
                results["validation_results"]["sequence"] = {
                    "valid": True,
                    "length": len(sequence),
                    "gc_content": (sequence.count("G") + sequence.count("C")) / len(sequence)
                }

        # Validate secondary structure
        if secondary_structure:
            from rna_structure_analysis import validate_dotbracket
            is_valid, message = validate_dotbracket(secondary_structure)
            results["validation_results"]["secondary_structure"] = {
                "valid": is_valid,
                "message": message,
                "length": len(secondary_structure)
            }

        # Validate PDB file
        if pdb_file:
            pdb_path = Path(pdb_file)
            if pdb_path.exists():
                try:
                    with open(pdb_path, 'r') as f:
                        lines = f.readlines()

                    atom_lines = [line for line in lines if line.startswith(("ATOM", "HETATM"))]
                    parsed = False
                    try:
                        from Bio.PDB import PDBParser

                        structure = PDBParser(QUIET=True).get_structure("input", str(pdb_path))
                        parsed = any(True for _ in structure.get_atoms())
                        rna_residues = {
                            "A", "G", "C", "U", "ADE", "GUA", "CYT", "URA",
                        }
                        has_rna = any(
                            residue.get_resname().strip().upper() in rna_residues
                            for residue in structure.get_residues()
                        )
                    except Exception:
                        parsed = False
                        has_rna = False
                    valid = bool(atom_lines) and parsed and has_rna
                    results["validation_results"]["pdb_file"] = {
                        "valid": valid,
                        "exists": True,
                        "atom_count": len(atom_lines),
                        "file_size": pdb_path.stat().st_size,
                        **(
                            {"error": "PDB contains no parseable RNA residues"}
                            if not valid else {}
                        ),
                    }
                except Exception as e:
                    results["validation_results"]["pdb_file"] = {
                        "valid": False,
                        "exists": True,
                        "error": f"Failed to read PDB file: {e}"
                    }
            else:
                results["validation_results"]["pdb_file"] = {
                    "valid": False,
                    "exists": False,
                    "error": "PDB file does not exist"
                }

    except Exception as e:
        return {"status": "error", "error": f"Validation failed: {e}"}

    if any(not item.get("valid", False) for item in results["validation_results"].values()):
        results["status"] = "error"

    return results


@mcp.tool()
def get_example_data() -> dict:
    """
    Get information about available example datasets for testing.

    Returns:
        Dictionary with built-in example sequences, structures, and commands
    """
    examples = {
        "status": "success",
        "example_data": {
            "sequences": {
                "simple_hairpin": "GGGAAACCC",
                "complex_hairpin": "GGGGAAAACCCC",
                "longer_structure": "GGGCCCAAAUUUGGGCCC",
                "description": "Example RNA sequences for testing"
            },
            "secondary_structures": {
                "simple_hairpin": "(((...)))",
                "complex_hairpin": "((((....))))",
                "longer_structure": "(((....)))..(((..)))",
                "pseudoknot": "((([[[.)))]]]",
                "description": "Example secondary structures in dot-bracket notation"
            },
            "example_commands": {
                "structure_analysis": [
                    'analyze_rna_structure(secondary_structure="(((...)))")',
                    'analyze_rna_structure(sequence="GGGAAACCC", predict_structure=True)'
                ],
                "sequence_evaluation": [
                    'evaluate_rna_sequences(["GGGAAACCC", "AUCGAUCG"], "(((...)))")'
                ],
                "rna_design": [
                    'submit_rna_inverse_design(secondary_structure="(((...)))", native_seq="AAAACCCUU", mode="2d", n_designs=20)'
                ]
            }
        }
    }

    return examples


# ==============================================================================
# Entry Point
# ==============================================================================

if __name__ == "__main__":
    mcp.run()
