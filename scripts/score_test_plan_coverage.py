#!/usr/bin/env python3
"""
Score the pytest suites generated in benchmark_test_plan_use_case.py by actually
running them with pytest-cov against the pinned work_order_allocator.py fixture.

This is the objective metric the routing-quality plan asked for: coverage % is
measured, not judged, so it isolates "did the model produce tests that actually
exercise the code" from subjective quality opinions.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from _vllm_env import project_root

RESULTS_FILE = "test_plan_use_case_results.json"
FIXTURE_MODULE = "work_order_allocator"
FIXTURE_DIR = "benchmarks/fixtures"

# Matches pytest's short summary line, e.g. "6 failed, 3 passed, 7 errors in 0.07s"
# or "58 passed in 0.14s". Coverage.py counts a line as "covered" the moment it
# executes, even inside a test that then fails an assertion or errors out --
# so line coverage alone can look high while the generated tests are mostly
# broken. We parse these counts so that isn't hidden from the report.
PYTEST_SUMMARY_RE = re.compile(r"(\d+) (passed|failed|error|errors|skipped)")


def _parse_pytest_summary(stdout: str) -> dict:
    counts = {"passed": 0, "failed": 0, "error": 0, "skipped": 0}
    # Only the last summary line matters if pytest prints intermediate output.
    for line in stdout.splitlines()[::-1]:
        matches = PYTEST_SUMMARY_RE.findall(line)
        if matches:
            for count, label in matches:
                key = "error" if label.startswith("error") else label
                counts[key] = int(count)
            break
    total = counts["passed"] + counts["failed"] + counts["error"]
    pass_rate = round(counts["passed"] / total, 3) if total else None
    return {
        "num_passed": counts["passed"],
        "num_failed": counts["failed"],
        "num_errors": counts["error"],
        "num_skipped": counts["skipped"],
        "num_tests_total": total,
        "pass_rate": pass_rate,
    }


def run_pytest_coverage(test_code: str, backend_label: str) -> dict:
    """Write test_code to a temp dir alongside the fixture module and run
    pytest --cov against it. Returns line/branch coverage + pass/fail counts."""
    fixture_dir = project_root() / FIXTURE_DIR

    with tempfile.TemporaryDirectory(prefix=f"test_plan_{backend_label}_") as tmp:
        tmp_path = Path(tmp)
        test_file = tmp_path / "test_generated.py"
        test_file.write_text(test_code)
        # Generated tests are told to import the module directly (no package
        # prefix) since the pinned code was shown to the model without one.
        shutil.copy(fixture_dir / f"{FIXTURE_MODULE}.py", tmp_path / f"{FIXTURE_MODULE}.py")

        cov_json = tmp_path / "coverage.json"
        cmd = [
            sys.executable,
            "-m",
            "pytest",
            str(test_file),
            f"--cov={FIXTURE_MODULE}",
            "--cov-branch",
            f"--cov-report=json:{cov_json}",
            "-q",
            "--no-header",
        ]
        env = {**os.environ, "PYTHONPATH": str(tmp_path)}
        proc = subprocess.run(cmd, cwd=tmp_path, env=env, capture_output=True, text=True, timeout=120)

        result = {
            "backend": backend_label,
            "pytest_exit_code": proc.returncode,
            "pytest_stdout_tail": proc.stdout[-2000:],
            "pytest_stderr_tail": proc.stderr[-1000:] if proc.returncode not in (0, 1) else "",
            "line_coverage_pct": None,
            "branch_coverage_pct": None,
            "num_statements": None,
            "num_missing": None,
            **_parse_pytest_summary(proc.stdout),
        }

        if cov_json.exists():
            try:
                cov_data = json.loads(cov_json.read_text())
                files = cov_data.get("files", {})
                match = next((v for k, v in files.items() if k.endswith(f"{FIXTURE_MODULE}.py")), None)
                if match:
                    summary = match["summary"]
                    result["line_coverage_pct"] = round(summary.get("percent_covered", 0.0), 1)
                    result["num_statements"] = summary.get("num_statements")
                    result["num_missing"] = summary.get("missing_lines")
                    num_branches = summary.get("num_branches")
                    covered_branches = summary.get("covered_branches")
                    if num_branches:
                        result["branch_coverage_pct"] = round(100.0 * covered_branches / num_branches, 1)
            except Exception as exc:  # noqa: BLE001
                result["coverage_parse_error"] = str(exc)
        else:
            result["coverage_parse_error"] = "coverage.json not produced (tests likely failed to collect/import)"

        return result


def main() -> int:
    results_path = project_root() / "benchmarks" / RESULTS_FILE
    if not results_path.exists():
        print(f"Run scripts/benchmark_test_plan_use_case.py first (missing {results_path})", file=sys.stderr)
        return 1

    report = json.loads(results_path.read_text())
    coverage: dict = {}

    sh = report.get("self_hosted", {})
    sh_code = sh.get("final_test_code")
    if sh_code:
        print(f"==> Scoring self-hosted ({sh.get('backend')}) generated tests...")
        coverage["self_hosted"] = run_pytest_coverage(sh_code, "self_hosted")
        c = coverage["self_hosted"]
        print(
            f"    line_coverage={c['line_coverage_pct']}% exit_code={c['pytest_exit_code']} "
            f"passed={c['num_passed']} failed={c['num_failed']} errors={c['num_errors']}"
        )
    else:
        coverage["self_hosted"] = {"error": "No extractable pytest code block found in self-hosted session"}

    fr = report.get("frontier") or {}
    fr_code = fr.get("final_test_code")
    if fr_code:
        print(f"==> Scoring frontier ({fr.get('backend')}) generated tests...")
        coverage["frontier"] = run_pytest_coverage(fr_code, "frontier")
        c = coverage["frontier"]
        print(
            f"    line_coverage={c['line_coverage_pct']}% exit_code={c['pytest_exit_code']} "
            f"passed={c['num_passed']} failed={c['num_failed']} errors={c['num_errors']}"
        )
    else:
        coverage["frontier"] = {"error": "No extractable pytest code block found (frontier not run, or no code block)"}

    sh_cov = coverage["self_hosted"].get("line_coverage_pct")
    fr_cov = coverage["frontier"].get("line_coverage_pct")
    coverage["coverage_ratio"] = round(sh_cov / fr_cov, 3) if sh_cov is not None and fr_cov else None

    report["coverage"] = coverage
    results_path.write_text(json.dumps(report, indent=2) + "\n")
    print(f"\n==> Updated {results_path} with coverage results")
    if coverage["coverage_ratio"] is not None:
        print(f"==> Coverage ratio (self-hosted / frontier): {coverage['coverage_ratio']:.0%}")
    print("==> Next: python scripts/generate_test_plan_report.py")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
