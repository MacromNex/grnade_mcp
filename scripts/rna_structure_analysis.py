#!/usr/bin/env python3
"""
Script: rna_structure_analysis.py
Description: Analyze RNA secondary structures - validation, statistics, and property calculation

Original Use Case: examples/use_case_3_structure_analysis_minimal.py
Dependencies Removed: Fully self-contained, no repo dependencies

Usage:
    python scripts/rna_structure_analysis.py --secondary_structure "((((....))))" --output analysis_results.json

Example:
    python scripts/rna_structure_analysis.py --secondary_structure "((((....))))" --output results/analysis.json
    python scripts/rna_structure_analysis.py --sequence "GGGAAACCC" --predict --output results/predicted.json
"""

# ==============================================================================
# Minimal Imports (only essential packages)
# ==============================================================================
import argparse
import json
from pathlib import Path
from typing import Union, Optional, Dict, Any, List, Tuple
from datetime import datetime

# Essential scientific packages
import numpy as np

# ==============================================================================
# Configuration (extracted from use case)
# ==============================================================================
DEFAULT_CONFIG = {
    "include_pseudoknots": True,
    "validate_structure": True,
    "include_statistics": True,
    "verbose": True
}

# ==============================================================================
# Inlined Structure Analysis Functions (fully self-contained)
# ==============================================================================
def validate_dotbracket(structure: str) -> Tuple[bool, str]:
    """
    Validate dot-bracket notation structure.

    Returns:
        Tuple of (is_valid, message)
    """
    try:
        bracket_pairs = {'(': ')', '[': ']', '{': '}', '<': '>'}
        opening = set(bracket_pairs.keys())
        closing = set(bracket_pairs.values())
        stacks = {char: [] for char in opening}
        closing_to_opening = {close: open_ for open_, close in bracket_pairs.items()}

        for i, char in enumerate(structure):
            if char in opening:
                stacks[char].append(i)
            elif char in closing:
                opening_char = closing_to_opening[char]
                if not stacks[opening_char]:
                    return False, f"Unmatched closing bracket '{char}' at position {i}"
                stacks[opening_char].pop()
            elif char not in '.':
                return False, f"Invalid character '{char}' at position {i}"

        for open_char, stack in stacks.items():
            if stack:
                return False, f"Unmatched opening bracket '{open_char}' at position {stack[0]}"

        return True, "Valid dot-bracket notation"

    except Exception as e:
        return False, f"Validation error: {e}"


def get_paired_positions(structure: str) -> List[Tuple[int, int]]:
    """
    Get all paired positions from dot-bracket notation.

    Returns:
        List of (i, j) tuples representing base pairs
    """
    paired_positions = []
    stacks = {'(': [], '[': [], '{': [], '<': []}
    bracket_pairs = {'(': ')', '[': ']', '{': '}', '<': '>'}
    closing_to_opening = {close: open_ for open_, close in bracket_pairs.items()}

    for i, char in enumerate(structure):
        if char in stacks:
            stacks[char].append(i)
        elif char in closing_to_opening:
            j = stacks[closing_to_opening[char]].pop()
            paired_positions.append((j, i))

    return paired_positions


def get_pseudoknot_order(structure: str) -> int:
    """
    Determine the pseudoknot order of a structure.

    Returns:
        Integer representing the highest order pseudoknot (0 = no pseudoknots)
    """
    # Simple pseudoknot detection
    bracket_types = ['()', '[]', '{}', '<>']

    # Check for nested brackets of different types
    found_brackets = []
    for bracket_type in bracket_types:
        if bracket_type[0] in structure and bracket_type[1] in structure:
            found_brackets.append(bracket_type)

    # If more than one bracket type, potential pseudoknot
    if len(found_brackets) > 1:
        return len(found_brackets) - 1

    return 0


def analyze_structure_properties(structure: str) -> Dict[str, Any]:
    """
    Analyze comprehensive properties of a secondary structure.

    Returns:
        Dictionary with structure statistics and properties
    """
    if not structure:
        return {}

    # Basic counts
    length = len(structure)
    unpaired_count = structure.count('.')

    # Get paired positions
    paired_positions = get_paired_positions(structure)
    num_base_pairs = len(paired_positions)

    # Calculate pairing statistics
    paired_count = length - unpaired_count
    pairing_percentage = paired_count / length if length > 0 else 0.0

    # Pseudoknot analysis
    has_pseudoknots = any(char in structure for char in '[]{}><')
    pseudoknot_order = get_pseudoknot_order(structure)

    # Stem analysis (consecutive base pairs)
    stems = analyze_stems(paired_positions)

    # Loop analysis
    loops = analyze_loops(structure, paired_positions)

    return {
        "length": length,
        "paired_positions": num_base_pairs,
        "unpaired_positions": unpaired_count,
        "pairing_percentage": pairing_percentage,
        "total_base_pairs": num_base_pairs,
        "has_pseudoknots": has_pseudoknots,
        "pseudoknot_order": pseudoknot_order,
        "num_stems": len(stems),
        "avg_stem_length": np.mean([stem['length'] for stem in stems]) if stems else 0,
        "num_loops": len(loops),
        "loop_types": {loop_type: count for loop_type, count in loops.items()},
        "base_pair_list": paired_positions,
        "stems": stems
    }


