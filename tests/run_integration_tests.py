#!/usr/bin/env python3
"""
Automated integration test runner for geometric-rna-design MCP server.

This script validates that all registered tools are discoverable and that each
tool's success and applicable error boundaries follow its FastMCP contract.
"""

import json
import asyncio
import importlib
import os
import shutil
import subprocess
import sys
import tempfile
import time
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Any, Optional, Union

EXPECTED_TOOLS = (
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
)


def _tool_payload(result: Any) -> Any:
    """Extract the structured JSON payload from a FastMCP ToolResult."""
    payload = getattr(result, "structured_content", None)
    if payload is not None:
        return payload
    content = getattr(result, "content", None) or []
    if content and getattr(content[0], "text", None):
        return json.loads(content[0].text)
    raise ValueError("Tool returned no structured JSON payload")


def _invoke_tool(server_module: Any, name: str, arguments: Dict[str, Any]) -> Dict[str, Any]:
    async def invoke():
        return await server_module.mcp._tool_manager.call_tool(name, arguments)

    return _tool_payload(asyncio.run(invoke()))


def _discover_tools(server_module: Any) -> Dict[str, Dict[str, Any]]:
    async def discover():
        return await server_module.mcp.get_tools()

    tools = asyncio.run(discover())
    return {
        name: {
            "description": tool.description or "",
            "input_schema": tool.parameters,
        }
        for name, tool in sorted(tools.items())
    }


