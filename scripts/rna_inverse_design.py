#!/usr/bin/env python3
"""
Script: rna_inverse_design.py
Description: RNA Inverse Design using gRNAde - Generate RNA sequences that fold into specified structures

Original Use Case: examples/use_case_1_rna_inverse_design_fixed.py
Dependencies Removed: Inlined constants, simplified repo imports

Usage:
    python scripts/rna_inverse_design.py --secondary_structure "((((....))))" --mode 2d --n_pass 5 --output_dir results/rna_design

Example:
    python scripts/rna_inverse_design.py --secondary_structure "((((....))))" --mode 2d --output_dir results/test
"""

# ==============================================================================
# Minimal Imports (only essential packages)
# ==============================================================================
import argparse
import os
import random
from pathlib import Path
from typing import Union, Optional, Dict, Any
import json

# Essential scientific packages
import numpy as np
import pandas as pd
import torch
import torch.nn.functional as F
from datetime import datetime

# ==============================================================================
# Configuration (extracted from use case)
# ==============================================================================
DEFAULT_CONFIG = {
    "model_checkpoint": "gRNAde_drop3d@0.75_maxlen@500.h5",
    "model_path": None,
    "native_seq": None,
    "mode": "2d",  # "2d" or "3d"
    "total_samples": 32,
    "n_samples": 32,
    "n_pass": 32,
    "temperature_min": 0.1,
    "temperature_max": 1.0,
    "seed": 42,
    "device": "cpu",
    "node_in_dim": (15, 4),
    "node_h_dim": (128, 16),
    "edge_in_dim": (132, 3),
    "edge_h_dim": (64, 4),
    "num_layers": 4,
    "drop_rate": 0.5,
    "out_dim": 4,
    "radius": 0.0,
    "top_k": 32,
    "num_rbf": 32,
    "num_posenc": 32,
    "max_num_conformers": 1,
    "noise_scale": 0.1,
    "drop_prob_3d": 0.75,
}

# ==============================================================================
# Inlined Constants (from repo/geometric-rna-design/src/constants.py)
# ==============================================================================
# RNA nucleotides mapping
LETTER_TO_NUM = {"A": 0, "G": 1, "C": 2, "U": 3}
NUM_TO_LETTER = {0: "A", 1: "G", 2: "C", 3: "U"}
FILL_VALUE = 1e-5

# ==============================================================================
# Inlined Utility Functions (simplified from repo)
# ==============================================================================
def set_seed(seed: int) -> None:
    """Set random seeds for reproducibility."""
    random.seed(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)
    if torch.cuda.is_available():
        torch.cuda.manual_seed(seed)
        torch.cuda.manual_seed_all(seed)


def create_partial_seq_logit_bias(partial_seq, device, model_out_dim=4):
    """Create logit bias from partial sequence constraints."""
    if partial_seq is None:
        return None

    bias = torch.zeros(len(partial_seq), model_out_dim, device=device)
    nucleotide_map = {'A': 0, 'G': 1, 'C': 2, 'U': 3}

    for i, nucleotide in enumerate(partial_seq):
        if nucleotide in nucleotide_map:
            # Set high bias for the specified nucleotide, very negative for others
            bias[i, :] = -1e10
            bias[i, nucleotide_map[nucleotide]] = 0

    return bias


def get_repo_imports():
    """Lazy load repo imports to minimize startup time."""
    import sys
    from pathlib import Path

    # Add repo to path
    repo_path = Path(
        os.environ.get("GRNADE_REPO_PATH", Path(__file__).parent.parent / "repo" / "geometric-rna-design")
    )
    if not repo_path.is_dir():
        raise ImportError(f"gRNAde repository not found: {repo_path}")
    sys.path.insert(0, str(repo_path))

    try:
        from src.data.featurizer import RNAGraphFeaturizer
        from src.models import gRNAde
        from src.evaluator import (
            openknot_score_ribonanzanet,
            self_consistency_score_ribonanzanet,
            self_consistency_score_ribonanzanet_sec_struct
        )
        from tools.ribonanzanet.network import RibonanzaNet
        from tools.ribonanzanet_sec_struct.network import RibonanzaNetSS

        return {
            "RNAGraphFeaturizer": RNAGraphFeaturizer,
            "gRNAde": gRNAde,
            "openknot_score_ribonanzanet": openknot_score_ribonanzanet,
            "self_consistency_score_ribonanzanet": self_consistency_score_ribonanzanet,
            "self_consistency_score_ribonanzanet_sec_struct": self_consistency_score_ribonanzanet_sec_struct,
            "RibonanzaNet": RibonanzaNet,
            "RibonanzaNetSS": RibonanzaNetSS
        }
    except ImportError as e:
        raise ImportError(f"Could not import gRNAde modules: {e}. "
                         f"Make sure repo is at: {repo_path}")


