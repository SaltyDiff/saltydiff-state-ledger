"""Offline standalone qualification gate for State Ledger v0.1.

Run from a development checkout with pytest available:

    python -m state_ledger.qualify

Writes receipts under ``qualification/out/`` (gitignored). Exit 0 only on
complete PASS. pytest is a development dependency, not a runtime dependency of
the ledger library.
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import tempfile
import venv
import xml.etree.ElementTree as ET
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Sequence

SCHEMA_VERSION = "state-ledger-qualification-v1"

TEST_TREE = (
    "tests/unit",
    "tests/conformance",
    "tests/adapter",
    "tests/concurrency",
    "tests/durable",
)

DETERMINISM_ROUNDS = 2

# Sealed §19 categories + clarified requirements. Each entry lists relative
# paths that must exist for the category to count as covered.
COVERAGE_MATRIX: tuple[tuple[str, tuple[str, ...]], ...] = (
    (
        "canonicalization_and_timestamp_rejection",
        (
            "tests/conformance/test_canonical_vectors.py",
            "tests/unit/test_canonical.py",
            "tests/unit/test_validate.py",
        ),
    ),
    (
        "payload_event_acceptance_digest_stability",
        (
            "tests/conformance/test_identity_digest_vectors.py",
            "tests/unit/test_digest.py",
        ),
    ),
    ("native_root_append", ("tests/adapter/test_append.py",)),
    ("native_child_append", ("tests/adapter/test_append.py",)),
    ("branch", ("tests/adapter/test_append.py", "tests/adapter/test_replay.py")),
    ("multi_parent_join", ("tests/adapter/test_append.py", "tests/adapter/test_replay.py")),
    ("exact_duplicate", ("tests/adapter/test_idempotency.py",)),
    ("identity_conflict", ("tests/adapter/test_idempotency.py",)),
    (
        "imported_root_versus_lineage_gap",
        ("tests/adapter/test_append.py", "tests/unit/test_validate.py"),
    ),
    (
        "parent_missing_self_duplicate_cross_stream_cross_ledger",
        (
            "tests/adapter/test_parents.py",
            "tests/unit/test_validate.py",
            "tests/unit/test_digest.py",
        ),
    ),
    ("native_lineage_gap_true_rejection", ("tests/unit/test_validate.py",)),
    (
        "limits",
        (
            "tests/conformance/test_canonical_vectors.py",
            "tests/unit/test_validate.py",
            "tests/unit/test_digest.py",
        ),
    ),
    ("acceptance_replay_determinism", ("tests/adapter/test_replay.py",)),
    (
        "causal_replay_tips_children",
        ("tests/adapter/test_replay.py", "tests/adapter/test_query.py"),
    ),
    ("subject_mismatch", ("tests/adapter/test_append.py",)),
    (
        "mutation_forbidden_or_absent_with_immutability",
        (
            "tests/unit/test_public_api_surface.py",
            "tests/adapter/test_query.py",
            "tests/adapter/test_replay.py",
        ),
    ),
    (
        "concurrent_same_id_append",
        (
            "tests/concurrency/test_memory_concurrent_append.py",
            "tests/concurrency/test_sqlite_concurrent_append.py",
        ),
    ),
    ("crash_atomicity", ("tests/durable/test_sqlite_atomicity.py",)),
    ("compound_ledger_stream_isolation", ("tests/adapter/test_compound_address.py",)),
    ("unknown_field_rejection", ("tests/unit/test_validate.py",)),
    ("impossible_timestamps", ("tests/unit/test_validate.py",)),
    ("canonical_parent_sorting", ("tests/unit/test_digest.py",)),
    ("numeric_sequence_ordering", ("tests/adapter/test_replay.py",)),
    ("ancestor_replay", ("tests/adapter/test_replay.py",)),
    ("sqlite_restart_persistence", ("tests/durable/test_sqlite_persistence.py",)),
    ("corruption_fail_closed", ("tests/durable/test_sqlite_schema.py",)),
    (
        "root_contract_authority",
        ("CONTRACT.md", "tests/unit/test_contract_authority.py"),
    ),
    (
        "public_facade_api",
        (
            "tests/unit/test_public_api_surface.py",
            "tests/unit/test_contract_authority.py",
        ),
    ),
    ("creation_conflicts", ("tests/adapter/test_create.py",)),
    (
        "unsupported_replay_mode",
        ("tests/adapter/test_replay.py",),
    ),
    (
        "missing_ancestors_target",
        ("tests/adapter/test_replay.py",),
    ),
    (
        "public_version_0_1_0",
        ("tests/unit/test_contract_authority.py", "pyproject.toml"),
    ),
    (
        "internal_modules_non_contractual",
        ("CONTRACT.md", "tests/unit/test_contract_authority.py"),
    ),
    ("clean_package_import", ()),  # exercised by this gate's install phase
)


@dataclass
class TestCounts:
    exit_code: int
    passed: int = 0
    failed: int = 0
    skipped: int = 0
    errors: int = 0


@dataclass
class QualState:
    repo_root: Path
    out_dir: Path
    repository_head: str
    status: str = "FAIL"
    test_command: list[str] = field(default_factory=list)
    test_result: dict[str, Any] = field(default_factory=dict)
    determinism_rounds: list[dict[str, Any]] = field(default_factory=list)
    package_install: dict[str, Any] = field(default_factory=dict)
    contract_coverage: dict[str, Any] = field(default_factory=dict)
    errors: list[str] = field(default_factory=list)


def _repo_root() -> Path:
    here = Path(__file__).resolve()
    for parent in here.parents:
        pyproject = parent / "pyproject.toml"
        if not pyproject.is_file():
            continue
        text = pyproject.read_text(encoding="utf-8")
        if 'name = "state-ledger"' in text:
            return parent
    raise RuntimeError("unable to resolve state-ledger repository root")


def _git_head(repo_root: Path) -> str:
    try:
        out = subprocess.check_output(
            ["git", "rev-parse", "HEAD"],
            cwd=repo_root,
            text=True,
            stderr=subprocess.DEVNULL,
        )
        return out.strip()
    except (subprocess.CalledProcessError, FileNotFoundError):
        return "UNKNOWN"


def _parse_junit(path: Path) -> TestCounts:
    if not path.is_file():
        return TestCounts(exit_code=1)
    root = ET.parse(path).getroot()
    # pytest may emit <testsuites> or a single <testsuite>
    suites = list(root.iter("testsuite"))
    if not suites and root.tag == "testsuite":
        suites = [root]
    passed = failed = skipped = errors = 0
    for suite in suites:
        tests = int(suite.attrib.get("tests", "0"))
        f = int(suite.attrib.get("failures", "0"))
        e = int(suite.attrib.get("errors", "0"))
        s = int(suite.attrib.get("skipped", "0"))
        failed += f
        errors += e
        skipped += s
        passed += max(0, tests - f - e - s)
    return TestCounts(
        exit_code=0 if failed == 0 and errors == 0 else 1,
        passed=passed,
        failed=failed + errors,
        skipped=skipped,
        errors=errors,
    )


def _run_pytest(
    repo_root: Path,
    targets: Sequence[str],
    junit_path: Path,
    *,
    quiet: bool = True,
) -> tuple[int, TestCounts, list[str]]:
    cmd = [
        sys.executable,
        "-m",
        "pytest",
        "-q" if quiet else "-v",
        "--tb=line",
        f"--junitxml={junit_path}",
        *targets,
    ]
    env = os.environ.copy()
    # Offline: do not allow accidental network-backed plugins to fetch.
    env.setdefault("PIP_NO_INDEX", "1")
    env.setdefault("NO_PROXY", "*")
    env.setdefault("no_proxy", "*")
    proc = subprocess.run(
        cmd,
        cwd=repo_root,
        env=env,
        text=True,
        capture_output=True,
    )
    counts = _parse_junit(junit_path)
    counts.exit_code = proc.returncode
    # Prefer live exit code; junit may still be useful when pytest crashes early.
    if proc.returncode != 0 and counts.failed == 0 and counts.errors == 0:
        # Fallback: parse summary line if junit incomplete.
        blob = (proc.stdout or "") + "\n" + (proc.stderr or "")
        m = re.search(
            r"(\d+) passed(?:, (\d+) skipped)?(?:, (\d+) failed)?",
            blob,
        )
        if m:
            counts.passed = int(m.group(1))
            counts.skipped = int(m.group(2) or "0")
            counts.failed = int(m.group(3) or "0")
        if "ERROR" in blob or "error" in blob.lower():
            if counts.failed == 0:
                counts.failed = 1
    lines = []
    if proc.stdout:
        lines.extend(proc.stdout.splitlines())
    if proc.stderr:
        lines.extend(proc.stderr.splitlines())
    return proc.returncode, counts, lines


def _audit_coverage(repo_root: Path) -> dict[str, Any]:
    uncovered: list[str] = []
    covered = 0
    for name, paths in COVERAGE_MATRIX:
        if name == "clean_package_import":
            # Covered by the install phase of this gate; counted covered when
            # the gate reaches that phase successfully. Mark as structurally
            # present here; install failure fails the overall gate separately.
            covered += 1
            continue
        missing = [p for p in paths if not (repo_root / p).is_file()]
        if missing or not paths:
            uncovered.append(name)
        else:
            covered += 1
    total = len(COVERAGE_MATRIX)
    status = "PASS" if not uncovered and covered == total else "FAIL"
    return {
        "status": status,
        "categories_total": total,
        "categories_covered": covered,
        "uncovered": uncovered,
    }


def _build_candidate_snippet() -> str:
    # Executed inside the isolated venv — public APIs only.
    return r"""
