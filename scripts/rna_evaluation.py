#!/usr/bin/env python3
"""
Script: rna_evaluation.py
Description: Evaluate RNA sequences using computational metrics (OpenKnot, RibonanzaNet self-consistency)

Original Use Case: examples/use_case_2_rna_evaluation_fixed.py
Dependencies Removed: Inlined constants, simplified evaluation functions

Usage:
    python scripts/rna_evaluation.py --sequences_file sequences.csv --target_structure "((...))" --output evaluation_results.csv

Example:
    python scripts/rna_evaluation.py --sequences_file examples/data/sequences/evaluation_test_sequences.csv --target_structure "((((....))))" --output results/evaluation.csv
"""

# ==============================================================================
# Minimal Imports (only essential packages)
# ==============================================================================
import argparse
import os
import re
from pathlib import Path
from typing import Union, Optional, Dict, Any, List
import json

# Essential scientific packages
import pandas as pd
import numpy as np
import torch
from datetime import datetime

# ==============================================================================
# Configuration (extracted from use case)
# ==============================================================================
DEFAULT_CONFIG = {
    "ribonanza_model": "ribonanzanet.pt",
    "ribonanza_ss_model": "ribonanzanet_ss.pt",
    "device": "auto",  # "auto", "cpu", or "cuda"
    "batch_size": 32,
    "include_basic_stats": True,
    "verbose": True
}

# ==============================================================================
# Inlined Constants (from repo/geometric-rna-design/src/constants.py)
# ==============================================================================
# RNA nucleotides mapping
LETTER_TO_NUM = {"A": 0, "G": 1, "C": 2, "U": 3}

# ==============================================================================
# Inlined Utility Functions (simplified from repo)
# ==============================================================================
def sequences_to_indices(sequences: List[str]) -> np.ndarray:
    """Convert RNA sequences to numerical indices."""
    indices = []
    for seq in sequences:
        seq_indices = [LETTER_TO_NUM[nuc] for nuc in seq.upper() if nuc in LETTER_TO_NUM]
        indices.append(seq_indices)
    return indices


def calculate_gc_content(sequence: str) -> float:
    """Calculate GC content of an RNA sequence."""
    sequence = sequence.upper()
    gc_count = sequence.count('G') + sequence.count('C')
    return gc_count / len(sequence) if len(sequence) > 0 else 0.0


def get_repo_imports():
    """Lazy load repo imports to minimize startup time."""
    import sys
    from pathlib import Path

    # Add repo to path
    repo_path = Path(
        os.environ.get(
            "GRNADE_REPO_PATH",
            Path(__file__).parent.parent / "repo" / "geometric-rna-design",
        )
    )
    sys.path.insert(0, str(repo_path))

    try:
        from src.evaluator import (
            openknot_score_ribonanzanet,
            self_consistency_score_ribonanzanet,
            self_consistency_score_ribonanzanet_sec_struct
        )
        from tools.ribonanzanet.network import RibonanzaNet
        from tools.ribonanzanet_sec_struct.network import RibonanzaNetSS

        return {
            "openknot_score_ribonanzanet": openknot_score_ribonanzanet,
            "self_consistency_score_ribonanzanet": self_consistency_score_ribonanzanet,
            "self_consistency_score_ribonanzanet_sec_struct": self_consistency_score_ribonanzanet_sec_struct,
            "RibonanzaNet": RibonanzaNet,
            "RibonanzaNetSS": RibonanzaNetSS
        }
    except ImportError as e:
        raise ImportError(f"Could not import gRNAde modules: {e}. "
                         f"Make sure repo is at: {repo_path}")


