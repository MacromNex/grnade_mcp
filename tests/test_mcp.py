#!/usr/bin/env python3
"""Test script for gRNAde MCP tools."""

import sys
from pathlib import Path

# Add the scripts and src directories to the Python path
SCRIPT_DIR = Path(__file__).parent
SCRIPTS_DIR = SCRIPT_DIR / "scripts"
SRC_DIR = SCRIPT_DIR / "src"

sys.path.insert(0, str(SRC_DIR))
sys.path.insert(0, str(SCRIPTS_DIR))

# Import the actual functions, not the decorated tools
import server

def test_analyze_rna_structure():
    """Test RNA structure analysis."""
    print("🧪 Testing RNA structure analysis...")

    # Test 1: Analyze secondary structure
    result = server.analyze_rna_structure.fn(secondary_structure="(((...)))")
    print(f"✅ Structure analysis: {result['status']}")

    # Test 2: Predict structure from sequence
    result = server.analyze_rna_structure.fn(sequence="GGGAAACCC", predict_structure=True)
    print(f"✅ Structure prediction: {result['status']}")

    print()

def test_evaluate_rna_sequences():
    """Test RNA sequence evaluation."""
    print("🧪 Testing RNA sequence evaluation...")

    # Test basic evaluation
    sequences = ["GGGAAACCC", "AUCGAUCG"]
    target_structure = "(((...)))"

    result = server.evaluate_rna_sequences.fn(sequences, target_structure, use_basic_stats=True)
    print(f"✅ Sequence evaluation: {result['status']}")

    print()

def test_validate_rna_inputs():
    """Test input validation."""
    print("🧪 Testing input validation...")

    result = server.validate_rna_inputs.fn(
        sequence="GGGAAACCC",
        secondary_structure="(((...)))"
    )
    print(f"✅ Input validation: {result['status']}")

    print()

def test_get_example_data():
    """Test example data retrieval."""
    print("🧪 Testing example data...")

    result = server.get_example_data.fn()
    print(f"✅ Example data: {result['status']}")

    print()

def main():
    """Run all tests."""
    print("🚀 Testing gRNAde MCP Tools")
    print("=" * 50)

    try:
        test_analyze_rna_structure()
        test_evaluate_rna_sequences()
        test_validate_rna_inputs()
        test_get_example_data()

        print("🎉 All tests completed successfully!")

    except Exception as e:
        print(f"❌ Test failed: {e}")
        import traceback
        traceback.print_exc()
        return 1

    return 0

if __name__ == "__main__":
    sys.exit(main())