def _find_model_path(config: Dict[str, Any]) -> Path:
    mcp_root = Path(__file__).parent.parent
    configured = config.get("model_path") or config["model_checkpoint"]
    candidates = [Path(configured)]
    if not Path(configured).is_absolute():
        candidates += [
            mcp_root / "models" / configured,
            mcp_root / "checkpoints" / configured,
            mcp_root / "examples" / "data" / configured,
            Path(os.environ["GRNADE_MODELS_DIR"]) / configured
            if os.environ.get("GRNADE_MODELS_DIR") else None,
            Path(os.environ.get("GRNADE_REPO_PATH", mcp_root / "repo" / "geometric-rna-design"))
            / "checkpoints"
            / configured,
        ]
    for candidate in candidates:
        if candidate is not None and candidate.is_file():
            return candidate.resolve()
    raise FileNotFoundError(f"Model checkpoint not found. Tried: {[str(p) for p in candidates]}")


def load_model_checkpoint(config: Dict[str, Any]):
    """Load gRNAde model from checkpoint."""
    imports = get_repo_imports()
    model_path = _find_model_path(config)

    # Load model
    device = torch.device(config.get("device", "cpu"))
    model = imports["gRNAde"](
        node_in_dim=tuple(config["node_in_dim"]),
        node_h_dim=tuple(config["node_h_dim"]),
        edge_in_dim=tuple(config["edge_in_dim"]),
        edge_h_dim=tuple(config["edge_h_dim"]),
        num_layers=config["num_layers"],
        drop_rate=config["drop_rate"],
        out_dim=config["out_dim"],
    )
    state = torch.load(model_path, map_location="cpu")
    model.load_state_dict(state)
    model = model.to(device)
    model.eval()

    return model, imports


def build_featurizer(imports, config: Dict[str, Any]):
    return imports["RNAGraphFeaturizer"](
        split="test" if config["mode"] == "3d" else "test_2d",
        radius=config["radius"],
        top_k=config["top_k"],
        num_rbf=config["num_rbf"],
        num_posenc=config["num_posenc"],
        max_num_conformers=config["max_num_conformers"],
        noise_scale=config["noise_scale"],
        drop_prob_3d=config["drop_prob_3d"],
        # The upstream featurizer mixes CPU-created masks internally. Build on
        # CPU, then migrate the complete Data object to the model device.
        device="cpu",
    )


def prepare_structure_data(
    imports,
    featurizer,
    config: Dict[str, Any],
    pdb_file: Optional[Path],
):
    if config["mode"] == "3d":
        _, raw_data = featurizer.featurize_from_pdb_file(str(pdb_file))
        return raw_data
    native_seq = config.get("native_seq")
    if not native_seq:
        raise ValueError("native_seq is required for 2d mode")
    if len(native_seq) != len(config["secondary_structure"]):
        raise ValueError("native_seq length must match secondary_structure length")
    return {
        "sequence": native_seq,
        "coords_list": [torch.ones(len(native_seq), 3, 3) * FILL_VALUE],
        "sec_struct_list": [config["secondary_structure"]],
    }


def create_partial_bias(partial_seq: str, featurizer, device, out_dim: int):
    if not partial_seq:
        return None
    allowed = set(featurizer.letter_to_num) | {"_"}
    if any(residue not in allowed for residue in partial_seq):
        raise ValueError("partial_seq contains invalid characters")
    tokens = [
        featurizer.letter_to_num[residue]
        if residue in featurizer.letter_to_num and residue != "_"
        else len(featurizer.letter_to_num) - 1
        for residue in partial_seq
    ]
    bias = F.one_hot(
        torch.as_tensor(tokens, device=device, dtype=torch.long),
        num_classes=out_dim + 1,
    ).float()[:, :-1] * 100.0
    return bias


