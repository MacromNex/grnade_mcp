"""Job management for long-running tasks."""

import uuid
import json
import subprocess
import threading
import re
import signal
import hashlib
import csv
from pathlib import Path
from datetime import datetime
from typing import Optional, Dict, Any, List
from enum import Enum
import sys
import os


class JobStatus(Enum):
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


class JobManager:
    """Manages asynchronous job execution."""

    def __init__(self, jobs_dir: Path = None):
        self.jobs_dir = jobs_dir or Path(__file__).parent.parent.parent / "jobs"
        self.jobs_dir.mkdir(parents=True, exist_ok=True)
        self._running_jobs: Dict[str, subprocess.Popen] = {}
        self._cancelled_jobs: set[str] = set()
        self._metadata_lock = threading.RLock()
        self._instance_token = uuid.uuid4().hex
        self._reconcile_orphans()

    @staticmethod
    def _validate_job_id(job_id: str) -> str:
        """Reject IDs that could escape the jobs directory."""
        if not isinstance(job_id, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", job_id):
            raise ValueError("job_id must contain only letters, digits, underscore, or hyphen")
        return job_id

    def _job_dir(self, job_id: str) -> Path:
        job_id = self._validate_job_id(job_id)
        path = (self.jobs_dir / job_id).resolve()
        root = self.jobs_dir.resolve()
        if path.parent != root:
            raise ValueError("job_id resolves outside the jobs directory")
        return path

    def _reconcile_orphans(self) -> None:
        """Mark jobs left running by a previous manager instance as failed."""
        for job_dir in self.jobs_dir.iterdir():
            if not job_dir.is_dir():
                continue
            try:
                metadata = self._load_metadata(job_dir.name)
            except ValueError:
                continue
            if not metadata:
                continue
            if metadata.get("status") in {
                JobStatus.PENDING.value,
                JobStatus.RUNNING.value,
            }:
                pid = metadata.get("pid")
                if pid and self._pid_is_alive(int(pid)):
                    metadata["orphaned"] = True
                    metadata["error"] = "Job process is alive but not owned by this manager"
                    metadata["orphan_pid"] = int(pid)
                    self._save_metadata(job_dir.name, metadata)
                    continue
                metadata["status"] = JobStatus.FAILED.value
                metadata["error"] = "Job process is no longer owned by this manager"
                metadata["completed_at"] = datetime.now().isoformat()
                self._save_metadata(job_dir.name, metadata)

    @staticmethod
    def _pid_is_alive(pid: int) -> bool:
        try:
            os.kill(pid, 0)
            return True
        except (ProcessLookupError, ValueError):
            return False
        except PermissionError:
            return True

    def submit_job(
        self,
        script_path: str,
        args: Dict[str, Any],
        job_name: str = None
    ) -> Dict[str, Any]:
        """Submit a new job for background execution.

        Args:
            script_path: Path to the script to run
            args: Arguments to pass to the script
            job_name: Optional name for the job

        Returns:
            Dict with job_id and status
        """
        job_id = str(uuid.uuid4())[:8]
        job_dir = self._job_dir(job_id)
        job_dir.mkdir(parents=True, exist_ok=True)

        # Save job metadata
        metadata = {
            "job_id": job_id,
            "job_name": job_name or f"job_{job_id}",
            "script": script_path,
            "args": args,
            "status": JobStatus.PENDING.value,
            "submitted_at": datetime.now().isoformat(),
            "started_at": None,
            "completed_at": None,
            "error": None,
            "manager_token": self._instance_token,
        }

        self._save_metadata(job_id, metadata)

        # Start job in background
        self._start_job(job_id, script_path, args, job_dir)

        return {
            "status": "submitted",
            "job_id": job_id,
            "message": f"Job submitted. Use get_job_status('{job_id}') to check progress."
        }

    def _start_job(self, job_id: str, script_path: str, args: Dict, job_dir: Path):
        """Start job execution in background thread."""
        def run_job():
            metadata = self._load_metadata(job_id)
            if metadata is None:
                return
            metadata["status"] = JobStatus.RUNNING.value
            metadata["started_at"] = datetime.now().isoformat()
            self._save_metadata(job_id, metadata)

            try:
                # Build command
                cmd = [sys.executable, script_path]
                for key, value in args.items():
                    if value is not None:
                        # Handle boolean flags
                        if isinstance(value, bool):
                            if value:  # Only add flag if True
                                cmd.append(f"--{key}")
                        # Handle list arguments (convert to comma-separated strings)
                        elif isinstance(value, list):
                            cmd.extend([f"--{key}", ",".join(str(v) for v in value)])
                        else:
                            cmd.extend([f"--{key}", str(value)])

                # Set output paths - ensure we specify output file/dir for the job
                if "output_file" not in args and "output_dir" not in args and "output" not in args:
                    output_file = job_dir / "output.json"
                    cmd.extend(["--output", str(output_file)])

                # Run script with proper working directory
                log_file = job_dir / "job.log"
                script_dir = Path(script_path).parent
                before = self._snapshot_artifacts(args)

                with open(log_file, 'w') as log:
                    process = subprocess.Popen(
                        cmd,
                        stdout=log,
                        stderr=subprocess.STDOUT,
                        cwd=str(script_dir.parent),  # Set working directory to project root
                        env=dict(os.environ, PYTHONPATH=str(script_dir.parent)),
                        start_new_session=True,
                    )
                    metadata["pid"] = process.pid
                    self._save_metadata(job_id, metadata)
                    self._running_jobs[job_id] = process
                    process.wait()

                # Update status
                if job_id in self._cancelled_jobs:
                    metadata["status"] = JobStatus.CANCELLED.value
                elif process.returncode == 0:
                    artifacts = self._collect_artifacts(job_dir, args, before=before)
                    metadata["artifacts"] = artifacts
                    if args.get("output_dir") and not artifacts:
                        metadata["status"] = JobStatus.FAILED.value
                        metadata["error"] = "Job exited successfully but produced no artifacts"
                    else:
                        metadata["status"] = JobStatus.COMPLETED.value
                else:
                    metadata["status"] = JobStatus.FAILED.value
                    metadata["error"] = f"Process exited with code {process.returncode}"

            except Exception as e:
                metadata["status"] = JobStatus.FAILED.value
                metadata["error"] = str(e)
                print(f"Job {job_id} failed: {e}")

            finally:
                metadata["completed_at"] = datetime.now().isoformat()
                self._save_metadata(job_id, metadata)
                self._running_jobs.pop(job_id, None)
                self._cancelled_jobs.discard(job_id)

        thread = threading.Thread(target=run_job, daemon=True)
        thread.start()

    @staticmethod
    def _artifact_entry(path: Path) -> Dict[str, Any]:
        return {
            "path": str(path),
            "size": path.stat().st_size,
            "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
        }

    def _snapshot_artifacts(self, args: Dict[str, Any]) -> Dict[str, tuple[int, int]]:
        output_dir = args.get("output_dir")
        if not output_dir:
            return {}
        root = Path(output_dir)
        if not root.is_dir():
            return {}
        snapshot = {}
        for path in root.rglob("*"):
            if not path.is_file() or path.suffix.lower() not in {".csv", ".json", ".fasta", ".fa"}:
                continue
            try:
                stat = path.stat()
                snapshot[str(path.resolve())] = (stat.st_size, stat.st_mtime_ns)
            except OSError:
                continue
        return snapshot

    def _collect_artifacts(
        self,
        job_dir: Path,
        args: Dict[str, Any],
        before: Optional[Dict[str, tuple[int, int]]] = None,
    ) -> List[Dict[str, Any]]:
        artifacts = []
        candidates = []
        output_dir = args.get("output_dir")
        if output_dir:
            root = Path(output_dir)
            if root.is_dir():
                candidates.extend(
                    path for path in root.rglob("*")
                    if path.is_file() and path.suffix.lower() in {".csv", ".json", ".fasta", ".fa"}
                    and (
                        before is None
                        or str(path.resolve()) not in before
                        or before[str(path.resolve())] != (
                            path.stat().st_size, path.stat().st_mtime_ns
                        )
                    )
                )
        for pattern in ("*.json", "*.csv", "*.fasta", "*.fa"):
            candidates.extend(job_dir.glob(pattern))
        seen = set()
        for path in candidates:
            resolved = path.resolve()
            if resolved in seen or resolved.name == "metadata.json":
                continue
            seen.add(resolved)
            try:
                artifacts.append(self._artifact_entry(resolved))
            except OSError:
                continue
        return sorted(artifacts, key=lambda item: item["path"])

    def get_job_status(self, job_id: str) -> Dict[str, Any]:
        """Get status of a submitted job."""
        try:
            self._validate_job_id(job_id)
        except ValueError as exc:
            return {"status": "error", "error": str(exc)}
        metadata = self._load_metadata(job_id)
        if not metadata:
            return {"status": "error", "error": f"Job {job_id} not found"}

        result = {
            "job_id": job_id,
            "job_name": metadata.get("job_name"),
            "status": metadata["status"],
            "submitted_at": metadata.get("submitted_at"),
            "started_at": metadata.get("started_at"),
            "completed_at": metadata.get("completed_at")
        }

        if metadata["status"] == JobStatus.FAILED.value:
            result["error"] = metadata.get("error")
        if metadata.get("orphaned"):
            result["orphaned"] = True
            result["error"] = metadata.get("error")
        if metadata.get("artifacts"):
            result["artifacts"] = metadata["artifacts"]

        return result

    def get_job_result(self, job_id: str) -> Dict[str, Any]:
        """Get results of a completed job."""
        try:
            job_dir = self._job_dir(job_id)
        except ValueError as exc:
            return {"status": "error", "error": str(exc)}
        metadata = self._load_metadata(job_id)
        if not metadata:
            return {"status": "error", "error": f"Job {job_id} not found"}

        if metadata["status"] != JobStatus.COMPLETED.value:
            return {
                "status": "error",
                "error": f"Job not completed. Current status: {metadata['status']}"
            }

        artifacts = metadata.get("artifacts", [])

        # Load output
        output_file = job_dir / "output.json"

        if output_file.exists():
            try:
                with open(output_file) as f:
                    result = json.load(f)
                return {"status": "success", "result": result}
            except Exception as e:
                return {"status": "error", "error": f"Failed to read output file: {e}"}
        else:
            # Try to find any output files in the job directory
            output_files = [
                path for path in job_dir.glob("*")
                if path.suffix in {".json", ".csv"} and path.name != "metadata.json"
            ]
            if output_files:
                try:
                    output_file = output_files[0]
                    if output_file.suffix == ".json":
                        with open(output_file) as f:
                            result = json.load(f)
                    else:
                        result = {"output_file": str(output_file), "type": "csv"}
                    return {"status": "success", "result": result, "output_file": str(output_file)}
                except Exception as e:
                    return {"status": "error", "error": f"Failed to read output file: {e}"}
            else:
                if artifacts:
                    csv_artifacts = [
                        item for item in artifacts
                        if item["path"].lower().endswith(".csv")
                    ]
                    if csv_artifacts:
                        path = Path(csv_artifacts[0]["path"])
                        try:
                            with path.open(newline="") as handle:
                                rows = list(csv.DictReader(handle))
                            return {
                                "status": "success",
                                "result": {"rows": rows, "artifacts": artifacts},
                                "artifacts": artifacts,
                                "output_file": str(path),
                            }
                        except Exception as exc:
                            return {
                                "status": "error",
                                "error": f"Failed to read artifact CSV: {exc}",
                            }
                    return {
                        "status": "success",
                        "result": {"artifacts": artifacts},
                        "artifacts": artifacts,
                    }
                return {"status": "error", "error": "No output files found"}

    def get_job_log(self, job_id: str, tail: int = 50) -> Dict[str, Any]:
        """Get log output from a job."""
        try:
            job_dir = self._job_dir(job_id)
        except ValueError as exc:
            return {"status": "error", "error": str(exc)}
        log_file = job_dir / "job.log"

        if not log_file.exists():
            return {"status": "error", "error": f"Log not found for job {job_id}"}

        try:
            with open(log_file) as f:
                lines = f.readlines()

            log_lines = lines[-tail:] if tail > 0 else lines

            return {
                "status": "success",
                "job_id": job_id,
                "log_lines": [line.rstrip() for line in log_lines],
                "total_lines": len(lines)
            }
        except Exception as e:
            return {"status": "error", "error": f"Failed to read log: {e}"}

    def cancel_job(self, job_id: str) -> Dict[str, Any]:
        """Cancel a running job."""
        try:
            self._validate_job_id(job_id)
        except ValueError as exc:
            return {"status": "error", "error": str(exc)}
        if job_id in self._running_jobs:
            try:
                self._cancelled_jobs.add(job_id)
                process = self._running_jobs[job_id]
                try:
                    os.killpg(os.getpgid(process.pid), signal.SIGTERM)
                except (ProcessLookupError, PermissionError):
                    process.terminate()
                try:
                    process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    try:
                        os.killpg(os.getpgid(process.pid), signal.SIGKILL)
                    except (ProcessLookupError, PermissionError):
                        process.kill()
                    process.wait(timeout=5)
                metadata = self._load_metadata(job_id)
                if metadata:
                    metadata["status"] = JobStatus.CANCELLED.value
                    metadata["completed_at"] = datetime.now().isoformat()
                    metadata["error"] = None
                    self._save_metadata(job_id, metadata)
                return {"status": "success", "message": f"Job {job_id} cancelled"}
            except Exception as e:
                return {"status": "error", "error": f"Failed to cancel job: {e}"}

        metadata = self._load_metadata(job_id)
        if metadata and metadata.get("orphaned") and metadata.get("orphan_pid"):
            pid = int(metadata["orphan_pid"])
            if self._pid_is_alive(pid):
                try:
                    os.killpg(os.getpgid(pid), signal.SIGTERM)
                except (ProcessLookupError, PermissionError) as exc:
                    return {"status": "error", "error": f"Failed to cancel orphan: {exc}"}
                metadata["status"] = JobStatus.CANCELLED.value
                metadata["orphaned"] = False
                metadata["error"] = None
                metadata["completed_at"] = datetime.now().isoformat()
                self._save_metadata(job_id, metadata)
                return {"status": "success", "message": f"Orphaned job {job_id} cancelled"}

        # Check if job is already completed/failed
        if metadata:
            if metadata["status"] in [JobStatus.COMPLETED.value, JobStatus.FAILED.value, JobStatus.CANCELLED.value]:
                return {"status": "error", "error": f"Job {job_id} is already {metadata['status']}"}

        return {"status": "error", "error": f"Job {job_id} not found or not running"}

    def list_jobs(self, status: Optional[str] = None) -> Dict[str, Any]:
        """List all jobs, optionally filtered by status."""
        valid_statuses = {item.value for item in JobStatus}
        if status is not None and status not in valid_statuses:
            return {
                "status": "error",
                "error": f"Invalid status: {status}. Expected one of {sorted(valid_statuses)}",
            }
        jobs = []
        try:
            for job_dir in self.jobs_dir.iterdir():
                if job_dir.is_dir():
                    metadata = self._load_metadata(job_dir.name)
                    if metadata:
                        if status is None or metadata["status"] == status:
                            jobs.append({
                                "job_id": metadata["job_id"],
                                "job_name": metadata.get("job_name"),
                                "status": metadata["status"],
                                "submitted_at": metadata.get("submitted_at"),
                                "started_at": metadata.get("started_at"),
                                "completed_at": metadata.get("completed_at")
                            })
        except Exception as e:
            return {"status": "error", "error": f"Failed to list jobs: {e}"}

        # Sort by submission time (most recent first)
        jobs.sort(key=lambda x: x.get("submitted_at", ""), reverse=True)

        return {"status": "success", "jobs": jobs, "total": len(jobs)}

    def _save_metadata(self, job_id: str, metadata: Dict):
        """Save job metadata to disk."""
        try:
            meta_file = self._job_dir(job_id) / "metadata.json"
            meta_file.parent.mkdir(parents=True, exist_ok=True)
            with self._metadata_lock:
                temp_file = meta_file.with_suffix(
                    f".json.tmp-{os.getpid()}-{threading.get_ident()}"
                )
                with open(temp_file, 'w') as f:
                    json.dump(metadata, f, indent=2)
                    f.flush()
                    os.fsync(f.fileno())
                os.replace(temp_file, meta_file)
        except ValueError:
            raise
        except Exception as e:
            print(f"Failed to save metadata for job {job_id}: {e}")

    def _load_metadata(self, job_id: str) -> Optional[Dict]:
        """Load job metadata from disk."""
        try:
            meta_file = self._job_dir(job_id) / "metadata.json"
            with self._metadata_lock:
                if meta_file.exists():
                    with open(meta_file) as f:
                        return json.load(f)
        except ValueError:
            raise
        except Exception as e:
            print(f"Failed to load metadata for job {job_id}: {e}")
        return None


# Global job manager instance
job_manager = JobManager()