def analyze_stems(paired_positions: List[Tuple[int, int]]) -> List[Dict[str, Any]]:
    """
    Analyze stem structures from paired positions.

    Returns:
        List of stem dictionaries with start, end, and length
    """
    if not paired_positions:
        return []

    # Sort pairs by first position
    sorted_pairs = sorted(paired_positions)

    stems = []
    current_stem = []

    for i, (pos1, pos2) in enumerate(sorted_pairs):
        if i == 0:
            current_stem = [(pos1, pos2)]
        else:
            prev_pos1, prev_pos2 = sorted_pairs[i-1]

            # Check if this pair continues the current stem
            # (consecutive positions in both directions)
            if pos1 == prev_pos1 + 1 and pos2 == prev_pos2 - 1:
                current_stem.append((pos1, pos2))
            else:
                # End current stem, start new one
                if len(current_stem) >= 2:  # Minimum stem length
                    stems.append({
                        'start': current_stem[0],
                        'end': current_stem[-1],
                        'length': len(current_stem),
                        'pairs': current_stem
                    })
                current_stem = [(pos1, pos2)]

    # Add final stem
    if len(current_stem) >= 2:
        stems.append({
            'start': current_stem[0],
            'end': current_stem[-1],
            'length': len(current_stem),
            'pairs': current_stem
        })

    return stems


def analyze_loops(structure: str, paired_positions: List[Tuple[int, int]]) -> Dict[str, int]:
    """
    Analyze loop structures in the secondary structure.

    Returns:
        Dictionary with counts of different loop types
    """
    loops = {
        'hairpin': 0,
        'internal': 0,
        'bulge': 0,
        'multiloop': 0
    }

    # This is a simplified loop analysis
    # A full implementation would require more sophisticated parsing

    # Count apparent hairpin loops (simple heuristic)
    # Look for patterns like (((...)))
    for i in range(len(structure) - 6):  # Minimum hairpin size
        if structure[i:i+3] == '(((' and '))' in structure[i+3:i+10]:
            loops['hairpin'] += 1

    return loops