import tempfile
from pathlib import Path

import state_ledger
from state_ledger import (
    ENVELOPE_SCHEMA_V1,
    MemoryStorage,
    ReplayMode,
    SqliteStorage,
    StateLedger,
    compute_event_digest,
    compute_event_id,
    compute_payload_digest,
)

assert state_ledger.__version__ == EXPECTED_VERSION, state_ledger.__version__

def build_root():
    payload = {"smoke": True}
    pd = compute_payload_digest(payload)
    eid = compute_event_id(
        attempt_id="att:smoke",
        classification="observed",
        ledger_id="led:smoke",
        lineage_gap=False,
        operation="smoke.root",
        parents=[],
        payload_digest=pd,
        recording_mode="native",
        stream_id="str:smoke",
    )
    ed = compute_event_digest(
        actor_id="act:smoke",
        attempt_id="att:smoke",
        classification="observed",
        correlation=None,
        event_id=eid,
        ledger_id="led:smoke",
        lineage_gap=False,
        metadata={},
        occurred_at="2026-08-02T12:00:00.000Z",
        operation="smoke.root",
        parents=[],
        payload=payload,
        payload_digest=pd,
        recording_mode="native",
        stream_id="str:smoke",
        subject_id="sub:smoke",
    )
    return {
        "envelope_schema": ENVELOPE_SCHEMA_V1,
        "ledger_id": "led:smoke",
        "stream_id": "str:smoke",
        "event_id": eid,
        "event_digest": ed,
        "parents": [],
        "classification": "observed",
        "recording_mode": "native",
        "lineage_gap": False,
        "operation": "smoke.root",
        "attempt_id": "att:smoke",
        "actor_id": "act:smoke",
        "subject_id": "sub:smoke",
        "occurred_at": "2026-08-02T12:00:00.000Z",
        "correlation": None,
        "payload": payload,
        "payload_digest": pd,
        "metadata": {},
    }

