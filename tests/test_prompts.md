# Step 7: Integration Test Prompts for geometric-rna-design MCP Server

## Test Information
- **Server Name**: geometric-rna-design
- **Server Type**: FastMCP (Python)
- **Total Tools**: 12
- **Test Environment**: Claude Code CLI

---

## 1. Tool Discovery Tests

### Prompt 1.1: List All Available Tools
```
What MCP tools are available from geometric-rna-design? Give me a brief description of each tool and what it does.
```

**Expected Response**: Should list all 12 tools with descriptions
- Job management tools: get_job_status, get_job_result, get_job_log, cancel_job, list_jobs
- Sync analysis tools: analyze_rna_structure, evaluate_rna_sequences
- Submit (async) tools: submit_rna_inverse_design, submit_batch_rna_pipeline, submit_batch_rna_evaluation
- Utility tools: validate_rna_inputs, get_example_data

### Prompt 1.2: Tool Parameter Details
```
Explain how to use the analyze_rna_structure tool from geometric-rna-design. What parameters does it need and what does it return?
```

**Expected Response**: Should explain the optional `secondary_structure`, `sequence`,
`pdb_file`, `predict_structure`, `output_file`, and `verbose` parameters, and that
`predict_structure=True` returns only a clearly labeled heuristic preview.

---

## 2. Sync Tool Tests (Fast Operations < 1 minute)

### Prompt 2.1: Basic Structure Analysis
```
Use the geometric-rna-design analyze_rna_structure tool with
pdb_file="examples/data/structures/8t2p_A.pdb"
```

**Expected Behavior**:
- Tool executes within 30-60 seconds
- Parses the PDB and returns `partial` until a secondary structure is supplied
- No errors or timeouts

### Prompt 2.2: RNA Sequence Evaluation
```
Use the geometric-rna-design evaluate_rna_sequences tool with:
- sequences: ["GGGAAACCC", "AUCGAUCG"]
- target_structure: "(((...)))"
```

**Expected Behavior**:
- Returns JSON-safe per-sequence rows
- In basic mode, unavailable model metrics are `null`, not zero
- Completes quickly

### Prompt 2.3: Input Validation
```
Use the geometric-rna-design validate_rna_inputs tool to check if these inputs are valid:
- sequence: "GGGAAACCC"
- secondary_structure: "(((...)))"
- pdb_file: "examples/data/structures/8t2p_A.pdb"
```

**Expected Behavior**:
- Validates file formats and contents
- Returns validation status and any issues

### Prompt 2.4: Get Example Data
```
Use the geometric-rna-design get_example_data tool to show built-in example sequences,
structures, and example commands for testing.
```

**Expected Behavior**:
- Returns built-in example sequences, dot-bracket structures, and example commands
- Does not claim to enumerate repository file paths

### Prompt 2.5: Error Handling Test
```
Try to use the geometric-rna-design analyze_rna_structure tool with
pdb_file="/fake/path/nonexistent.pdb"
```

**Expected Behavior**:
- Returns clear error message about file not found
- Does not crash or hang
- Provides helpful guidance

---

## 3. Submit API Tests (Long-Running Tasks)

### Prompt 3.1: Submit RNA Inverse Design
```
Use the geometric-rna-design submit_rna_inverse_design tool to start an inverse design job with:
- secondary_structure: "(((...)))"
- native_seq: "AAAACCCUU"
- mode: "2d"
- n_designs: 1
- output_dir: "/data1024/macromnex/tmp/grnade_mcp/inverse_design"
```

**Expected Response Format**:
```json
{
  "status": "submitted",
  "job_id": "inv_design_abc12345",
  "message": "Job submitted successfully. Use get_job_status('inv_design_abc12345') to check progress."
}
```

### Prompt 3.2: Check Job Status
```
Use the geometric-rna-design get_job_status tool to check the status of job "inv_design_abc12345"
```

**Expected Response Format**:
```json
{
  "job_id": "inv_design_abc12345",
  "status": "running|completed|failed",
  "submitted_at": "2024-01-01T12:00:00",
  "started_at": "2024-01-01T12:00:01",
  "progress": "Processing target structure..."
}
```