def load_ribonanza_models(config: Dict[str, Any]):
    """Load RibonanzaNet models for evaluation."""
    imports = get_repo_imports()
    mcp_root = Path(__file__).parent.parent
    repo_root = Path(
        os.environ.get("GRNADE_REPO_PATH", mcp_root / "repo" / "geometric-rna-design")
    )
    search_roots = [
        Path(os.environ["GRNADE_MODELS_DIR"]) if os.environ.get("GRNADE_MODELS_DIR") else None,
        mcp_root / "models",
        mcp_root / "examples" / "data",
        repo_root / "checkpoints" / "ribonanzanet",
        repo_root / "checkpoints" / "ribonanzanet_sec_struct",
    ]

    def find(name: str) -> Path:
        for root in search_roots:
            if root and (root / name).is_file():
                return (root / name).resolve()
            if root and (root / Path(name).name).is_file():
                return (root / Path(name).name).resolve()
        raise FileNotFoundError(f"Model not found: {name}")

    ribonanza_path = find(config["ribonanza_model"])
    ribonanza_ss_path = find(config["ribonanza_ss_model"])
    ribonanza_config = repo_root / "tools" / "ribonanzanet" / "config.yaml"
    ribonanza_ss_config = repo_root / "tools" / "ribonanzanet_sec_struct" / "config.yaml"
    if not ribonanza_config.is_file() or not ribonanza_ss_config.is_file():
        raise FileNotFoundError("RibonanzaNet config files are missing from the gRNAde repo")

    # Set device
    if config["device"] == "auto":
        device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    else:
        device = torch.device(config["device"])

    ribonanza_model = imports["RibonanzaNet"](
        str(ribonanza_config), str(ribonanza_path), str(device)
    )
    ribonanza_ss_model = imports["RibonanzaNetSS"](
        str(ribonanza_ss_config), str(ribonanza_ss_path), str(device)
    )
    return ribonanza_model.to(device).eval(), ribonanza_ss_model.to(device).eval(), device


def evaluate_sequence_basic(sequence: str) -> Dict[str, Any]:
    """Calculate basic sequence statistics."""
    return {
        "length": len(sequence),
        "gc_content": calculate_gc_content(sequence),
        "a_count": sequence.upper().count('A'),
        "g_count": sequence.upper().count('G'),
        "c_count": sequence.upper().count('C'),
        "u_count": sequence.upper().count('U')
    }


def evaluate_sequence_advanced(
    sequence: str,
    target_structure: str,
    models: tuple,
    imports: dict,
    native_sequence: Optional[str] = None,
) -> Dict[str, Any]:
    """Evaluate sequence using advanced metrics (with error handling)."""
    ribonanza_model, ribonanza_ss_model, device = models

    if ribonanza_model is None or ribonanza_ss_model is None:
        return {
            "openknot_score": 0.0,
            "sc_score_ribonanzanet": 0.0,
            "sc_score_ribonanzanet_ss": 0.0
        }

    try:
        # Convert sequence to indices
        seq_indices = [LETTER_TO_NUM[nuc] for nuc in sequence.upper() if nuc in LETTER_TO_NUM]

        if len(seq_indices) == 0:
            return {
                "openknot_score": 0.0,
                "sc_score_ribonanzanet": 0.0,
                "sc_score_ribonanzanet_ss": 0.0
            }

        samples = np.asarray([seq_indices])
        mask = np.ones(len(seq_indices), dtype=bool)
        openknot_score = float(
            imports["openknot_score_ribonanzanet"](
                samples, target_structure, mask, ribonanza_model
            )[0]
        )
        sc_ribonanza = None
        if native_sequence:
            sc_ribonanza = float(
                imports["self_consistency_score_ribonanzanet"](
                    samples, native_sequence, mask, ribonanza_model
                )[0]
            )
        ss_values = imports["self_consistency_score_ribonanzanet_sec_struct"](
            samples, target_structure, mask, ribonanza_ss_model
        )
        sc_ribonanza_ss = float(np.asarray(ss_values).reshape(-1)[0])

        return {
            "openknot_score": openknot_score,
            "sc_score_ribonanzanet": sc_ribonanza,
            "sc_score_ribonanzanet_ss": sc_ribonanza_ss
        }

    except Exception as e:
        raise RuntimeError(f"Advanced evaluation failed: {e}") from e