# Memory smoke
mem = StateLedger(MemoryStorage())
clock = lambda: "2026-08-02T12:00:00.000Z"
mem.create_ledger("led:smoke", [ENVELOPE_SCHEMA_V1], clock=clock)
mem.create_stream("led:smoke", "str:smoke", "sub:smoke", clock=clock)
cand = build_root()
r = mem.append(cand, clock=clock)
assert r.status == "accepted"
got = mem.get_event("led:smoke", "str:smoke", cand["event_id"])
assert got is not None
assert got.event_id == cand["event_id"]
replayed = mem.replay("led:smoke", "str:smoke", ReplayMode.ACCEPTANCE)
assert len(replayed) == 1
assert replayed[0].event_id == cand["event_id"]
print("MEMORY_SMOKE=PASS")

# SQLite reopen smoke
with tempfile.TemporaryDirectory() as td:
    db = Path(td) / "smoke.db"
    store = SqliteStorage(db)
    sql = StateLedger(store)
    sql.create_ledger("led:smoke", [ENVELOPE_SCHEMA_V1], clock=clock)
    sql.create_stream("led:smoke", "str:smoke", "sub:smoke", clock=clock)
    cand2 = build_root()
    r2 = sql.append(cand2, clock=clock)
    assert r2.status == "accepted"
    store.close()
    store2 = SqliteStorage(db)
    sql2 = StateLedger(store2)
    got2 = sql2.get_event("led:smoke", "str:smoke", cand2["event_id"])
    assert got2 is not None
    replayed2 = sql2.replay("led:smoke", "str:smoke", ReplayMode.ACCEPTANCE)
    assert len(replayed2) == 1
    assert replayed2[0].event_id == cand2["event_id"]
    store2.close()