def sample_sequences(model, featurizer, raw_data, config: Dict[str, Any], partial_seq=None):
    """Sample RNA sequences using the model."""
    device = torch.device(config.get("device", "cpu"))
    data = _to_device(featurizer(raw_data), device)
    bias = create_partial_bias(partial_seq, featurizer, device, model.out_dim)
    sequences = []
    perplexities = []
    temperatures = []
    remaining = config["n_pass"]
    while remaining > 0:
        temperature = np.random.uniform(
            config["temperature_min"],
            config["temperature_max"]
        )
        batch_size = min(config["n_samples"], remaining)
        kwargs = {"return_logits": True}
        if bias is not None:
            kwargs["logit_bias"] = bias
        samples, logits = model.sample(data, batch_size, temperature, **kwargs)
        n_nodes = logits.shape[1]
        perplexity = torch.exp(
            F.cross_entropy(
                logits.view(batch_size * n_nodes, model.out_dim),
                samples.view(batch_size * n_nodes).long(),
                reduction="none",
            ).view(batch_size, n_nodes).mean(dim=1)
        ).cpu().numpy()
        for sample, value in zip(samples.cpu().numpy(), perplexity):
            sequences.append("".join(NUM_TO_LETTER[int(num)] for num in sample))
            perplexities.append(float(value))
            temperatures.append(float(temperature))
        remaining -= batch_size
    return sequences, perplexities, temperatures


def _to_device(data, device):
    """Move every tensor attribute on a PyG Data object to the model device."""
    data = data.to(device)
    for key, value in list(data.items()):
        if isinstance(value, torch.Tensor):
            data[key] = value.to(device)
    return data


# ==============================================================================
# Core Function (main logic extracted from use case)
# ==============================================================================
def run_rna_inverse_design(
    pdb_file: Optional[Union[str, Path]] = None,
    secondary_structure: Optional[str] = None,
    native_seq: Optional[str] = None,
    partial_seq: Optional[str] = None,
    mode: str = "2d",
    output_dir: Optional[Union[str, Path]] = None,
    config: Optional[Dict[str, Any]] = None,
    **kwargs
) -> Dict[str, Any]:
    """
    Generate RNA sequences using gRNAde inverse design.

    Args:
        pdb_file: Path to PDB file (required for 3d mode)
        secondary_structure: Secondary structure in dot-bracket notation (required for 2d mode)
        partial_seq: Partial sequence constraints (optional)
        mode: Design mode - "2d" or "3d"
        output_dir: Directory to save results (optional)
        config: Configuration dict (uses DEFAULT_CONFIG if not provided)
        **kwargs: Override specific config parameters

    Returns:
        Dict containing:
            - sequences: List of generated sequences
            - perplexities: List of perplexity scores
            - config_used: Configuration used for generation
            - output_file: Path to output file (if saved)
            - metadata: Execution metadata

    Example:
        >>> result = run_rna_inverse_design(
        ...     secondary_structure="((((....))))",
        ...     mode="2d",
        ...     output_dir="results"
        ... )
        >>> print(f"Generated {len(result['sequences'])} sequences")
    """
    # Setup configuration
    config = {**DEFAULT_CONFIG, **(config or {}), **kwargs}
    config["mode"] = mode
    config["secondary_structure"] = secondary_structure
    config["native_seq"] = native_seq or config.get("native_seq")

    # Set seed for reproducibility
    set_seed(config["seed"])

    # Validate inputs
    if mode == "3d" and pdb_file is None:
        raise ValueError("PDB file required for 3d mode")
    if mode == "2d" and secondary_structure is None:
        raise ValueError("Secondary structure required for 2d mode")
    if mode == "2d" and not config["native_seq"]:
        raise ValueError("native_seq is required for 2d mode")
    if secondary_structure is not None:
        valid, message = _validate_structure(secondary_structure)
        if not valid:
            raise ValueError(message)
    expected_length = len(secondary_structure) if secondary_structure else None
    if partial_seq and expected_length and len(partial_seq) != expected_length:
        raise ValueError("partial_seq length must match secondary_structure length")
    if config["n_pass"] < 1 or config["total_samples"] < 1:
        raise ValueError("n_pass and total_samples must be positive")

    # Load model and imports
    model, imports = load_model_checkpoint(config)
    featurizer = build_featurizer(imports, config)

    # Prepare structure data
    pdb_path = Path(pdb_file).resolve() if pdb_file else None
    if pdb_path is not None and not pdb_path.is_file():
        raise FileNotFoundError(f"PDB file not found: {pdb_path}")
    raw_data = prepare_structure_data(imports, featurizer, config, pdb_path)

    try:
        # Generate sequences
        sequences, perplexities, temperatures = sample_sequences(
            model, featurizer, raw_data, config, partial_seq=partial_seq
        )
        if not sequences:
            raise RuntimeError("Model returned no sequences")
        if any(len(sequence) != len(sequences[0]) for sequence in sequences):
            raise RuntimeError("Generated sequences have inconsistent lengths")
        if any(set(sequence) - set("ACGU") for sequence in sequences):
            raise RuntimeError("Generated sequences contain invalid nucleotides")
        if partial_seq:
            for sequence in sequences:
                for expected, actual in zip(partial_seq, sequence):
                    if expected != "_" and expected != actual:
                        raise RuntimeError("Generated sequence violates partial_seq constraint")

        # Prepare results
        results_df = pd.DataFrame({
            "sequence": sequences,
            "perplexity": perplexities,
            "temperature": temperatures,
            "seed": [config["seed"]] * len(sequences),
            "mode": [mode] * len(sequences),
            "length": [len(seq) for seq in sequences]
        })

        # Save output if requested
        output_path = None
        if output_dir:
            output_dir = Path(output_dir)
            output_dir.mkdir(parents=True, exist_ok=True)

            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            output_filename = f"rna_designs_{mode}_{timestamp}.csv"
            output_path = output_dir / output_filename

            results_df.to_csv(output_path, index=False)

        return {
            "success": True,
            "sequences": sequences,
            "perplexities": perplexities,
            "results_df": results_df,
            "config_used": config,
            "output_file": str(output_path) if output_path else None,
            "metadata": {
                "mode": mode,
                "num_sequences": len(sequences),
                "pdb_file": str(pdb_path) if pdb_path else None,
                "native_seq": config["native_seq"] if mode == "2d" else None,
                "model_path": str(_find_model_path(config)),
                "secondary_structure": secondary_structure,
                "timestamp": datetime.now().isoformat()
            }
        }

    except Exception as e:
        # Return error information for debugging
        return {
            "success": False,
            "error": str(e),
            "error_type": type(e).__name__,
            "config_used": config,
            "metadata": {
                "mode": mode,
                "timestamp": datetime.now().isoformat()
            }
        }