# ==============================================================================
# Core Function (main logic extracted from use case)
# ==============================================================================
def run_rna_evaluation(
    sequences: Union[List[str], str, Path],
    target_structure: str,
    native_sequence: Optional[str] = None,
    output_file: Optional[Union[str, Path]] = None,
    config: Optional[Dict[str, Any]] = None,
    **kwargs
) -> Dict[str, Any]:
    """
    Evaluate RNA sequences using computational metrics.

    Args:
        sequences: List of RNA sequences, or path to CSV file containing sequences
        target_structure: Target secondary structure in dot-bracket notation
        output_file: Path to save results (optional)
        config: Configuration dict (uses DEFAULT_CONFIG if not provided)
        **kwargs: Override specific config parameters

    Returns:
        Dict containing:
            - results_df: DataFrame with evaluation results
            - summary_stats: Summary statistics
            - config_used: Configuration used
            - output_file: Path to output file (if saved)
            - metadata: Execution metadata

    Example:
        >>> result = run_rna_evaluation(
        ...     sequences=["GGGAAACCC", "AUCGAUCGAUC"],
        ...     target_structure="(((...)))",
        ...     output_file="results/evaluation.csv"
        ... )
        >>> print(result['results_df'])
    """
    # Setup configuration
    config = {**DEFAULT_CONFIG, **(config or {}), **kwargs}

    # Load sequences
    if isinstance(sequences, (str, Path)):
        # Load from file
        sequences_file = Path(sequences)
        if not sequences_file.exists():
            raise FileNotFoundError(f"Sequences file not found: {sequences_file}")

        df = pd.read_csv(sequences_file)
        if 'sequence' in df.columns:
            sequences_list = df['sequence'].tolist()
        elif 'seq' in df.columns:
            sequences_list = df['seq'].tolist()
        else:
            # Assume first column contains sequences
            sequences_list = df.iloc[:, 0].tolist()
    else:
        sequences_list = list(sequences)

    if config["verbose"]:
        print(f"🔬 Evaluating {len(sequences_list)} RNA sequences")
        print(f"Target structure: {target_structure}")

    # Only attempt model loading when advanced evaluation is explicitly requested.
    advanced_evaluation = False
    imports = None
    models = (None, None, None)
    advanced_error = None
    if not config.get("use_basic_stats", False):
        try:
            imports = get_repo_imports()
            models = load_ribonanza_models(config)
            advanced_evaluation = models[0] is not None
        except Exception as exc:
            advanced_error = str(exc)
        if not advanced_evaluation:
            raise RuntimeError(
                f"Advanced evaluation requested but unavailable: {advanced_error or 'model load failed'}"
            )

    # Evaluate sequences
    results = []

    for i, sequence in enumerate(sequences_list):
        if config["verbose"] and i % 10 == 0:
            print(f"Processing sequence {i+1}/{len(sequences_list)}")

        # Basic evaluation
        basic_stats = evaluate_sequence_basic(sequence)

        # Advanced evaluation (if available)
        if advanced_evaluation and imports:
            advanced_stats = evaluate_sequence_advanced(
                sequence, target_structure, models, imports, native_sequence
            )
        else:
            advanced_stats = {
                "openknot_score": None,
                "sc_score_ribonanzanet": None,
                "sc_score_ribonanzanet_ss": None
            }

        # Combine results
        result_row = {
            "sequence": sequence,
            **basic_stats,
            **advanced_stats
        }
        results.append(result_row)

    # Create results DataFrame
    results_df = pd.DataFrame(results)

    # Calculate summary statistics
    summary_stats = {
        "total_sequences": len(sequences_list),
        "mean_length": float(results_df["length"].mean()) if len(results_df) else 0.0,
        "mean_gc_content": float(results_df["gc_content"].mean()) if len(results_df) else 0.0,
        "mean_openknot_score": _finite_mean(results_df["openknot_score"]) if advanced_evaluation else None,
        "mean_sc_ribonanzanet": _finite_mean(results_df["sc_score_ribonanzanet"]) if advanced_evaluation else None,
        "mean_sc_ribonanzanet_ss": _finite_mean(results_df["sc_score_ribonanzanet_ss"]) if advanced_evaluation else None,
        "advanced_evaluation_used": advanced_evaluation
    }

    # Save output if requested
    output_path = None
    if output_file:
        output_path = Path(output_file)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        results_df.to_csv(output_path, index=False)

        if config["verbose"]:
            print(f"📁 Results saved to: {output_path}")

    return {
        "results_df": results_df,
        "rows": results_df.to_dict(orient="records"),
        "summary_stats": summary_stats,
        "advanced_evaluation_used": advanced_evaluation,
        "config_used": config,
        "output_file": str(output_path) if output_path else None,
        "metadata": {
            "target_structure": target_structure,
            "num_sequences": len(sequences_list),
            "advanced_evaluation": advanced_evaluation,
            "advanced_evaluation_used": advanced_evaluation,
            "advanced_error": advanced_error,
            "timestamp": datetime.now().isoformat()
        }
    }