print("SQLITE_REOPEN_SMOKE=PASS")
print("VERSION=" + state_ledger.__version__)
"""


def _project_version(repo_root: Path) -> str:
    pyproject = (repo_root / "pyproject.toml").read_text(encoding="utf-8")
    m = re.search(r'^version\s*=\s*"([^"]+)"', pyproject, re.M)
    if not m:
        raise RuntimeError("version not found in pyproject.toml")
    return m.group(1)


def _build_pure_wheel(repo_root: Path, wheels_dir: Path, version: str) -> Path:
    """Build a PEP 427 pure-Python wheel with stdlib only (offline).

    Avoids requiring the optional ``wheel`` package or network access for
    build backends. Only packages the ``state_ledger`` import root from ``src/``.
    """
    wheels_dir.mkdir(parents=True, exist_ok=True)
    # Wheel filename uses normalized name; version keeps PEP 440 form.
    wheel_name = f"state_ledger-{version}-py3-none-any.whl"
    wheel_path = wheels_dir / wheel_name
    dist_info = f"state_ledger-{version}.dist-info"
    src_root = repo_root / "src" / "state_ledger"
    if not src_root.is_dir():
        raise RuntimeError(f"missing package tree: {src_root}")

    records: list[tuple[str, str, int]] = []

    def _add_file(zf: zipfile.ZipFile, arcname: str, data: bytes) -> None:
        digest = hashlib.sha256(data).digest()
        b64 = base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")
        records.append((arcname, f"sha256={b64}", len(data)))
        zf.writestr(arcname, data)

    with zipfile.ZipFile(wheel_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for path in sorted(src_root.rglob("*")):
            if not path.is_file():
                continue
            if "__pycache__" in path.parts or path.suffix in {".pyc", ".pyo"}:
                continue
            rel = path.relative_to(src_root.parent).as_posix()
            _add_file(zf, rel, path.read_bytes())

        metadata = "\n".join(
            [
                "Metadata-Version: 2.1",
                "Name: state-ledger",
                f"Version: {version}",
                "Summary: Deterministic append-only State Ledger primitive (v0.1 foundation)",
                "License: Apache-2.0",
                "Requires-Python: >=3.12",
                "",
            ]
        ).encode("utf-8")
        wheel_meta = "\n".join(
            [
                "Wheel-Version: 1.0",
                "Generator: state_ledger.qualify",
                "Root-Is-Purelib: true",
                "Tag: py3-none-any",
                "",
            ]
        ).encode("utf-8")
        top_level = b"state_ledger\n"
        _add_file(zf, f"{dist_info}/METADATA", metadata)
        _add_file(zf, f"{dist_info}/WHEEL", wheel_meta)
        _add_file(zf, f"{dist_info}/top_level.txt", top_level)

        # RECORD last; hash of RECORD itself is left empty per PEP 427.
        record_lines = [
            f"{name},{digest},{size}" for name, digest, size in records
        ]
        record_lines.append(f"{dist_info}/RECORD,,")
        zf.writestr(
            f"{dist_info}/RECORD",
            ("\n".join(record_lines) + "\n").encode("utf-8"),
        )

    return wheel_path


def _run_package_install(repo_root: Path, work: Path) -> dict[str, Any]:
    result: dict[str, Any] = {
        "status": "FAIL",
        "version": None,
        "memory_smoke": "FAIL",
        "sqlite_reopen_smoke": "FAIL",
    }
    try:
        expected_version = _project_version(repo_root)
    except RuntimeError as exc:
        result["error"] = str(exc)
        return result

    wheels = work / "wheels"
    venv_dir = work / "venv"
    env = os.environ.copy()
    env["PIP_NO_INDEX"] = "1"
    env["PIP_DISABLE_PIP_VERSION_CHECK"] = "1"
    env["NO_PROXY"] = "*"
    env["no_proxy"] = "*"
    # Strip PYTHONPATH so the install probe cannot see the repo src tree.
    env.pop("PYTHONPATH", None)

    try:
        wheel_path = _build_pure_wheel(repo_root, wheels, expected_version)
    except Exception as exc:  # noqa: BLE001
        result["error"] = f"wheel build failed: {exc}"
        return result

    builder = venv.EnvBuilder(with_pip=True, clear=True, system_site_packages=False)
    builder.create(venv_dir)
    if os.name == "nt":
        vpy = venv_dir / "Scripts" / "python.exe"
        vpip = venv_dir / "Scripts" / "pip.exe"
    else:
        vpy = venv_dir / "bin" / "python"
        vpip = venv_dir / "bin" / "pip"

    install = subprocess.run(
        [
            str(vpip),
            "install",
            "--no-index",
            f"--find-links={wheels}",
            "--no-deps",
            str(wheel_path),
        ],
        env=env,
        text=True,
        capture_output=True,
    )
    if install.returncode != 0:
        result["error"] = "pip install failed"
        result["stderr"] = (install.stderr or "")[-2000:]
        return result

    # Prove isolation: importlib should not resolve from repo src.
    probe = subprocess.run(
        [
            str(vpy),
            "-c",
            "import state_ledger, pathlib; p=pathlib.Path(state_ledger.__file__).resolve(); "
            "print(p); "
            f"import sys; assert not str(p).startswith({str(repo_root / 'src')!r}), p",
        ],
        env=env,
        text=True,
        capture_output=True,
    )
    if probe.returncode != 0:
        result["error"] = "import isolation failed"
        result["stderr"] = ((probe.stdout or "") + (probe.stderr or ""))[-2000:]
        return result

    smoke_path = work / "smoke.py"
    smoke_path.write_text(
        "EXPECTED_VERSION = %r\n" % expected_version + _build_candidate_snippet(),
        encoding="utf-8",
    )
    smoke = subprocess.run(
        [str(vpy), str(smoke_path)],
        env=env,
        text=True,
        capture_output=True,
        cwd=work,  # not the repo root
    )
    out = (smoke.stdout or "") + "\n" + (smoke.stderr or "")
    if smoke.returncode != 0:
        result["error"] = "smoke tests failed"
        result["stderr"] = out[-2000:]
        return result

    vm = re.search(r"^VERSION=(.+)$", out, re.M)
    result["version"] = vm.group(1).strip() if vm else None
    result["memory_smoke"] = (
        "PASS" if "MEMORY_SMOKE=PASS" in out else "FAIL"
    )
    result["sqlite_reopen_smoke"] = (
        "PASS" if "SQLITE_REOPEN_SMOKE=PASS" in out else "FAIL"
    )
    if (
        result["version"] == expected_version
        and result["memory_smoke"] == "PASS"
        and result["sqlite_reopen_smoke"] == "PASS"
    ):
        result["status"] = "PASS"
    return result


def _emit_receipts(state: QualState) -> int:
    """Write receipts and print summary. Return process exit code."""
    _write_receipts(state)
    summary_path = state.out_dir / "qual-summary.txt"
    if summary_path.is_file():
        print(summary_path.read_text(encoding="utf-8"), end="")
    print(f"receipts: {state.out_dir / 'qual-result.json'}")
    print(f"          {state.out_dir / 'qual-summary.txt'}")
    return 0 if state.status == "PASS" else 1


def _write_receipts(state: QualState) -> None:
    state.out_dir.mkdir(parents=True, exist_ok=True)
    pi = state.package_install or {}
    payload = {
        "schema_version": SCHEMA_VERSION,
        "status": state.status,
        "repository_head": state.repository_head,
        "python_version": platform.python_version(),
        "platform": platform.platform(),
        "test_command": state.test_command,
        "test_result": state.test_result,
        "determinism_rounds": state.determinism_rounds,
        "package_install": {
            "status": pi.get("status", "FAIL"),
            "version": pi.get("version"),
            "memory_smoke": pi.get("memory_smoke", "FAIL"),
            "sqlite_reopen_smoke": pi.get("sqlite_reopen_smoke", "FAIL"),
        },
        "contract_coverage": state.contract_coverage,
        # observational only — excluded from deterministic content comparisons
        "observational": {
            "note": "fields below are observational and not used for content equality",
            "errors": state.errors,
        },
    }

    result_path = state.out_dir / "qual-result.json"
    result_path.write_text(
        json.dumps(payload, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )

    tr = state.test_result or {}
    det_status = (
        "PASS"
        if state.determinism_rounds
        and all(r.get("status") == "PASS" for r in state.determinism_rounds)
        else "FAIL"
    )
    summary = "\n".join(
        [
            f"status: {state.status}",
            f"commit: {state.repository_head}",
            f"python: {platform.python_version()}",
            f"platform: {platform.platform()}",
            f"tests: passed={tr.get('passed', 0)} failed={tr.get('failed', 0)} "
            f"skipped={tr.get('skipped', 0)} exit={tr.get('exit_code', 1)}",
            f"determinism_repeats: {det_status}",
            f"package_install: {payload['package_install']['status']}",
            f"contract_coverage: {state.contract_coverage.get('status', 'FAIL')}",
            "",
        ]
    )
    (state.out_dir / "qual-summary.txt").write_text(summary, encoding="utf-8")
    # Convenience copies at repo root are gitignored if named qual-result.json
    # Prefer ignored out dir as canonical; also symlink-style copy for discoverability.
    (state.out_dir / "README.txt").write_text(
        "Canonical qualification receipts for local runs. Do not commit.\n",
        encoding="utf-8",
    )


def run_qualification() -> int:
    repo_root = _repo_root()
    out_dir = repo_root / "qualification" / "out"
    state = QualState(
        repo_root=repo_root,
        out_dir=out_dir,
        repository_head=_git_head(repo_root),
    )

    # Phase: coverage audit (static)
    state.contract_coverage = _audit_coverage(repo_root)
    if state.contract_coverage["status"] != "PASS":
        state.errors.append(
            "contract coverage incomplete: "
            + ", ".join(state.contract_coverage.get("uncovered") or [])
        )
        return _emit_receipts(state)

    # Verify pytest available as a development tool (not a runtime dep claim).
    try:
        import pytest  # noqa: F401
    except ImportError:
        state.errors.append("pytest is required to run qualification (install [dev])")
        return _emit_receipts(state)

    # Full test tree
    state.test_command = [
        sys.executable,
        "-m",
        "pytest",
        "-q",
        *TEST_TREE,
    ]
    junit_full = out_dir / "junit-full.xml"
    out_dir.mkdir(parents=True, exist_ok=True)
    code, counts, _lines = _run_pytest(repo_root, TEST_TREE, junit_full)
    state.test_result = {
        "exit_code": code,
        "passed": counts.passed,
        "failed": counts.failed,
        "skipped": counts.skipped,
    }
    if code != 0 or counts.failed > 0:
        state.errors.append("full test tree failed")
        return _emit_receipts(state)

    # Determinism rounds
    for name, targets in (
        ("canonical_golden_vectors", ("tests/conformance/test_canonical_vectors.py",)),
        (
            "identity_digest_golden_vectors",
            ("tests/conformance/test_identity_digest_vectors.py",),
        ),
        (
            "replay_determinism",
            (
                "tests/adapter/test_replay.py::test_replay_determinism_and_immutability",
                "tests/adapter/test_replay.py::test_acceptance_numeric_order_not_lexicographic",
                "tests/adapter/test_replay.py::test_linear_chain_acceptance_and_causal",
                "tests/unit/test_digest.py::test_payload_digest_deterministic",
                "tests/unit/test_digest.py::test_acceptance_digest_pure",
            ),
        ),
    ):
        round_status = "PASS"
        last_counts: TestCounts | None = None
        for i in range(1, DETERMINISM_ROUNDS + 1):
            junit = out_dir / f"junit-det-{name}-r{i}.xml"
            rc, c, _ = _run_pytest(repo_root, targets, junit)
            if rc != 0 or c.failed > 0:
                round_status = "FAIL"
                state.errors.append(f"determinism {name} round {i} failed")
                break
            if last_counts is not None:
                if (
                    c.passed != last_counts.passed
                    or c.failed != last_counts.failed
                    or c.skipped != last_counts.skipped
                ):
                    round_status = "FAIL"
                    state.errors.append(
                        f"determinism {name} count mismatch across rounds"
                    )
                    break
            last_counts = c
        state.determinism_rounds.append(
            {
                "name": name,
                "rounds": DETERMINISM_ROUNDS,
                "status": round_status,
                "targets": list(targets),
            }
        )

    if any(r["status"] != "PASS" for r in state.determinism_rounds):
        return _emit_receipts(state)

    # Clean install + smokes
    work = Path(tempfile.mkdtemp(prefix="state-ledger-qual-"))
    try:
        state.package_install = _run_package_install(repo_root, work)
    finally:
        shutil.rmtree(work, ignore_errors=True)

    if state.package_install.get("status") != "PASS":
        state.errors.append(
            "package install/smoke failed: "
            + str(state.package_install.get("error", "unknown"))
        )
        return _emit_receipts(state)

    # Complete PASS only when every phase succeeded.
    state.status = "PASS"
    return _emit_receipts(state)


def main(argv: Sequence[str] | None = None) -> int:
    del argv  # no flags in v0.1
    try:
        return run_qualification()
    except Exception as exc:  # noqa: BLE001 — gate must emit FAIL receipt
        try:
            repo_root = _repo_root()
        except Exception:
            repo_root = Path.cwd()
        state = QualState(
            repo_root=repo_root,
            out_dir=repo_root / "qualification" / "out",
            repository_head=_git_head(repo_root),
            errors=[f"qualification crashed: {exc}"],
            contract_coverage={
                "status": "FAIL",
                "categories_total": len(COVERAGE_MATRIX),
                "categories_covered": 0,
                "uncovered": ["<crashed before audit>"],
            },
            test_result={"exit_code": 1, "passed": 0, "failed": 0, "skipped": 0},
            package_install={
                "status": "FAIL",
                "version": None,
                "memory_smoke": "FAIL",
                "sqlite_reopen_smoke": "FAIL",
            },
        )
        try:
            return _emit_receipts(state)
        except Exception:
            print(f"FAIL: {exc}", file=sys.stderr)
            return 1


if __name__ == "__main__":
    raise SystemExit(main())