def predict_secondary_structure_simple(sequence: str) -> str:
    """
    Generate a simple stem-loop preview for a sequence.

    This is intentionally not a scientific secondary-structure predictor.
    The result must not be interpreted as a folding prediction.
    """
    length = len(sequence)

    if length < 6:
        return '.' * length

    # Simple heuristic: create a stem-loop structure
    # This is just for demonstration
    stem_length = min(4, length // 3)
    loop_length = max(3, length - 2 * stem_length)

    structure = '(' * stem_length + '.' * loop_length + ')' * stem_length

    # Pad or truncate to match sequence length
    if len(structure) < length:
        structure += '.' * (length - len(structure))
    elif len(structure) > length:
        structure = structure[:length]

    return structure


# ==============================================================================
# Core Function (main logic extracted from use case)
# ==============================================================================
def run_rna_structure_analysis(
    sequence: Optional[str] = None,
    secondary_structure: Optional[str] = None,
    pdb_file: Optional[Union[str, Path]] = None,
    predict_structure: bool = False,
    output_file: Optional[Union[str, Path]] = None,
    config: Optional[Dict[str, Any]] = None,
    **kwargs
) -> Dict[str, Any]:
    """
    Analyze RNA secondary structure properties and statistics.

    Args:
        sequence: RNA sequence (for prediction)
        secondary_structure: Secondary structure in dot-bracket notation
        predict_structure: Whether to predict structure from sequence
        output_file: Path to save results (optional)
        config: Configuration dict (uses DEFAULT_CONFIG if not provided)
        **kwargs: Override specific config parameters

    Returns:
        Dict containing:
            - structure_analysis: Analysis results
            - validation: Structure validation results
            - config_used: Configuration used
            - output_file: Path to output file (if saved)
            - metadata: Execution metadata

    Example:
        >>> result = run_rna_structure_analysis(
        ...     secondary_structure="((((....))))",
        ...     output_file="results/analysis.json"
        ... )
        >>> print(result['structure_analysis']['total_base_pairs'])
    """
    # Setup configuration
    config = {**DEFAULT_CONFIG, **(config or {}), **kwargs}

    # Validate inputs
    if not sequence and not secondary_structure and not pdb_file:
        raise ValueError("Must provide sequence, secondary_structure, or pdb_file")

    if predict_structure and not sequence and not secondary_structure and not pdb_file:
        raise ValueError("Cannot predict structure without sequence")

    # Initialize results
    results = {
        "timestamp": datetime.now().isoformat(),
        "input": {
            "sequence": sequence,
            "secondary_structure": secondary_structure,
            "predict_structure": predict_structure
        },
        "structure_analysis": {},
        "validation": {},
        "prediction": {},
        "summary": {}
    }

    try:
        pdb_sequence = None
        pdb_residue_count = None
        if pdb_file:
            from Bio.PDB import PDBParser

            pdb_path = Path(pdb_file)
            if not pdb_path.is_file():
                raise FileNotFoundError(f"PDB file not found: {pdb_path}")
            structure = PDBParser(QUIET=True).get_structure("input", str(pdb_path))
            residues = [
                residue
                for model in structure
                for chain in model
                for residue in chain
            ]
            atoms = [atom for residue in residues for atom in residue]
            if not atoms:
                raise ValueError("PDB contains no parseable atoms")
            three_to_one = {
                "A": "A", "G": "G", "C": "C", "U": "U",
                "ADE": "A", "GUA": "G", "CYT": "C", "URA": "U",
            }
            names = [residue.get_resname().strip().upper() for residue in residues]
            if not any(name in three_to_one for name in names):
                raise ValueError("PDB contains no RNA residues")
            pdb_sequence = "".join(
                three_to_one.get(name, "N") for name in names
            )
            pdb_residue_count = len(residues)
            sequence = sequence or pdb_sequence

        # Get or predict secondary structure
        used_heuristic_preview = False
        if secondary_structure:
            target_structure = secondary_structure
            if config["verbose"]:
                print(f"📝 Analyzing provided structure: {target_structure}")
        elif pdb_file and not predict_structure:
            if pdb_residue_count == 0 or not pdb_sequence:
                return {
                    "success": False,
                    "error": "PDB contains no RNA residues",
                    "error_type": "ValueError",
                    "validation": {"is_valid": False},
                    "config_used": config,
                    "metadata": {"timestamp": datetime.now().isoformat()},
                }
            results["metadata"] = {
                "structure": None,
                "analysis_complete": False,
                "pdb_file": str(pdb_file),
                "pdb_residue_count": pdb_residue_count,
                "pdb_sequence": pdb_sequence,
                "timestamp": datetime.now().isoformat(),
            }
            return {
                **results,
                "status": "partial",
                "message": "PDB parsed; provide secondary_structure for structural statistics",
                "config_used": config,
                "output_file": None,
            }
        elif predict_structure and sequence:
            target_structure = predict_secondary_structure_simple(sequence)
            used_heuristic_preview = True
            results["prediction"] = {
                "method": "heuristic_preview",
                "predicted_structure": target_structure,
                "is_scientific_prediction": False,
                "confidence": None,
                "note": (
                    "Heuristic preview only; this is not a scientific secondary-structure "
                    "prediction. Use ViennaRNA or EternaFold for folding prediction."
                ),
            }
            if config["verbose"]:
                print(f"⚠️  Heuristic structure preview (not predictive): {target_structure}")
        else:
            raise ValueError("No structure provided and prediction not requested")

        # Validate structure
        if config["validate_structure"]:
            is_valid, validation_message = validate_dotbracket(target_structure)
            results["validation"] = {
                "is_valid": is_valid,
                "message": validation_message
            }

            if not is_valid:
                return {
                    "success": False,
                    "error": f"Invalid structure: {validation_message}",
                    "error_type": "ValueError",
                    "validation": results["validation"],
                    "config_used": config,
                    "metadata": {"timestamp": datetime.now().isoformat()},
                }
            elif config["verbose"]:
                print("✅ Structure validation passed")
            if sequence and len(sequence) != len(target_structure):
                return {
                    "success": False,
                    "error": "Sequence and secondary structure lengths differ",
                    "error_type": "ValueError",
                    "validation": results["validation"],
                    "config_used": config,
                    "metadata": {"timestamp": datetime.now().isoformat()},
                }

        # Analyze structure properties
        if config["include_statistics"]:
            analysis = analyze_structure_properties(target_structure)
            results["structure_analysis"] = analysis

            # Add sequence-specific analysis if available
            if sequence:
                results["structure_analysis"]["sequence_length"] = len(sequence)
                results["structure_analysis"]["length_match"] = len(sequence) == len(target_structure)

                # Simple GC content calculation
                if sequence:
                    gc_content = (sequence.upper().count('G') + sequence.upper().count('C')) / len(sequence)
                    results["structure_analysis"]["gc_content"] = gc_content

        # Create summary
        if results["structure_analysis"]:
            analysis = results["structure_analysis"]
            results["summary"] = {
                "valid_dotbracket": results["validation"].get("is_valid", True),
                "length": analysis.get("length", 0),
                "paired_positions": analysis.get("paired_positions", 0),
                "unpaired_positions": analysis.get("unpaired_positions", 0),
                "pairing_percentage": analysis.get("pairing_percentage", 0),
                "total_base_pairs": analysis.get("total_base_pairs", 0),
                "has_pseudoknots": analysis.get("has_pseudoknots", False),
                "pseudoknot_order": analysis.get("pseudoknot_order", 0)
            }

        # Save output if requested
        output_path = None
        if output_file:
            output_path = Path(output_file)
            output_path.parent.mkdir(parents=True, exist_ok=True)

            # Save results as JSON
            with open(output_path, 'w') as f:
                json.dump(results, f, indent=2, default=str)

            if config["verbose"]:
                print(f"📁 Results saved to: {output_path}")

        # Add metadata
        results["metadata"] = {
            "structure": target_structure,
            "analysis_complete": True,
            "pdb_file": str(pdb_file) if pdb_file else None,
            "pdb_residue_count": pdb_residue_count,
            "timestamp": datetime.now().isoformat()
        }

        return {
            **results,
            "status": "partial" if used_heuristic_preview else "success",
            **(
                {
                    "message": (
                        "Heuristic preview only; structural statistics and "
                        "interactions are not scientific folding predictions"
                    )
                }
                if used_heuristic_preview
                else {}
            ),
            "config_used": config,
            "output_file": str(output_path) if output_path else None
        }

    except Exception as e:
        # Return error information for debugging
        return {
            "success": False,
            "error": str(e),
            "error_type": type(e).__name__,
            "config_used": config,
            "metadata": {
                "timestamp": datetime.now().isoformat()
            }
        }


# ==============================================================================
# CLI Interface
# ==============================================================================
def main():
    parser = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument('--sequence', help='RNA sequence')
    parser.add_argument('--secondary_structure', help='Secondary structure in dot-bracket notation')
    parser.add_argument('--pdb_file', help='PDB file to analyze')
    parser.add_argument('--predict', action='store_true', help='Predict structure from sequence')
    parser.add_argument('--output', help='Output JSON file path')
    parser.add_argument('--config', help='Config file (JSON)')
    parser.add_argument('--verbose', action='store_true', help='Verbose output')

    args = parser.parse_args()

    # Load config if provided
    config = None
    if args.config:
        with open(args.config) as f:
            config = json.load(f)

    # Add CLI options to config
    if config is None:
        config = {}
    if args.verbose:
        config['verbose'] = True

    # Run analysis
    try:
        result = run_rna_structure_analysis(
            sequence=args.sequence,
            secondary_structure=args.secondary_structure,
            pdb_file=args.pdb_file,
            predict_structure=args.predict,
            output_file=args.output,
            config=config
        )

        if result.get('status') == 'partial':
            print("⚠️  Partial: heuristic preview is not a scientific structure prediction")
            if result.get('output_file'):
                print(f"📁 Output saved to: {result['output_file']}")
            if result.get('summary'):
                print(
                    f"   Preview length: {result['summary'].get('length', 0)} nucleotides"
                )
        elif result.get('success', True):
            print(f"✅ Success: Structure analysis complete")
            if result.get('output_file'):
                print(f"📁 Output saved to: {result['output_file']}")

            # Print key results
            if 'summary' in result and result['summary']:
                summary = result['summary']
                print(f"\n📊 Analysis Summary:")
                print(f"   Length: {summary.get('length', 0)} nucleotides")
                print(f"   Base pairs: {summary.get('total_base_pairs', 0)}")
                print(f"   Pairing: {summary.get('pairing_percentage', 0):.1%}")
                print(f"   Pseudoknots: {'Yes' if summary.get('has_pseudoknots', False) else 'No'}")
        else:
            print(f"❌ Error: {result.get('error', 'Unknown error')}")
            return 1

    except Exception as e:
        print(f"❌ Error: {e}")
        return 1

    return 0


if __name__ == '__main__':
    exit(main())