def _validate_structure(structure: str) -> tuple[bool, str]:
    from rna_structure_analysis import validate_dotbracket

    return validate_dotbracket(structure)


# ==============================================================================
# CLI Interface
# ==============================================================================
def main():
    parser = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument('--pdb', help='PDB file path (required for 3d mode)')
    parser.add_argument('--secondary_structure', help='Secondary structure in dot-bracket notation (required for 2d mode)')
    parser.add_argument('--native_seq', help='Native/reference sequence (required for 2d mode)')
    parser.add_argument('--partial_seq', help='Partial sequence constraints')
    parser.add_argument('--mode', choices=['2d', '3d'], default='2d', help='Design mode')
    parser.add_argument('--output_dir', help='Output directory')
    parser.add_argument('--model_path', help='Model checkpoint path')
    parser.add_argument('--config', help='Config file (JSON)')

    # Model parameters
    parser.add_argument('--total_samples', type=int, help='Total number of sequences to generate')
    parser.add_argument('--n_pass', type=int, help='Number of passes')
    parser.add_argument('--n_samples', type=int, help='Number of samples per batch')
    parser.add_argument('--temperature_min', type=float, help='Minimum temperature')
    parser.add_argument('--temperature_max', type=float, help='Maximum temperature')
    parser.add_argument('--seed', type=int, help='Random seed')

    args = parser.parse_args()

    # Load config if provided
    config = None
    if args.config:
        with open(args.config) as f:
            config = json.load(f)

    # Prepare arguments
    kwargs = {}
    for arg in ['total_samples', 'n_pass', 'n_samples', 'temperature_min', 'temperature_max', 'seed', 'model_path']:
        value = getattr(args, arg)
        if value is not None:
            kwargs[arg] = value

    # Run design
    result = run_rna_inverse_design(
        pdb_file=args.pdb,
        secondary_structure=args.secondary_structure,
        native_seq=args.native_seq,
        partial_seq=args.partial_seq,
        mode=args.mode,
        output_dir=args.output_dir,
        config=config,
        **kwargs
    )

    if result.get('success', True):
        print(f"✅ Success: Generated {len(result.get('sequences', []))} sequences")
        if result.get('output_file'):
            print(f"📁 Output saved to: {result['output_file']}")
    else:
        print(f"❌ Error: {result.get('error', 'Unknown error')}")
        return 1

    return 0


if __name__ == '__main__':
    exit(main())
