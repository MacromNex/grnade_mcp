#!/usr/bin/env python3
"""Test script for job management system."""

import sys
import time
from pathlib import Path

# Add the src directory to Python path
SCRIPT_DIR = Path(__file__).parent
PROJECT_ROOT = SCRIPT_DIR.parent
SRC_DIR = PROJECT_ROOT / "src"
sys.path.insert(0, str(SRC_DIR))

from jobs.manager import job_manager

def test_job_lifecycle():
    """Test complete job lifecycle."""
    print("🧪 Testing job lifecycle...")

    # Test 1: Submit a job
    script_path = str(PROJECT_ROOT / "scripts" / "rna_structure_analysis.py")
    args = {
        "secondary_structure": "(((...)))",
        "verbose": True
    }

    result = job_manager.submit_job(
        script_path=script_path,
        args=args,
        job_name="test_structure_analysis"
    )

    print(f"✅ Job submitted: {result['status']}")
    job_id = result["job_id"]
    print(f"📋 Job ID: {job_id}")

    # Test 2: Check job status
    status = job_manager.get_job_status(job_id)
    print(f"📊 Initial status: {status['status']}")

    # Test 3: Wait for job completion (with timeout)
    max_wait = 30  # 30 seconds timeout
    waited = 0
    while waited < max_wait:
        status = job_manager.get_job_status(job_id)
        print(f"📊 Status after {waited}s: {status['status']}")

        if status["status"] in ["completed", "failed", "cancelled"]:
            break

        time.sleep(1)
        waited += 1

    # Test 4: Get job result
    if status["status"] == "completed":
        result = job_manager.get_job_result(job_id)
        print(f"✅ Job result: {result['status']}")
    else:
        print(f"⚠️ Job did not complete in {max_wait}s: {status['status']}")

    # Test 5: Get job log
    log = job_manager.get_job_log(job_id, tail=10)
    print(f"📜 Log lines: {len(log.get('log_lines', []))}")

    print()

def test_job_listing():
    """Test job listing functionality."""
    print("🧪 Testing job listing...")

    # List all jobs
    jobs = job_manager.list_jobs()
    print(f"✅ Total jobs: {jobs.get('total', 0)}")

    # List only completed jobs
    completed = job_manager.list_jobs(status="completed")
    print(f"✅ Completed jobs: {completed.get('total', 0)}")

    print()

def main():
    """Run all tests."""
    print("🚀 Testing gRNAde Job Management")
    print("=" * 50)

    try:
        test_job_lifecycle()
        test_job_listing()

        print("🎉 All job tests completed!")

    except Exception as e:
        print(f"❌ Test failed: {e}")
        import traceback
        traceback.print_exc()
        return 1

    return 0

if __name__ == "__main__":
    sys.exit(main())