### Prompt 3.3: Get Job Results (when completed)
```
Use the geometric-rna-design get_job_result tool to get the results for job "inv_design_abc12345"
```

**Expected Response**: Should return designed sequences, metrics, and output file paths

### Prompt 3.4: View Job Logs
```
Use the geometric-rna-design get_job_log tool to show me the last 20 lines of logs for job "inv_design_abc12345"
```

**Expected Response**: Should show recent log entries with timestamps and progress messages

### Prompt 3.5: List All Jobs
```
Use the geometric-rna-design list_jobs tool to show all submitted jobs with status "completed"
```

**Expected Response**: Should list all jobs with their IDs, status, and timestamps

### Prompt 3.6: Submit Batch Pipeline
```
Use the geometric-rna-design submit_batch_rna_pipeline tool with:
- targets_file: "examples/data/sequences/sample_targets.csv"
- max_workers: 1
- output_dir: "/data1024/macromnex/tmp/grnade_mcp/batch_pipeline"
```

**Expected Response**: Should submit batch job and return job_id

### Prompt 3.7: Submit Batch Evaluation
```
Use the geometric-rna-design submit_batch_rna_evaluation tool with:
- sequences_list: [["GGGAAACCC", "AUCGAUCG"]]
- target_structures: ["(((...)))"]
- use_basic_stats: true
- output_dir: "/data1024/macromnex/tmp/grnade_mcp/batch_evaluation"
```

**Expected Response**: Should submit evaluation job and return job_id

### Prompt 3.8: Cancel Job (if needed)
```
If any job is running too long, use the geometric-rna-design cancel_job tool to cancel job "long_running_job_id"
```

**Expected Response**: Should confirm job cancellation

---

## 4. Error Handling and Edge Cases

### Prompt 4.1: Invalid Parameters
```
Try using the geometric-rna-design analyze_rna_structure tool with
secondary_structure="((..))]" and a mismatched sequence length
```

**Expected Behavior**: Clear error messages about invalid inputs

### Prompt 4.2: Missing Files
```
Try submitting a job with the geometric-rna-design submit_rna_inverse_design tool using
mode="3d" and pdb_file="/fake/structure.pdb"
```

**Expected Behavior**: Should return error before starting job

### Prompt 4.3: Job Not Found
```
Try to get status for a non-existent job using geometric-rna-design get_job_status with job_id="fake_job_123"
```

**Expected Behavior**: Should return error that job doesn't exist

### Prompt 4.4: Malformed Input Files
```
Create a malformed PDB file and try to analyze it with geometric-rna-design analyze_rna_structure
```

**Expected Behavior**: Should detect and report file format issues

---

## 5. Real-World End-to-End Scenarios

### Scenario 5.1: Complete RNA Design Workflow
```
I want to design RNA sequences for the target structure in "examples/data/structures/8t2p_A.pdb". Please:

1. First, analyze the PDB with analyze_rna_structure and confirm the `partial` status
2. Then, submit a 3D inverse design job with pdb_file and mode="3d"
3. While that's running, show me the job status every minute
4. Once complete, get the results and evaluate the designed sequences
5. Finally, summarize the key findings

Walk me through this entire process step by step.
```

### Scenario 5.2: Batch Processing Workflow
```
I have multiple targets in "examples/data/sequences/sample_targets.csv" that I want to process through the full pipeline. Please:

1. First, inspect the `sample_targets.csv` header and validate a representative sequence
2. Submit a batch pipeline job with targets_file and max_workers=1
3. Monitor the job progress
4. When complete, submit a batch evaluation job
5. Show me the final evaluation results

Guide me through this workflow.
```

### Scenario 5.3: Comparative Analysis
```
I want to compare different RNA design approaches. Please:

1. Submit inverse design jobs for two different target structures:
   - "examples/data/structures/8t2p_A.pdb"
   - "examples/data/structures/RFdiff_0.pdb"
2. Monitor both jobs until completion
3. Compare the design results between the two approaches
4. Evaluate which target structure produces better designs

Show me how to set this up and analyze the results.
```

