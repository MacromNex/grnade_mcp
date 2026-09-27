# gRNAde Example Data

This directory contains demo data for testing the gRNAde MCP tools.

## Directory Structure

```
examples/data/
├── configs/                    # Configuration files
│   ├── default.yaml           # Default model parameters
│   ├── design.yaml            # Main design pipeline config
│   ├── ribonanzanet_config.yaml    # SHAPE reactivity model config
│   └── ribonanzanet_ss_config.yaml # Secondary structure model config
├── sequences/                  # RNA sequences and targets
│   ├── evaluation_test_sequences.csv  # Test sequences for evaluation
│   ├── sample_designs.csv     # Design results with scores
│   ├── sample_designs.fasta   # Sample RNA sequences
│   └── sample_targets.csv     # Batch design targets
├── structures/                 # 3D RNA structures (PDB format)
│   ├── RNASolo.pdb            # ZMP riboswitch (default test structure)
│   ├── 8t2p_A.pdb             # RNA polymerase ribozyme
│   ├── RFdiff_0.pdb           # Additional benchmark structure
│   └── trRosetta.pdb          # Additional benchmark structure
└── reference/                  # Reference metadata
    └── openknot_metadata.csv  # Secondary structures for benchmark

```

## File Descriptions

### 3D Structures (structures/)

- **RNASolo.pdb**: ZMP riboswitch structure (73 nucleotides)
  - Contains pseudoknots
  - Used as default in most examples
  - Secondary structure: `.((((((((..(.[[[[[....((((....))))..)..))))))))........(((..]]]]]..)))...`

- **8t2p_A.pdb**: RNA polymerase ribozyme chain A (larger structure)
  - Complex ribozyme structure
  - Used for advanced design examples

- **RFdiff_0.pdb, trRosetta.pdb**: Additional benchmark structures
  - From OpenKnot benchmark dataset
  - Various prediction methods and RNA types

### Sequences (sequences/)

- **evaluation_test_sequences.csv**: 10 test sequences for evaluation
  - Format: single 'sequence' column
  - Based on ZMP riboswitch variants
  - Use with use_case_2_rna_evaluation.py

- **sample_designs.csv**: Precomputed design results with scores
  - Contains: sequence, perplexity, temperature, scores
  - Example output from gRNAde design pipeline
  - Use for testing evaluation pipelines

- **sample_designs.fasta**: Sample RNA sequences in FASTA format
  - Subset of experimental designs
  - Use for basic sequence analysis

- **sample_targets.csv**: Batch design targets configuration
  - Format: target_name, pdb_file, secondary_structure, mode, description
  - Mix of 3D (PDB-based) and 2D (structure-only) targets
  - Use with use_case_4_batch_design_pipeline.py

### Configurations (configs/)

- **design.yaml**: Main design pipeline configuration
  - References RNASolo.pdb and target secondary structure
  - Sampling parameters, filtering thresholds
  - Use with use_case_1_rna_inverse_design.py

- **default.yaml**: Default model parameters
  - Architecture settings, featurizer parameters
  - Training configuration

- **ribonanzanet_config.yaml**: SHAPE reactivity prediction model
  - Used for chemical reactivity self-consistency scoring
  - Part of evaluation pipeline

- **ribonanzanet_ss_config.yaml**: Secondary structure prediction model
  - Used for structure prediction self-consistency
  - Supports pseudoknot prediction

### Reference (reference/)

- **openknot_metadata.csv**: Secondary structure metadata
  - Contains dot-bracket notation for benchmark structures
  - Maps structure names to secondary structures
  - Includes pseudoknot information

## Usage Examples

### Use Case 1: RNA Inverse Design
```bash
# Design sequences for RNASolo structure
python examples/use_case_1_rna_inverse_design.py \
    --pdb examples/data/structures/RNASolo.pdb \
    --secondary_structure ".((((((((..(.[[[[[....((((....))))..)..))))))))........(((..]]]]]..)))..." \
    --mode 3d
```

### Use Case 2: RNA Evaluation
```bash
# Evaluate test sequences
python examples/use_case_2_rna_evaluation.py \
    --sequences_file examples/data/sequences/evaluation_test_sequences.csv \
    --target_structure ".((((((((..(.[[[[[....((((....))))..)..))))))))........(((..]]]]]..)))..." \
    --output evaluation_results.csv
```

### Use Case 3: Structure Analysis
```bash
# Analyze RNA structure
python examples/use_case_3_structure_analysis.py \
    --pdb examples/data/structures/RNASolo.pdb \
    --visualize \
    --output analysis_results.json
```

### Use Case 4: Batch Design Pipeline
```bash
# Run batch design pipeline
python examples/use_case_4_batch_design_pipeline.py \
    --targets_file examples/data/sequences/sample_targets.csv \
    --n_designs_per_target 100 \
    --output_dir batch_results/
```

## Model Downloads Required

The use case scripts require pre-trained models that must be downloaded separately:

```bash
# Download gRNAde models (requires HuggingFace CLI)
pip install huggingface_hub
hf download chaitjo/gRNAde --local-dir examples/data/

# Expected files:
# - gRNAde_drop3d@0.75_maxlen@500.h5  (main design model)
# - ribonanzanet.pt                   (SHAPE reactivity prediction)
# - ribonanzanet_ss.pt               (secondary structure prediction)
```

## Data Sources

All data files are derived from the gRNAde repository:
- **Structures**: From OpenKnot benchmark and RNA polymerase ribozyme projects
- **Sequences**: From experimental design campaigns and evaluations
- **Configurations**: From original gRNAde pipeline configurations
- **Reference**: From published benchmark datasets

## File Formats

- **PDB**: Standard Protein Data Bank format for 3D structures
- **CSV**: Comma-separated values with headers
- **FASTA**: Standard sequence format with headers
- **YAML**: Configuration files in YAML format
- **JSON**: Results output in JSON format

## Notes

- All RNA sequences use U (not T) for uracil
- Secondary structures use dot-bracket notation with extended symbols for pseudoknots
- PDB files contain only RNA chains (protein removed)
- Configurations reference relative paths from examples/ directory