def _finite_mean(values) -> Optional[float]:
    numeric = pd.to_numeric(values, errors="coerce").dropna()
    numeric = numeric[np.isfinite(numeric)]
    return float(numeric.mean()) if len(numeric) else None


# ==============================================================================
# CLI Interface
# ==============================================================================
def main():
    parser = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument('--sequences', help='Comma-separated sequences or path to CSV file')
    parser.add_argument('--sequences_file', help='Path to CSV file containing sequences')
    parser.add_argument('--native_sequence', help='Native RNA sequence for SHAPE comparison')
    parser.add_argument('--target_structure', help='Target secondary structure')
    parser.add_argument('--output', help='Output CSV file path')
    parser.add_argument('--output_dir', help='Output directory (batch mode)')
    parser.add_argument('--batch_file', help='JSON batch specification')
    parser.add_argument('--basic_only', action='store_true', help='Basic statistics only')
    parser.add_argument('--config', help='Config file (JSON)')
    parser.add_argument('--verbose', action='store_true', help='Verbose output')

    args = parser.parse_args()

    # Load config if provided
    config = None
    if args.config:
        with open(args.config) as f:
            config = json.load(f)
    if config is None:
        config = {}
    if args.verbose:
        config["verbose"] = True

    if args.batch_file:
        batch = json.load(open(args.batch_file))
        sequences_list = batch.get("sequences_list", [])
        target_structures = batch.get("target_structures", [])
        names = batch.get("sequence_names") or [
            f"set_{index}" for index in range(len(sequences_list))
        ]
        if len(sequences_list) != len(target_structures):
            parser.error("Batch sequences_list and target_structures length mismatch")
        output_dir = Path(args.output_dir or Path(args.batch_file).parent)
        output_dir.mkdir(parents=True, exist_ok=True)
        combined = []
        for name, sequences, target in zip(names, sequences_list, target_structures):
            safe_name = str(name)
            if not re.fullmatch(r"[A-Za-z0-9_.-]{1,128}", safe_name):
                raise ValueError(
                    "sequence_names may contain only letters, digits, dot, underscore, hyphen"
                )
            result = run_rna_evaluation(
                sequences=sequences,
                target_structure=target,
                output_file=output_dir / f"{safe_name}.csv",
                config={**config, "use_basic_stats": args.basic_only},
            )
            combined.append(
                {"name": safe_name, **result["metadata"], "summary_stats": result["summary_stats"]}
            )
        json.dump(combined, open(output_dir / "batch_evaluation.json", "w"), indent=2)
        print(f"✅ Success: Evaluated {len(combined)} sequence sets")
        return 0

    if not args.target_structure:
        parser.error("--target_structure is required outside batch mode")

    if args.sequences_file:
        sequences_input = args.sequences_file
    elif args.sequences:
        if ',' in args.sequences:
            sequences_input = args.sequences.split(',')
        else:
            sequences_input = [args.sequences]
    else:
        parser.error("Must provide either --sequences or --sequences_file")

    # Add CLI options to config
    config['use_basic_stats'] = args.basic_only

    # Run evaluation
    try:
        result = run_rna_evaluation(
            sequences=sequences_input,
            target_structure=args.target_structure,
            native_sequence=args.native_sequence,
            output_file=args.output,
            config=config
        )

        print(f"✅ Success: Evaluated {result['metadata']['num_sequences']} sequences")
        if result.get('output_file'):
            print(f"📁 Output saved to: {result['output_file']}")

        # Print summary
        stats = result['summary_stats']
        print(f"\n📊 Summary Statistics:")
        print(f"   Mean length: {stats['mean_length']:.1f}")
        print(f"   Mean GC content: {stats['mean_gc_content']:.3f}")
        if stats['advanced_evaluation_used']:
            print(f"   Mean OpenKnot score: {stats['mean_openknot_score']:.3f}")
            print(f"   Mean SC (RibonanzaNet): {stats['mean_sc_ribonanzanet']:.3f}")
            print(f"   Mean SC (RibonanzaNet SS): {stats['mean_sc_ribonanzanet_ss']:.3f}")
        else:
            print("   Advanced scores: Not available (models not loaded)")

    except Exception as e:
        print(f"❌ Error: {e}")
        return 1

    return 0


if __name__ == '__main__':
    exit(main())