### Scenario 5.4: Troubleshooting and Recovery
```
If I submit a design job and it fails, please:

1. Show me the error logs to diagnose the issue
2. Suggest what might be wrong and how to fix it
3. Demonstrate the corrected approach
4. Verify the fix works by resubmitting successfully

Walk me through this troubleshooting process.
```

---

## 6. Performance and Scalability Tests

### Prompt 6.1: Concurrent Jobs
```
Submit 3 different jobs simultaneously:
1. 3D RNA inverse design with pdb_file="examples/data/structures/8t2p_A.pdb"
2. Batch pipeline with targets_file="examples/data/sequences/sample_targets.csv"
3. Batch evaluation for existing results

Show me how to monitor all jobs and manage the queue.
```

### Prompt 6.2: Large File Handling
```
Test the system with the largest available example files. What's the maximum size structure or sequence set that can be processed efficiently?
```

### Prompt 6.3: Long-Running Job Management
```
Submit a job that will take more than 5 minutes. Show me:
1. How to monitor progress over time
2. How to pause/resume if possible
3. How to cancel if needed
4. How to recover if the job fails partway through
```

---

## 7. Integration Consistency Tests

### Prompt 7.1: Tool Availability Verification
```
Verify that all 12 expected tools are available and responding:
- get_job_status, get_job_result, get_job_log, cancel_job, list_jobs
- analyze_rna_structure, evaluate_rna_sequences
- submit_rna_inverse_design, submit_batch_rna_pipeline, submit_batch_rna_evaluation
- validate_rna_inputs, get_example_data

Test each tool with minimal valid inputs.
```

### Prompt 7.2: Parameter Validation Consistency
```
Test that all tools properly validate their input parameters and return consistent error messages for invalid inputs.
```

### Prompt 7.3: Output Format Consistency
```
Verify that all tools return results in consistent JSON format with proper error handling and status codes.
```

---

## Success Criteria Checklist

### Tool Discovery
- [ ] All 12 tools are discoverable
- [ ] Tool descriptions are helpful and accurate
- [ ] Parameter documentation is complete

### Sync Tools (< 1 minute execution)
- [ ] analyze_rna_structure parses example PDB files and reports `partial`
- [ ] evaluate_rna_sequences returns JSON-safe rows with unavailable metrics as `null`
- [ ] validate_rna_inputs properly validates file formats
- [ ] get_example_data returns available examples
- [ ] Error handling is clear and helpful

### Submit API Workflow
- [ ] submit_* tools return valid job_id
- [ ] get_job_status shows current progress
- [ ] get_job_result returns completed results
- [ ] get_job_log shows execution details
- [ ] list_jobs shows all submitted jobs
- [ ] cancel_job can terminate running jobs

### Error Handling
- [ ] Invalid file paths return clear errors
- [ ] Malformed parameters are rejected with helpful messages
- [ ] Non-existent job IDs are handled gracefully
- [ ] System errors are logged and reported appropriately

### End-to-End Workflows
- [ ] Complete design workflow succeeds
- [ ] Batch processing handles multiple inputs
- [ ] Comparative analysis works across different targets
- [ ] Troubleshooting workflow helps identify and fix issues

### Performance
- [ ] Sync tools complete within expected time limits
- [ ] Submit tools don't block the interface
- [ ] Multiple concurrent jobs can be managed
- [ ] Large files are handled appropriately

---

## Notes for Testers

1. **File Paths**: All example file paths are relative to the MCP server root directory
2. **Timeouts**: Sync tools should complete within 60 seconds; submit tools should return job_id immediately
3. **Error Messages**: Should be user-friendly and actionable
4. **Job Management**: Jobs should persist across server restarts
5. **Cleanup**: Test jobs can be cancelled/cleaned up after testing

`python tests/run_integration_tests.py` enumerates the FastMCP registry and invokes
all 12 tools through the tool-manager contract, including one applicable error
boundary per input-bearing tool. It intentionally does not claim model/L3
coverage; run the real model paths separately.