def run_tool_contracts(
    server_module: Any, work_dir: Union[str, Path]
) -> tuple[List[Dict[str, Any]], Dict[str, Dict[str, Any]]]:
    """Discover and invoke every registered tool against deterministic fixtures."""
    work_dir = Path(work_dir)
    work_dir.mkdir(parents=True, exist_ok=True)
    discovery = _discover_tools(server_module)

    class FakeJobManager:
        def __init__(self, root):
            from jobs.manager import JobManager

            self._manager = JobManager(root)
            self._completed_job_id = self._seed_job(
                root.parent / "contract_completed.py",
                "Completed contract job",
                'import argparse, json\n'
                'parser = argparse.ArgumentParser()\n'
                'parser.add_argument("--output")\n'
                'args = parser.parse_args()\n'
                'with open(args.output, "w") as handle:\n'
                '    json.dump({"contract": "completed"}, handle)\n',
                terminal={"completed"},
            )
            self._running_job_id = self._seed_job(
                root.parent / "contract_running.py",
                "Running contract job",
                "import time\ntime.sleep(30)\n",
                terminal={"running"},
            )

        def submit_job(self, **kwargs):
            return {
                "status": "submitted",
                "job_id": "contract-submitted-job",
                "message": "Contract fixture submitted",
            }

        def _job_id_for(self, job_id):
            if job_id == "contract-submitted-job":
                return self._completed_job_id
            if job_id == "contract-running-job":
                return self._running_job_id
            return job_id

        def _seed_job(self, script_path, name, source, terminal):
            script_path.write_text(source)
            job_id = self._manager.submit_job(
                script_path=str(script_path),
                args={},
                job_name=name,
            )["job_id"]
            deadline = time.monotonic() + 30
            while time.monotonic() < deadline:
                status = self._manager.get_job_status(job_id)
                if status.get("status") in terminal:
                    return job_id
                if status.get("status") in {"failed", "cancelled", "error"}:
                    raise RuntimeError(f"Contract fixture {name} failed: {status}")
                time.sleep(0.05)
            raise RuntimeError(f"Contract fixture {name} did not reach {terminal}")

        def get_job_status(self, job_id):
            resolved = self._job_id_for(job_id)
            deadline = time.monotonic() + 30
            while time.monotonic() < deadline:
                result = self._manager.get_job_status(resolved)
                if result.get("status") in {"completed", "failed", "cancelled", "error"}:
                    return result
                time.sleep(0.05)
            return {"status": "error", "error": "Contract job did not reach a terminal state"}

        def get_job_result(self, job_id):
            return self._manager.get_job_result(self._job_id_for(job_id))

        def get_job_log(self, job_id, tail=50):
            return self._manager.get_job_log(self._job_id_for(job_id), tail)

        def cancel_job(self, job_id):
            return self._manager.cancel_job(self._job_id_for(job_id))

        def list_jobs(self, status=None):
            return self._manager.list_jobs(status)

    calls = {
        "get_job_status": {"job_id": "${submitted_job_id}"},
        "get_job_result": {"job_id": "${submitted_job_id}"},
        "get_job_log": {"job_id": "${submitted_job_id}", "tail": 5},
        "cancel_job": {"job_id": "contract-running-job"},
        "list_jobs": {"status": "completed"},
        "analyze_rna_structure": {
            "secondary_structure": "(((...)))",
            "verbose": False,
        },
        "evaluate_rna_sequences": {
            "sequences": ["GGGAAACCC"],
            "target_structure": "(((...)))",
            "use_basic_stats": True,
            "verbose": False,
        },
        "submit_rna_inverse_design": {
            "secondary_structure": "(((...)))",
            "native_seq": "AAAACCCUU",
            "mode": "2d",
            "n_designs": 1,
            "output_dir": str(work_dir / "inverse-design"),
        },
        "submit_batch_rna_pipeline": {
            "targets": [
                {
                    "name": "contract-hairpin",
                    "secondary_structure": "(((...)))",
                    "mode": "2d",
                    "native_seq": "AAAACCCUU",
                }
            ],
            "output_dir": str(work_dir / "batch-pipeline"),
        },
        "submit_batch_rna_evaluation": {
            "sequences_list": [["GGGAAACCC"]],
            "target_structures": ["(((...)))"],
            "output_dir": str(work_dir / "batch-evaluation"),
        },
        "validate_rna_inputs": {
            "sequence": "GGGAAACCC",
            "secondary_structure": "(((...)))",
        },
        "get_example_data": {},
    }
    error_calls = {
        "get_job_status": {"job_id": "missing-contract-job"},
        "get_job_result": {"job_id": "missing-contract-job"},
        "get_job_log": {"job_id": "missing-contract-job"},
        "cancel_job": {"job_id": "missing-contract-job"},
        "list_jobs": {"status": "not-a-status"},
        "analyze_rna_structure": {
            "secondary_structure": "((..))]",
            "verbose": False,
        },
        "evaluate_rna_sequences": {
            "sequences": ["GGGAAACCC"],
            "use_basic_stats": True,
            "verbose": False,
        },
        "submit_rna_inverse_design": {
            "secondary_structure": "((..))]",
            "native_seq": "AAAACCC",
            "mode": "2d",
            "n_designs": 1,
            "output_dir": str(work_dir / "invalid-inverse-design"),
        },
        "submit_batch_rna_pipeline": {
            "output_dir": str(work_dir / "invalid-batch-pipeline"),
        },
        "submit_batch_rna_evaluation": {
            "sequences_list": [["GGGAAACCC"]],
            "target_structures": ["(((...)))", "(((...)))"],
            "output_dir": str(work_dir / "invalid-batch-evaluation"),
        },
        "validate_rna_inputs": {
            "sequence": "GGGAAACCC",
            "secondary_structure": "((..))]",
        },
        "get_example_data": None,
    }

    original_manager = server_module.job_manager
    server_module.job_manager = FakeJobManager(work_dir / "jobs")
    records = []
    try:
        submitted_job_id = None
        ordered_tools = (
            "submit_rna_inverse_design",
            "submit_batch_rna_pipeline",
            "submit_batch_rna_evaluation",
        ) + tuple(name for name in EXPECTED_TOOLS if name not in {
            "submit_rna_inverse_design",
            "submit_batch_rna_pipeline",
            "submit_batch_rna_evaluation",
        })
        for name in ordered_tools:
            arguments = {
                key: (
                    submitted_job_id if value == "${submitted_job_id}"
                    else value
                )
                for key, value in calls[name].items()
            }
            record = {
                "tool": name,
                "arguments": arguments,
                "status": "failed",
                "payload_status": None,
                "payload": None,
                "json_serializable": False,
            }
            try:
                payload = _invoke_tool(server_module, name, arguments)
                record["payload"] = payload
                record["payload_status"] = (
                    payload.get("status") if isinstance(payload, dict) else None
                )
                json.dumps(payload)
                record["json_serializable"] = True
                success_statuses = {"success", "submitted", "completed"}
                if name == "analyze_rna_structure":
                    success_statuses.add("partial")
                if record["payload_status"] not in success_statuses:
                    record["error"] = f"Unexpected payload status: {record['payload_status']}"
                elif not isinstance(payload, (dict, list)):
                    record["error"] = "Payload is not a JSON object or array"
                else:
                    record["status"] = "passed"
                    if name in {
                        "submit_rna_inverse_design",
                        "submit_batch_rna_pipeline",
                        "submit_batch_rna_evaluation",
                    } and submitted_job_id is None:
                        submitted_job_id = payload.get("job_id")
            except Exception as exc:
                record["error"] = f"{type(exc).__name__}: {exc}"
            error_record = {
                "arguments": error_calls[name],
                "status": "not_applicable",
            }
            if error_calls[name] is not None:
                error_record["status"] = "failed"
                try:
                    payload = _invoke_tool(server_module, name, error_calls[name])
                    error_record["payload_status"] = payload.get("status")
                    json.dumps(payload)
                    error_record["json_serializable"] = True
                    if payload.get("status") == "error":
                        error_record["status"] = "passed"
                    else:
                        error_record["error"] = (
                            "Invalid input was not rejected with status=error"
                        )
                except Exception as exc:
                    if type(exc).__name__ == "ValidationError":
                        error_record["status"] = "passed"
                        error_record["rejected_by"] = "protocol_validation"
                    else:
                        error_record["error"] = f"{type(exc).__name__}: {exc}"
                    error_record["error"] = str(exc)
            record["error_path"] = error_record
            records.append(record)
        records.sort(key=lambda item: EXPECTED_TOOLS.index(item["tool"]))
    finally:
        server_module.job_manager = original_manager

    return records, discovery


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

    def _run_command(
        self,
        command: List[str],
        timeout: int = 30,
        env: Optional[Dict[str, str]] = None,
    ) -> Dict[str, Any]:
        """Run a shell command and capture output."""
        try:
            result = subprocess.run(
                command,
                capture_output=True,
                text=True,
                timeout=timeout,
                cwd=Path(__file__).parent.parent,
                env=env,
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
        project_root = Path(__file__).resolve().parent.parent
        env = os.environ.copy()
        env["PYTHONPATH"] = os.pathsep.join(
            [str(project_root / "src"), str(project_root / "scripts"), str(project_root)]
        )

        # Test 1: Syntax check
        result = self._run_command(
            [sys.executable, "-m", "py_compile", "src/server.py"], env=env
        )
        syntax_ok = result["success"]

        # Test 2: Import and discovery check
        import_result = self._run_command([
            sys.executable, "-c",
            "import asyncio, json, server; "
            "print(json.dumps(sorted(asyncio.run(server.mcp.get_tools()))))"
        ], env=env)
        import_ok = import_result["success"]
        discovered = []
        if import_ok:
            try:
                discovered = json.loads(import_result["stdout"])
            except json.JSONDecodeError:
                pass
        tools_ok = discovered == sorted(EXPECTED_TOOLS)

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
                "discovered_tools": discovered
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

        tmp_root = Path(
            os.environ.get("TMPDIR", "/data1024/macromnex/tmp/grnade_mcp")
        )
        tmp_root.mkdir(parents=True, exist_ok=True)
        jobs_dir = Path(tempfile.mkdtemp(prefix="integration-jobs-", dir=tmp_root))
        try:
            writable = jobs_dir.stat().st_mode & 0o200
            exists = jobs_dir.exists()
            is_dir = jobs_dir.is_dir()
        finally:
            shutil.rmtree(jobs_dir, ignore_errors=True)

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
        """Discover and invoke every tool through the FastMCP tool contract."""
        print("🔧 Testing all registered tool contracts...")

        project_root = Path(__file__).resolve().parent.parent
        sys.path[:0] = [
            str(project_root / "src"),
            str(project_root / "scripts"),
            str(project_root),
        ]
        server_module = importlib.import_module("server")
        tmp_root = Path(
            os.environ.get("TMPDIR", "/data1024/macromnex/tmp/grnade_mcp")
        )
        tmp_root.mkdir(parents=True, exist_ok=True)
        work_dir = Path(tempfile.mkdtemp(prefix="tool-contracts-", dir=tmp_root))
        try:
            records, discovery = run_tool_contracts(server_module, work_dir)
        finally:
            shutil.rmtree(work_dir, ignore_errors=True)

        passed = [record for record in records if record["status"] == "passed"]
        error_paths = [record["error_path"] for record in records]
        error_paths_passed = [
            record for record in error_paths if record["status"] == "passed"
        ]
        error_paths_applicable = [
            record for record in error_paths if record["status"] != "not_applicable"
        ]
        success = (
            set(discovery) == set(EXPECTED_TOOLS)
            and len(records) == len(EXPECTED_TOOLS)
            and len(passed) == len(EXPECTED_TOOLS)
            and len(error_paths_passed) == len(error_paths_applicable) == 11
        )
        self.results["tool_contracts"] = {
            "expected": list(EXPECTED_TOOLS),
            "discovered": discovery,
            "calls": records,
            "passed": len(passed),
            "total": len(EXPECTED_TOOLS),
            "error_paths_passed": len(error_paths_passed),
            "error_paths_total": len(error_paths_applicable),
        }
        self.results["tests"]["tool_contracts"] = {
            "status": "passed" if success else "failed",
            "passed": len(passed),
            "total": len(EXPECTED_TOOLS),
            "error_paths_passed": len(error_paths_passed),
            "error_paths_total": len(error_paths_applicable),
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

        contract = self.results.get("tool_contracts", {})
        contract_passed = contract.get("passed", 0) == len(EXPECTED_TOOLS)
        error_paths_passed = (
            contract.get("error_paths_passed", 0)
            == contract.get("error_paths_total", 0)
            == 11
        )
        self.results["summary"] = {
            "total_tests": total_tests,
            "passed": passed_tests,
            "failed": failed_tests,
            "pass_rate": f"{passed_tests/total_tests*100:.1f}%" if total_tests > 0 else "0%",
            "test_duration_seconds": test_duration.total_seconds(),
            "issues_found": len(self.results["issues"]),
            "tool_contracts_passed": contract.get("passed", 0),
            "tool_contracts_total": len(EXPECTED_TOOLS),
            "tool_contract_passed": contract_passed,
            "tool_error_paths_passed": contract.get("error_paths_passed", 0),
            "tool_error_paths_total": contract.get("error_paths_total", 0),
            "tool_error_path_passed": error_paths_passed,
            "model_paths_exercised": False,
            "ready_for_production": False,
            "exit_ok": (
                failed_tests == 0
                and len(self.results["issues"]) == 0
                and contract_passed
                and error_paths_passed
            ),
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
                ("Example Data Availability", self.test_example_data_availability),
                ("Job Directory Setup", self.test_job_directory_setup),
                ("Tool Contract Coverage", self.test_server_tools_via_python),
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
            print(
                "   Tool contracts: "
                f"{self.results['summary']['tool_contracts_passed']}/"
                f"{self.results['summary']['tool_contracts_total']}"
            )
            print(
                "   Error boundaries: "
                f"{self.results['summary']['tool_error_paths_passed']}/"
                f"{self.results['summary']['tool_error_paths_total']}"
            )

            if self.results['summary']['exit_ok']:
                print("✅ Tool-contract suite passed.")
                print("ℹ️  Model/L3 production readiness was not assessed by this runner.")
            else:
                print("⚠️  Tool-contract suite failed - Review issues before release")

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
    if results['summary']['exit_ok']:
        sys.exit(0)
    else:
        sys.exit(1)


if __name__ == "__main__":
    main()
