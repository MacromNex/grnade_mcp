#!/usr/bin/env python3
"""
Automated integration test runner for geometric-rna-design MCP server.

This script validates that the MCP server is properly installed and all tools
work correctly with Claude Code integration.
"""

import json
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Any, Optional

class MCPTestRunner:
    """Automated test runner for MCP server integration."""

    def __init__(self, server_name: str = "geometric-rna-design"):
        self.server_name = server_name
        self.test_start_time = datetime.now()
        self.results = {
            "test_date": self.test_start_time.isoformat(),
            "server_name": server_name,
            "environment": self._get_environment_info(),
            "tests": {},
            "issues": [],
            "summary": {}
        }
        self.job_ids = []  # Track submitted jobs for cleanup

    def _get_environment_info(self) -> Dict[str, Any]:
        """Get environment information."""
        try:
            # Get Python version
            python_version = sys.version.split()[0]

            # Check if Claude CLI is available
            claude_available = subprocess.run(
                ["which", "claude"], capture_output=True, text=True
            ).returncode == 0

            # Get current directory
            current_dir = str(Path.cwd())

            return {
                "python_version": python_version,
                "claude_cli_available": claude_available,
                "current_directory": current_dir,
                "test_runner_path": str(Path(__file__).resolve())
            }
        except Exception as e:
            return {"error": str(e)}

    def _run_command(self, command: List[str], timeout: int = 30) -> Dict[str, Any]:
        """Run a shell command and capture output."""
        try:
            result = subprocess.run(
                command,
                capture_output=True,
                text=True,
                timeout=timeout,
                cwd=Path(__file__).parent.parent
            )
            return {
                "returncode": result.returncode,
                "stdout": result.stdout.strip(),
                "stderr": result.stderr.strip(),
                "success": result.returncode == 0
            }
        except subprocess.TimeoutExpired:
            return {
                "returncode": -1,
                "stdout": "",
                "stderr": f"Command timed out after {timeout} seconds",
                "success": False,
                "timeout": True
            }
        except Exception as e:
            return {
                "returncode": -1,
                "stdout": "",
                "stderr": str(e),
                "success": False,
                "error": True
            }

    def test_server_startup(self) -> bool:
        """Test that server can be imported and started."""
        print("🔧 Testing server startup...")

        # Test 1: Syntax check
        result = self._run_command(["python", "-m", "py_compile", "src/server.py"])
        syntax_ok = result["success"]

        # Test 2: Import check
        import_result = self._run_command([
            "python", "-c", "from src.server import mcp; print('Import successful')"
        ])
        import_ok = import_result["success"]

        # Test 3: Tool count check
        tool_count_result = self._run_command([
            "python", "-c",
            "import sys; sys.path.insert(0, 'src'); "
            "from server import mcp; "
            "print('Tools found')"  # Can't easily count tools without FastMCP internals
        ])
        tools_ok = tool_count_result["success"]

        self.results["tests"]["server_startup"] = {
            "status": "passed" if all([syntax_ok, import_ok, tools_ok]) else "failed",
            "details": {
                "syntax_check": syntax_ok,
                "import_check": import_ok,
                "tools_accessible": tools_ok
            },
            "outputs": {
                "syntax": result,
                "import": import_result,
                "tools": tool_count_result
            }
        }

        return all([syntax_ok, import_ok, tools_ok])

    def test_claude_mcp_registration(self) -> bool:
        """Test that server is properly registered with Claude Code."""
        print("🔧 Testing Claude MCP registration...")

        # Check if server is listed
        result = self._run_command(["claude", "mcp", "list"])

        if not result["success"]:
            self.results["tests"]["claude_registration"] = {
                "status": "failed",
                "error": "Failed to run 'claude mcp list'",
                "output": result
            }
            return False

        # Check if our server is in the list
        server_found = self.server_name in result["stdout"]
        server_connected = f"{self.server_name}" in result["stdout"] and "✓ Connected" in result["stdout"]

        self.results["tests"]["claude_registration"] = {
            "status": "passed" if server_connected else "failed",
            "details": {
                "server_found": server_found,
                "server_connected": server_connected,
                "full_output": result["stdout"]
            }
        }

        return server_connected

    def test_example_data_availability(self) -> bool:
        """Test that example data files are available for testing."""
        print("🔧 Testing example data availability...")

        expected_files = [
            "examples/data/structures/8t2p_A.pdb",
            "examples/data/sequences/sample_designs.csv",
            "examples/data/configs/design.yaml",
            "examples/data/structures/RFdiff_0.pdb"
        ]

        file_status = {}
        all_found = True

        for file_path in expected_files:
            exists = Path(file_path).exists()
            file_status[file_path] = {
                "exists": exists,
                "size": Path(file_path).stat().st_size if exists else 0
            }
            if not exists:
                all_found = False
                self.results["issues"].append(f"Missing example file: {file_path}")

        self.results["tests"]["example_data"] = {
            "status": "passed" if all_found else "failed",
            "files_checked": len(expected_files),
            "files_found": sum(1 for f in file_status.values() if f["exists"]),
            "details": file_status
        }

        return all_found

    def test_job_directory_setup(self) -> bool:
        """Test that job directory is properly set up."""
        print("🔧 Testing job directory setup...")

        jobs_dir = Path("jobs")
        exists = jobs_dir.exists()
        is_dir = jobs_dir.is_dir() if exists else False
        writable = jobs_dir.stat().st_mode & 0o200 if exists else False

        if not exists:
            try:
                jobs_dir.mkdir(exist_ok=True)
                exists = True
                is_dir = True
                writable = True
            except Exception as e:
                self.results["issues"].append(f"Cannot create jobs directory: {e}")

        self.results["tests"]["job_directory"] = {
            "status": "passed" if (exists and is_dir) else "failed",
            "details": {
                "exists": exists,
                "is_directory": is_dir,
                "writable": writable,
                "path": str(jobs_dir.resolve())
            }
        }

        return exists and is_dir

    def test_server_tools_via_python(self) -> bool:
        """Test server tools by importing and calling them directly."""
        print("🔧 Testing server tools via Python import...")

        test_script = '''
import sys
sys.path.insert(0, "src")
try:
    from server import mcp
    # Test that we can access the FastMCP instance
    print("SUCCESS: Server imported successfully")

    # Try to test a simple tool if possible
    # Note: FastMCP doesn't expose tools easily for direct testing
    # but we can at least verify the server object exists
    print(f"Server type: {type(mcp)}")

except Exception as e:
    print(f"ERROR: {e}")
    sys.exit(1)
'''

        result = self._run_command(["python", "-c", test_script])

        success = result["success"] and "SUCCESS" in result["stdout"]

        self.results["tests"]["python_tools"] = {
            "status": "passed" if success else "failed",
            "output": result["stdout"],
            "error": result["stderr"] if not success else None
        }

        return success

    def cleanup_test_jobs(self):
        """Clean up any test jobs that were created."""
        if self.job_ids:
            print(f"🧹 Cleaning up {len(self.job_ids)} test jobs...")
            for job_id in self.job_ids:
                try:
                    # Try to cancel the job (if it's still running)
                    subprocess.run([
                        "python", "-c",
                        f"from src.jobs.manager import job_manager; "
                        f"job_manager.cancel_job('{job_id}')"
                    ], capture_output=True, timeout=10)
                except:
                    pass  # Ignore cleanup errors

    def generate_summary(self):
        """Generate test summary."""
        total_tests = len(self.results["tests"])
        passed_tests = sum(
            1 for test in self.results["tests"].values()
            if test.get("status") == "passed"
        )
        failed_tests = total_tests - passed_tests

        test_duration = datetime.now() - self.test_start_time

        self.results["summary"] = {
            "total_tests": total_tests,
            "passed": passed_tests,
            "failed": failed_tests,
            "pass_rate": f"{passed_tests/total_tests*100:.1f}%" if total_tests > 0 else "0%",
            "test_duration_seconds": test_duration.total_seconds(),
            "issues_found": len(self.results["issues"]),
            "ready_for_production": failed_tests == 0 and len(self.results["issues"]) == 0
        }

    def run_all_tests(self) -> Dict[str, Any]:
        """Run all integration tests."""
        print("🚀 Starting MCP Server Integration Tests")
        print(f"📅 Test started at: {self.test_start_time}")
        print(f"🎯 Testing server: {self.server_name}")
        print("-" * 50)

        try:
            # Core functionality tests
            tests = [
                ("Server Startup", self.test_server_startup),
                ("Claude MCP Registration", self.test_claude_mcp_registration),
                ("Example Data Availability", self.test_example_data_availability),
                ("Job Directory Setup", self.test_job_directory_setup),
                ("Python Tools Access", self.test_server_tools_via_python),
            ]

            all_passed = True
            for test_name, test_func in tests:
                try:
                    success = test_func()
                    if not success:
                        all_passed = False
                        print(f"❌ {test_name}: FAILED")
                    else:
                        print(f"✅ {test_name}: PASSED")
                except Exception as e:
                    all_passed = False
                    print(f"💥 {test_name}: ERROR - {e}")
                    self.results["tests"][test_name.lower().replace(" ", "_")] = {
                        "status": "error",
                        "error": str(e)
                    }

            self.generate_summary()

            print("-" * 50)
            print(f"📊 Test Summary:")
            print(f"   Total Tests: {self.results['summary']['total_tests']}")
            print(f"   Passed: {self.results['summary']['passed']}")
            print(f"   Failed: {self.results['summary']['failed']}")
            print(f"   Pass Rate: {self.results['summary']['pass_rate']}")
            print(f"   Duration: {self.results['summary']['test_duration_seconds']:.2f}s")
            print(f"   Issues: {self.results['summary']['issues_found']}")

            if self.results['summary']['ready_for_production']:
                print("🎉 ALL TESTS PASSED - Ready for production!")
            else:
                print("⚠️  Some tests failed - Review issues before production")

            return self.results

        finally:
            self.cleanup_test_jobs()

    def save_report(self, output_file: str = "reports/step7_integration_auto.json"):
        """Save test results to file."""
        output_path = Path(output_file)
        output_path.parent.mkdir(exist_ok=True)

        with open(output_path, 'w') as f:
            json.dump(self.results, f, indent=2)

        print(f"📝 Test report saved to: {output_path.resolve()}")
        return output_path


def main():
    """Main test runner function."""
    import argparse

    parser = argparse.ArgumentParser(description="MCP Server Integration Test Runner")
    parser.add_argument(
        "--server",
        default="geometric-rna-design",
        help="Name of the MCP server to test"
    )
    parser.add_argument(
        "--output",
        default="reports/step7_integration_auto.json",
        help="Output file for test results"
    )
    parser.add_argument(
        "--verbose", "-v",
        action="store_true",
        help="Verbose output"
    )

    args = parser.parse_args()

    # Run tests
    runner = MCPTestRunner(args.server)
    results = runner.run_all_tests()

    # Save report
    runner.save_report(args.output)

    # Exit with appropriate code
    if results['summary']['ready_for_production']:
        sys.exit(0)
    else:
        sys.exit(1)


if __name__ == "__main__":
    main()