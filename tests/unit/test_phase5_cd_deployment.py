"""Unit tests for Phase 5 Continuous Deployment, rollback, SSM dispatch, and workflow contracts."""

import fcntl
import json
import os
import re
import shutil
import stat
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

REPO_ROOT = Path(__file__).resolve().parents[2]
DEPLOY_SCRIPT = REPO_ROOT / "scripts" / "deploy" / "deploy.sh"
BOOTSTRAP_SCRIPT = REPO_ROOT / "scripts" / "deploy" / "bootstrap_ec2.sh"
SSM_DISPATCH_SCRIPT = REPO_ROOT / "scripts" / "deploy" / "aws_ssm_dispatch.sh"
SSM_DOC_PATH = REPO_ROOT / "scripts" / "deploy" / "aws" / "ssm-document-deploy-release.json"
IAM_POLICY_PATH = REPO_ROOT / "scripts" / "deploy" / "aws" / "iam-deploy-policy.json"
COMPOSE_DEPLOY_PATH = REPO_ROOT / "docker-compose.deploy.yml"

BASE_SHA = "2a232bef0274f9d18690ed29029774f00f1a7cd8"
BASE_APP_DIGEST = "sha256:3c041abfd5e481aea14d556dcbd98117392f9e3b5157ac83a3db5800fabde6cc"
BASE_LITELLM_DIGEST = "sha256:65d3883542d3f09249b9f92eaf800bec44be6abea3f67b57e8947b8d77de8658"

REL1_SHA = "1111111111111111111111111111111111111111"
REL1_APP_DIGEST = "sha256:aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"
REL1_LITELLM_DIGEST = "sha256:bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb"

REL2_SHA = "2222222222222222222222222222222222222222"
REL2_APP_DIGEST = "sha256:cccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccc"
REL2_LITELLM_DIGEST = "sha256:dddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddd"

EXPECTED_SERVICES = [
    "postgres",
    "redis",
    "qdrant",
    "litellm",
    "mock-erp",
    "document-mcp",
    "translation-mcp",
    "validation-erp-mcp",
    "rag-mcp",
    "reporting-audit-mcp",
    "translation-agent",
    "business-validation-agent",
    "reporting-agent",
    "agent-orchestrator",
    "streamlit-ui",
]

LINUX_SHELL_REQUIRED = pytest.mark.skipif(
    sys.platform == "win32" or shutil.which("flock") is None or shutil.which("bash") is None,
    reason="Linux bash + flock required to execute deployment shell scripts",
)


def _write_executable(path: Path, content: str) -> None:
    path.write_text(content, encoding="utf-8", newline="\n")
    path.chmod(path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


def _create_deploy_harness(tmp_path: Path) -> dict:
    """Create an isolated deployment harness with mocked docker, curl, and df."""
    deploy_dir = tmp_path / "deploy_dir"
    state_dir = tmp_path / "state_dir"
    trusted_dir = tmp_path / "trusted_etc"
    mock_bin = tmp_path / "mock_bin"
    mock_state = tmp_path / "mock_state"
    for d in (deploy_dir, state_dir, trusted_dir, mock_bin, mock_state):
        d.mkdir(parents=True, exist_ok=True)

    shutil.copy2(COMPOSE_DEPLOY_PATH, deploy_dir / "docker-compose.deploy.yml")

    env_file = deploy_dir / ".env"
    env_file.write_text(
        "\n".join(
            [
                "# Production secrets",
                "APP_IMAGE=ghcr.io/utkarsh-95-byte/ai-invoice-auditor-app",
                "LITELLM_IMAGE=ghcr.io/utkarsh-95-byte/ai-invoice-auditor-litellm",
                "IMAGE_TAG=latest",
                "ORCHESTRATOR_PORT=8000",
                "STREAMLIT_PORT=8501",
                "POSTGRES_PASSWORD=pg-test-secret-value-alpha",
                "LITELLM_MASTER_KEY=litellm-test-secret-value-beta",
                "API_AUTH_KEY=api-test-secret-value-gamma",
                "GEMINI_API_KEY=gemini-test-secret-value-delta",
            ]
        )
        + "\n",
        encoding="utf-8",
        newline="\n",
    )
    os.chmod(env_file, 0o600)

    deploy_conf = tmp_path / "deploy.conf"
    deploy_conf.write_text(
        "\n".join(
            [
                "COMPOSE_PROJECT_NAME=ai-invoice-auditor",
                f"DEPLOY_DIR={deploy_dir}",
                f"STATE_DIR={state_dir}",
                f"TRUSTED_COMPOSE_FILE={trusted_dir / 'docker-compose.deploy.yml'}",
                "MIN_FREE_DISK_MB=100",
                "PULL_TIMEOUT_SECONDS=10",
                "COMPOSE_UP_TIMEOUT_SECONDS=10",
                "HEALTH_TIMEOUT_SECONDS=2",
                "HEALTH_POLL_INTERVAL_SECONDS=0",
                "LOCK_WAIT_SECONDS=0",
                "SMOKE_TIMEOUT_SECONDS=2",
            ]
        )
        + "\n",
        encoding="utf-8",
        newline="\n",
    )

    docker_state_file = mock_state / "docker_state.json"
    docker_state_file.write_text(
        json.dumps(
            {
                "active_sha": BASE_SHA,
                "active_app_digest": BASE_APP_DIGEST,
                "active_litellm_digest": BASE_LITELLM_DIGEST,
                "unhealthy_shas": [],
                "rollback_unhealthy": False,
                "fail_pull_substr": "",
                "fail_up_shas": [],
                "compose_override": None,
                "images": {
                    f"ghcr.io/utkarsh-95-byte/ai-invoice-auditor-app@{BASE_APP_DIGEST}": {
                        "id": "sha256:img_app_base",
                        "rev": BASE_SHA,
                    },
                    f"ghcr.io/utkarsh-95-byte/ai-invoice-auditor-litellm@{BASE_LITELLM_DIGEST}": {
                        "id": "sha256:img_lit_base",
                        "rev": BASE_SHA,
                    },
                },
            }
        ),
        encoding="utf-8",
    )
    docker_log = mock_state / "docker_calls.log"
    curl_log = mock_state / "curl_calls.log"

    _write_executable(
        mock_bin / "docker",
        f"""#!/usr/bin/env python3
import json, os, shutil, sys
from pathlib import Path

STATE_FILE = Path({str(docker_state_file)!r})
LOG_FILE = Path({str(docker_log)!r})
DEFAULT_COMPOSE = Path({str(COMPOSE_DEPLOY_PATH)!r})
EXPECTED_SERVICES = {EXPECTED_SERVICES!r}

args = sys.argv[1:]
with LOG_FILE.open("a", encoding="utf-8") as fh:
    fh.write(" ".join(args) + "\\n")

state = json.loads(STATE_FILE.read_text(encoding="utf-8"))

def save_state():
    STATE_FILE.write_text(json.dumps(state), encoding="utf-8")

def parse_env_file(path):
    vals = {{}}
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        s = line.strip()
        if s and not s.startswith("#") and "=" in s:
            k, v = s.split("=", 1)
            vals[k.strip()] = v.strip()
    return vals

if not args:
    sys.exit(1)

cmd = args[0]

if cmd == "pull":
    ref = args[1]
    fail_sub = state.get("fail_pull_substr", "")
    if fail_sub and fail_sub in ref:
        sys.stderr.write(f"mock pull failure for {{ref}}\\n")
        sys.exit(1)
    # Register pulled image metadata
    rev_map = state.get("rev_by_digest", {{}})
    digest = ref.split("@", 1)[1] if "@" in ref else ""
    rev = rev_map.get(digest, state.get("next_pull_rev", ""))
    img_id = f"sha256:img_{{digest[7:19]}}"
    state["images"][ref] = {{"id": img_id, "rev": rev}}
    save_state()
    sys.exit(0)

if cmd == "create":
    ref = args[1]
    cid = "mock-cid-12345"
    (Path({str(mock_state)!r}) / f"cid_{{cid}}").write_text(ref, encoding="utf-8")
    print(cid)
    sys.exit(0)

if cmd == "cp":
    src, dest = args[1], args[2]
    if src.endswith(":/app/docker-compose.deploy.yml"):
        custom = state.get("compose_override")
        if custom and Path(custom).exists():
            shutil.copy2(custom, dest)
        else:
            shutil.copy2(DEFAULT_COMPOSE, dest)
        sys.exit(0)
    sys.exit(1)

if cmd == "rm":
    sys.exit(0)

if cmd == "inspect":
    fmt = ""
    target = args[-1]
    for i, a in enumerate(args):
        if a == "--format" and i + 1 < len(args):
            fmt = args[i + 1]
    if target not in EXPECTED_SERVICES:
        sys.exit(1)
    active_sha = state["active_sha"]
    if fmt == "{{{{.Image}}}}":
        if target == "litellm":
            ref = f"ghcr.io/utkarsh-95-byte/ai-invoice-auditor-litellm@{{state['active_litellm_digest']}}"
            print(state["images"].get(ref, {{}}).get("id", "sha256:img_lit_base"))
        else:
            ref = f"ghcr.io/utkarsh-95-byte/ai-invoice-auditor-app@{{state['active_app_digest']}}"
            print(state["images"].get(ref, {{}}).get("id", "sha256:img_app_base"))
        sys.exit(0)
    if "State.Running" in fmt:
        is_bad = active_sha in state.get("unhealthy_shas", []) or (
            state.get("rollback_unhealthy") and state.get("rollback_attempted")
        )
        if is_bad and target == "agent-orchestrator":
            print("true|unhealthy")
        else:
            print("true|healthy")
        sys.exit(0)

if cmd == "image":
    sub = args[1]
    if sub == "inspect":
        fmt = ""
        target = args[-1]
        for i, a in enumerate(args):
            if a == "--format" and i + 1 < len(args):
                fmt = args[i + 1]
        if "RepoDigests" in fmt:
            for ref, meta in state["images"].items():
                if meta["id"] == target or ref == target:
                    print(ref)
            sys.exit(0)
        if "org.opencontainers.image.revision" in fmt:
            for ref, meta in state["images"].items():
                if meta["id"] == target or ref == target:
                    print(meta.get("rev", ""))
            sys.exit(0)
        if "{{{{.Id}}}}" in fmt:
            if target in state["images"]:
                print(state["images"][target]["id"])
                sys.exit(0)
            sys.exit(1)
    if sub == "rm":
        target = args[-1]
        to_del = [k for k, v in state["images"].items() if v["id"] == target or k == target]
        for k in to_del:
            del state["images"][k]
        save_state()
        sys.exit(0)

if cmd == "images":
    for ref, meta in state["images"].items():
        repo = ref.split("@")[0]
        if len(args) > 1 and args[-1].startswith("ghcr.io/") and args[-1] != repo:
            continue
        print(f"{{repo}}:sha|{{meta['id']}}")
    sys.exit(0)

if cmd == "ps":
    sys.exit(0)

if cmd == "compose":
    if "down" in args and "-v" in args:
        sys.stderr.write("FORBIDDEN: docker compose down -v called!\\n")
        sys.exit(99)
    if "config" in args:
        sys.exit(0)
    if "up" in args:
        env_path = None
        for i, a in enumerate(args):
            if a == "--env-file" and i + 1 < len(args):
                env_path = args[i + 1]
        env_vals = parse_env_file(env_path)
        sha = env_vals.get("IMAGE_TAG", "")
        if sha in state.get("fail_up_shas", []):
            sys.stderr.write(f"mock compose up failed for {{sha}}\\n")
            sys.exit(1)
        if state.get("seen_failed_up") or state.get("seen_unhealthy"):
            state["rollback_attempted"] = True
        if sha in state.get("unhealthy_shas", []):
            state["seen_unhealthy"] = True
        state["active_sha"] = sha
        app_ref = env_vals.get("APP_IMAGE_REF", "")
        lit_ref = env_vals.get("LITELLM_IMAGE_REF", "")
        if "@" in app_ref:
            state["active_app_digest"] = app_ref.split("@", 1)[1]
        if "@" in lit_ref:
            state["active_litellm_digest"] = lit_ref.split("@", 1)[1]
        save_state()
        sys.exit(0)
    if "ps" in args:
        print("mock compose ps")
        sys.exit(0)

sys.exit(0)
""",
    )

    smoke_state_file = mock_state / "smoke_state.json"
    smoke_state_file.write_text(json.dumps({"fail_smoke": False}), encoding="utf-8")

    _write_executable(
        mock_bin / "curl",
        f"""#!/usr/bin/env python3
import json, sys
from pathlib import Path

SMOKE_FILE = Path({str(smoke_state_file)!r})
CURL_LOG = Path({str(curl_log)!r})
url = sys.argv[-1]
with CURL_LOG.open("a", encoding="utf-8") as fh:
    fh.write(url + "\\n")

if ":4000" in url:
    sys.stderr.write("FORBIDDEN: smoke test hit LiteLLM endpoint!\\n")
    sys.exit(98)

smoke = json.loads(SMOKE_FILE.read_text(encoding="utf-8"))
if smoke.get("fail_smoke"):
    sys.exit(22)

if url.endswith("/health"):
    print(json.dumps({{"status": "healthy", "postgres_connected": True}}))
elif url.endswith("/ready"):
    print(json.dumps({{"status": "ready"}}))
elif url.endswith("/_stcore/health"):
    print("ok")
sys.exit(0)
""",
    )

    return {
        "deploy_dir": deploy_dir,
        "state_dir": state_dir,
        "trusted_dir": trusted_dir,
        "mock_bin": mock_bin,
        "mock_state": mock_state,
        "env_file": env_file,
        "deploy_conf": deploy_conf,
        "docker_state_file": docker_state_file,
        "smoke_state_file": smoke_state_file,
        "docker_log": docker_log,
        "curl_log": curl_log,
    }


def _run_deploy(harness: dict, sha: str, app_d: str, lit_d: str, seq: int = 1, mode: str = "auto", extra_env=None):
    env = os.environ.copy()
    env["PATH"] = f"{harness['mock_bin']}:{env.get('PATH', '')}"
    env["DEPLOY_ALLOW_TEST_OVERRIDES"] = "1"
    env["DEPLOY_CONFIG_FILE"] = str(harness["deploy_conf"])
    if extra_env:
        env.update(extra_env)
    return subprocess.run(
        [
            "bash",
            str(DEPLOY_SCRIPT),
            "--release-sha",
            sha,
            "--app-digest",
            app_d,
            "--litellm-digest",
            lit_d,
            "--release-seq",
            str(seq),
            "--mode",
            mode,
        ],
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )


def _update_docker_state(harness: dict, **updates) -> None:
    data = json.loads(harness["docker_state_file"].read_text(encoding="utf-8"))
    data.update(updates)
    harness["docker_state_file"].write_text(json.dumps(data), encoding="utf-8")


# ---------------------------------------------------------------------------
# 1. Deployment Script Behavior Tests
# ---------------------------------------------------------------------------


@LINUX_SHELL_REQUIRED
def test_successful_deployment_and_first_baseline_capture(tmp_path):
    h = _create_deploy_harness(tmp_path)
    _update_docker_state(h, rev_by_digest={REL1_APP_DIGEST: REL1_SHA, REL1_LITELLM_DIGEST: REL1_SHA})

    res = _run_deploy(h, REL1_SHA, REL1_APP_DIGEST, REL1_LITELLM_DIGEST, seq=10)
    assert res.returncode == 0, f"stdout={res.stdout}\nstderr={res.stderr}"
    assert "DEPLOY_RESULT=SUCCEEDED" in res.stdout

    current = json.loads((h["state_dir"] / "current.json").read_text(encoding="utf-8"))
    previous = json.loads((h["state_dir"] / "previous.json").read_text(encoding="utf-8"))
    assert current["release_sha"] == REL1_SHA
    assert current["app_digest"] == REL1_APP_DIGEST
    assert current["litellm_digest"] == REL1_LITELLM_DIGEST
    assert current["release_seq"] == 10
    assert previous["release_sha"] == BASE_SHA
    assert previous["app_digest"] == BASE_APP_DIGEST
    assert previous["litellm_digest"] == BASE_LITELLM_DIGEST

    # Secret preservation & pinned image persistence
    env_text = h["env_file"].read_text(encoding="utf-8")
    assert "POSTGRES_PASSWORD=pg-test-secret-value-alpha" in env_text
    assert "LITELLM_MASTER_KEY=litellm-test-secret-value-beta" in env_text
    assert "API_AUTH_KEY=api-test-secret-value-gamma" in env_text
    assert "GEMINI_API_KEY=gemini-test-secret-value-delta" in env_text
    assert f"IMAGE_TAG={REL1_SHA}" in env_text
    assert f"APP_IMAGE_REF=ghcr.io/utkarsh-95-byte/ai-invoice-auditor-app@{REL1_APP_DIGEST}" in env_text
    assert f"LITELLM_IMAGE_REF=ghcr.io/utkarsh-95-byte/ai-invoice-auditor-litellm@{REL1_LITELLM_DIGEST}" in env_text
    assert stat.S_IMODE(h["env_file"].stat().st_mode) == 0o600

    # Secrets never printed
    for secret in ("pg-test-secret-value-alpha", "litellm-test-secret-value-beta", "api-test-secret-value-gamma"):
        assert secret not in res.stdout
        assert secret not in res.stderr

    # Persistent volume safety & zero LLM smoke checks
    docker_calls = h["docker_log"].read_text(encoding="utf-8")
    assert "down -v" not in docker_calls
    assert "volume prune" not in docker_calls
    assert "pull postgres" not in docker_calls
    assert "pull redis" not in docker_calls
    assert "pull qdrant" not in docker_calls
    curl_calls = h["curl_log"].read_text(encoding="utf-8")
    assert "http://127.0.0.1:8000/health" in curl_calls
    assert "http://127.0.0.1:8000/ready" in curl_calls
    assert "http://127.0.0.1:8501/_stcore/health" in curl_calls


@LINUX_SHELL_REQUIRED
def test_failed_image_pull_aborts_before_mutating_stack(tmp_path):
    h = _create_deploy_harness(tmp_path)
    original_env = h["env_file"].read_text(encoding="utf-8")
    _update_docker_state(h, fail_pull_substr=REL1_APP_DIGEST)

    res = _run_deploy(h, REL1_SHA, REL1_APP_DIGEST, REL1_LITELLM_DIGEST, seq=10)
    assert res.returncode == 7
    assert "DEPLOY_RESULT=PULL_FAILED" in res.stdout
    assert h["env_file"].read_text(encoding="utf-8") == original_env
    docker_calls = h["docker_log"].read_text(encoding="utf-8")
    assert "compose " not in docker_calls or " up " not in docker_calls


@LINUX_SHELL_REQUIRED
def test_failed_health_check_triggers_successful_rollback(tmp_path):
    h = _create_deploy_harness(tmp_path)
    _update_docker_state(
        h,
        rev_by_digest={
            REL1_APP_DIGEST: REL1_SHA,
            REL1_LITELLM_DIGEST: REL1_SHA,
            REL2_APP_DIGEST: REL2_SHA,
            REL2_LITELLM_DIGEST: REL2_SHA,
        },
        unhealthy_shas=[REL2_SHA],
    )

    assert _run_deploy(h, REL1_SHA, REL1_APP_DIGEST, REL1_LITELLM_DIGEST, seq=10).returncode == 0
    res2 = _run_deploy(h, REL2_SHA, REL2_APP_DIGEST, REL2_LITELLM_DIGEST, seq=11)

    assert res2.returncode == 10
    assert "DEPLOY_RESULT=ROLLED_BACK" in res2.stdout

    # Restored to REL1
    current = json.loads((h["state_dir"] / "current.json").read_text(encoding="utf-8"))
    assert current["release_sha"] == REL1_SHA
    env_text = h["env_file"].read_text(encoding="utf-8")
    assert f"IMAGE_TAG={REL1_SHA}" in env_text
    assert f"APP_IMAGE_REF=ghcr.io/utkarsh-95-byte/ai-invoice-auditor-app@{REL1_APP_DIGEST}" in env_text
    assert "POSTGRES_PASSWORD=pg-test-secret-value-alpha" in env_text

    # Both current and previous images preserved
    dstate = json.loads(h["docker_state_file"].read_text(encoding="utf-8"))
    assert f"ghcr.io/utkarsh-95-byte/ai-invoice-auditor-app@{REL1_APP_DIGEST}" in dstate["images"]
    assert f"ghcr.io/utkarsh-95-byte/ai-invoice-auditor-app@{BASE_APP_DIGEST}" in dstate["images"]


@LINUX_SHELL_REQUIRED
def test_failed_smoke_test_triggers_rollback(tmp_path):
    h = _create_deploy_harness(tmp_path)
    _update_docker_state(
        h,
        rev_by_digest={
            REL1_APP_DIGEST: REL1_SHA,
            REL1_LITELLM_DIGEST: REL1_SHA,
            REL2_APP_DIGEST: REL2_SHA,
            REL2_LITELLM_DIGEST: REL2_SHA,
        },
    )
    assert _run_deploy(h, REL1_SHA, REL1_APP_DIGEST, REL1_LITELLM_DIGEST, seq=10).returncode == 0

    # Fail smoke test on REL2 deploy; mock curl recovers once rolled back to REL1
    _write_executable(
        h["mock_bin"] / "curl",
        f"""#!/usr/bin/env python3
import json, sys
from pathlib import Path

dstate = json.loads(Path({str(h["docker_state_file"])!r}).read_text(encoding="utf-8"))
url = sys.argv[-1]
if dstate["active_sha"] == {REL2_SHA!r}:
    sys.exit(22)
if url.endswith("/health"):
    print(json.dumps({{"status": "healthy", "postgres_connected": True}}))
elif url.endswith("/ready"):
    print(json.dumps({{"status": "ready"}}))
elif url.endswith("/_stcore/health"):
    print("ok")
sys.exit(0)
""",
    )
    res2 = _run_deploy(h, REL2_SHA, REL2_APP_DIGEST, REL2_LITELLM_DIGEST, seq=11)
    assert res2.returncode == 10
    assert "DEPLOY_RESULT=ROLLED_BACK" in res2.stdout


@LINUX_SHELL_REQUIRED
def test_failed_rollback_is_clearly_distinguished(tmp_path):
    h = _create_deploy_harness(tmp_path)
    _update_docker_state(
        h,
        rev_by_digest={
            REL1_APP_DIGEST: REL1_SHA,
            REL1_LITELLM_DIGEST: REL1_SHA,
            REL2_APP_DIGEST: REL2_SHA,
            REL2_LITELLM_DIGEST: REL2_SHA,
        },
        unhealthy_shas=[REL2_SHA],
        rollback_unhealthy=True,
    )

    assert _run_deploy(h, REL1_SHA, REL1_APP_DIGEST, REL1_LITELLM_DIGEST, seq=10).returncode == 0
    res2 = _run_deploy(h, REL2_SHA, REL2_APP_DIGEST, REL2_LITELLM_DIGEST, seq=11)
    assert res2.returncode == 20
    assert "DEPLOY_RESULT=ROLLBACK_FAILED" in res2.stdout


@LINUX_SHELL_REQUIRED
def test_duplicate_deployment_is_idempotent_noop(tmp_path):
    h = _create_deploy_harness(tmp_path)
    _update_docker_state(h, rev_by_digest={REL1_APP_DIGEST: REL1_SHA, REL1_LITELLM_DIGEST: REL1_SHA})

    assert _run_deploy(h, REL1_SHA, REL1_APP_DIGEST, REL1_LITELLM_DIGEST, seq=10).returncode == 0
    h["docker_log"].write_text("", encoding="utf-8")

    res_dup = _run_deploy(h, REL1_SHA, REL1_APP_DIGEST, REL1_LITELLM_DIGEST, seq=10)
    assert res_dup.returncode == 0
    assert "DEPLOY_RESULT=NOOP_ALREADY_DEPLOYED" in res_dup.stdout
    assert " up " not in h["docker_log"].read_text(encoding="utf-8")


@LINUX_SHELL_REQUIRED
def test_concurrent_deployment_blocked_by_flock(tmp_path):
    h = _create_deploy_harness(tmp_path)
    lock_path = h["state_dir"] / "deploy.lock"
    with lock_path.open("w", encoding="utf-8") as lock_fh:
        fcntl.flock(lock_fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        res = _run_deploy(h, REL1_SHA, REL1_APP_DIGEST, REL1_LITELLM_DIGEST, seq=10)
        assert res.returncode == 4
        assert "DEPLOY_RESULT=LOCK_CONTENTION" in res.stdout


@LINUX_SHELL_REQUIRED
def test_invalid_release_identifiers_rejected(tmp_path):
    h = _create_deploy_harness(tmp_path)
    bad_cases = [
        ("latest", REL1_APP_DIGEST, REL1_LITELLM_DIGEST, "auto"),
        ("2a232bef;rm -rf /", REL1_APP_DIGEST, REL1_LITELLM_DIGEST, "auto"),
        (REL1_SHA, "sha256:nothex", REL1_LITELLM_DIGEST, "auto"),
        (REL1_SHA, REL1_APP_DIGEST, "latest", "auto"),
        (REL1_SHA, REL1_APP_DIGEST, REL1_LITELLM_DIGEST, "force"),
    ]
    for sha, app_d, lit_d, mode in bad_cases:
        res = _run_deploy(h, sha, app_d, lit_d, seq=10, mode=mode)
        assert res.returncode == 2


@LINUX_SHELL_REQUIRED
def test_interrupted_deployment_recovers_baseline_and_converges(tmp_path):
    h = _create_deploy_harness(tmp_path)
    _update_docker_state(h, rev_by_digest={REL1_APP_DIGEST: REL1_SHA, REL1_LITELLM_DIGEST: REL1_SHA})
    # Simulate crashed mid-deploy state before current.json existed
    snap_dir = h["state_dir"] / "snapshots" / "baseline-3c041abf"
    snap_dir.mkdir(parents=True, exist_ok=True)
    shutil.copy2(COMPOSE_DEPLOY_PATH, snap_dir / "docker-compose.deploy.yml")
    (h["state_dir"] / "in_progress.json").write_text(
        json.dumps(
            {
                "started_at": "2026-12-07T00:00:00Z",
                "baseline": {
                    "release_sha": BASE_SHA,
                    "app_digest": BASE_APP_DIGEST,
                    "litellm_digest": BASE_LITELLM_DIGEST,
                    "release_seq": 0,
                    "deploy_mode": "baseline",
                    "snapshot_id": "baseline-3c041abf",
                    "compose_sha256": "abc",
                    "deployed_at": "2026-12-07T00:00:00Z",
                },
                "target": {
                    "release_sha": REL1_SHA,
                    "app_digest": REL1_APP_DIGEST,
                    "litellm_digest": REL1_LITELLM_DIGEST,
                    "release_seq": 10,
                    "deploy_mode": "auto",
                },
            }
        ),
        encoding="utf-8",
    )

    res = _run_deploy(h, REL1_SHA, REL1_APP_DIGEST, REL1_LITELLM_DIGEST, seq=10)
    assert res.returncode == 0
    assert "DEPLOY_RESULT=SUCCEEDED" in res.stdout
    assert not (h["state_dir"] / "in_progress.json").exists()


@LINUX_SHELL_REQUIRED
def test_stale_release_rejection_and_manual_override(tmp_path):
    h = _create_deploy_harness(tmp_path)
    _update_docker_state(
        h,
        rev_by_digest={
            REL1_APP_DIGEST: REL1_SHA,
            REL1_LITELLM_DIGEST: REL1_SHA,
            REL2_APP_DIGEST: REL2_SHA,
            REL2_LITELLM_DIGEST: REL2_SHA,
        },
    )

    assert _run_deploy(h, REL2_SHA, REL2_APP_DIGEST, REL2_LITELLM_DIGEST, seq=20).returncode == 0

    stale_auto = _run_deploy(h, REL1_SHA, REL1_APP_DIGEST, REL1_LITELLM_DIGEST, seq=19, mode="auto")
    assert stale_auto.returncode == 3
    assert "DEPLOY_RESULT=STALE_REJECTED" in stale_auto.stdout

    # Manual verified rollback to seq 19 is allowed
    manual_res = _run_deploy(h, REL1_SHA, REL1_APP_DIGEST, REL1_LITELLM_DIGEST, seq=19, mode="manual")
    assert manual_res.returncode == 0
    assert "DEPLOY_RESULT=SUCCEEDED" in manual_res.stdout


# ---------------------------------------------------------------------------
# 2. AWS SSM Dispatch Tests (Stopped EC2, SSM Unavailable, Eventual Consistency)
# ---------------------------------------------------------------------------


def _create_mock_aws(tmp_path: Path, scenario: dict) -> tuple[Path, Path, Path]:
    mock_bin = tmp_path / "aws_bin"
    mock_bin.mkdir(parents=True, exist_ok=True)
    state_file = tmp_path / "aws_state.json"
    calls_log = tmp_path / "aws_calls.log"
    state_file.write_text(json.dumps({**scenario, "get_inv_calls": 0}), encoding="utf-8")

    _write_executable(
        mock_bin / "aws",
        f"""#!/usr/bin/env python3
import json, sys
from pathlib import Path

STATE = Path({str(state_file)!r})
LOG = Path({str(calls_log)!r})
args = sys.argv[1:]
with LOG.open("a", encoding="utf-8") as fh:
    fh.write(" ".join(args) + "\\n")

s = json.loads(STATE.read_text(encoding="utf-8"))
svc, op = args[0], args[1]

if svc == "ec2" and op == "describe-instances":
    print(s["ec2_state"])
    sys.exit(0)
if svc == "ec2" and op in ("start-instances", "stop-instances", "terminate-instances"):
    sys.stderr.write("FORBIDDEN EC2 lifecycle mutation!\\n")
    sys.exit(99)
if svc == "ssm" and op == "describe-instance-information":
    print(s.get("ssm_ping", "None"))
    sys.exit(0)
if svc == "ssm" and op == "send-command":
    print("cmd-mock-001")
    sys.exit(0)
if svc == "ssm" and op == "get-command-invocation":
    s["get_inv_calls"] += 1
    STATE.write_text(json.dumps(s), encoding="utf-8")
    n = s["get_inv_calls"]
    if n == 1 and s.get("eventual_consistency"):
        sys.stderr.write("An error occurred (InvocationDoesNotExist) when calling the GetCommandInvocation operation\\n")
        sys.exit(254)
    if n <= 2 and s.get("in_progress_first"):
        print(json.dumps({{"Status": "InProgress"}}))
        sys.exit(0)
    print(json.dumps({{
        "Status": s.get("cmd_status", "Success"),
        "StandardOutputContent": s.get("cmd_stdout", "DEPLOY_RESULT=SUCCEEDED\\n"),
        "StandardErrorContent": s.get("cmd_stderr", ""),
    }}))
    sys.exit(0)
sys.exit(1)
""",
    )
    return mock_bin, state_file, calls_log


def _run_ssm_dispatch(tmp_path: Path, scenario: dict):
    mock_bin, _, calls_log = _create_mock_aws(tmp_path, scenario)
    summary_file = tmp_path / "summary.md"
    output_file = tmp_path / "outputs.txt"
    env = os.environ.copy()
    env["PATH"] = f"{mock_bin}:{env.get('PATH', '')}"
    env.update(
        {
            "EC2_INSTANCE_ID": "i-0123456789abcdef0",
            "RELEASE_SHA": REL1_SHA,
            "APP_DIGEST": REL1_APP_DIGEST,
            "LITELLM_DIGEST": REL1_LITELLM_DIGEST,
            "RELEASE_SEQ": "10",
            "DEPLOY_MODE": "auto",
            "EC2_PENDING_POLL_ATTEMPTS": "2",
            "EC2_PENDING_POLL_INTERVAL": "0",
            "SSM_READY_POLL_ATTEMPTS": "2",
            "SSM_READY_POLL_INTERVAL": "0",
            "SSM_EXEC_POLL_TIMEOUT": "10",
            "SSM_EXEC_POLL_INTERVAL": "0",
            "SSM_EVENTUAL_GRACE_SECONDS": "10",
            "GITHUB_STEP_SUMMARY": str(summary_file),
            "GITHUB_OUTPUT": str(output_file),
        }
    )
    res = subprocess.run(["bash", str(SSM_DISPATCH_SCRIPT)], env=env, capture_output=True, text=True, check=False)
    calls = calls_log.read_text(encoding="utf-8") if calls_log.exists() else ""
    summary = summary_file.read_text(encoding="utf-8") if summary_file.exists() else ""
    outputs = output_file.read_text(encoding="utf-8") if output_file.exists() else ""
    return res, calls, summary, outputs


@LINUX_SHELL_REQUIRED
@pytest.mark.parametrize("ec2_state", ["stopped", "stopping"])
def test_stopped_or_stopping_ec2_safely_skipped(tmp_path, ec2_state):
    res, calls, summary, outputs = _run_ssm_dispatch(tmp_path, {"ec2_state": ec2_state})
    assert res.returncode == 0
    assert f"status=skipped_ec2_{ec2_state}" in outputs
    assert "deployed=false" in outputs
    assert "Not deployed" in summary
    assert "send-command" not in calls
    assert "start-instances" not in calls


@LINUX_SHELL_REQUIRED
def test_ssm_unavailable_fails_without_send_command(tmp_path):
    res, calls, summary, outputs = _run_ssm_dispatch(tmp_path, {"ec2_state": "running", "ssm_ping": "ConnectionLost"})
    assert res.returncode == 1
    assert "status=ssm_unavailable" in outputs
    assert "SSM Agent Unavailable" in summary
    assert "send-command" not in calls


@LINUX_SHELL_REQUIRED
def test_ssm_dispatch_eventual_consistency_and_restricted_document(tmp_path):
    res, calls, summary, outputs = _run_ssm_dispatch(
        tmp_path,
        {
            "ec2_state": "running",
            "ssm_ping": "Online",
            "eventual_consistency": True,
            "in_progress_first": True,
            "cmd_status": "Success",
            "cmd_stdout": "DEPLOY_RESULT=SUCCEEDED\n",
        },
    )
    assert res.returncode == 0
    assert "deployed=true" in outputs
    assert "AIInvoiceAuditor-DeployRelease" in calls
    assert "AWS-RunShellScript" not in calls
    assert "EC2 Deployment Summary" in summary


# ---------------------------------------------------------------------------
# 3. Workflow, SSM Document, and IAM Policy Validation Tests (OS-Independent)
# ---------------------------------------------------------------------------


def test_workflows_pin_third_party_actions_and_least_privilege():
    sha_ref = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+(?:/[A-Za-z0-9_.-]+)?@[0-9a-f]{40}$")
    for wf_name in ("ci.yml", "cd-deploy.yml", "verify-aws-oidc.yml"):
        wf = yaml.safe_load((REPO_ROOT / ".github" / "workflows" / wf_name).read_text(encoding="utf-8"))
        assert isinstance(wf, dict)
        for job_id, job in wf.get("jobs", {}).items():
            uses = job.get("uses")
            if uses and not uses.startswith("./"):
                assert sha_ref.match(uses), f"{wf_name}:{job_id} uses unpinned action {uses}"
            for step in job.get("steps", []):
                step_uses = step.get("uses")
                if step_uses and not step_uses.startswith("./"):
                    assert sha_ref.match(step_uses), f"{wf_name}:{job_id} step uses unpinned {step_uses}"

    cd_text = (REPO_ROOT / ".github" / "workflows" / "cd-deploy.yml").read_text(encoding="utf-8")
    assert ":latest" not in cd_text
    assert "AWS-RunShellScript" not in cd_text

    ci_wf = yaml.safe_load((REPO_ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8"))
    assert "deploy" in ci_wf["jobs"]
    assert ci_wf["jobs"]["deploy"]["uses"] == "./.github/workflows/cd-deploy.yml"


def test_ssm_document_and_iam_policy_security_controls():
    ssm_doc = json.loads(SSM_DOC_PATH.read_text(encoding="utf-8"))
    assert ssm_doc["schemaVersion"] == "2.2"
    for name, param in ssm_doc["parameters"].items():
        assert param["interpolationType"] == "ENV_VAR", f"{name} must use ENV_VAR interpolation"
        assert "allowedPattern" in param, f"{name} must enforce allowedPattern"

    step = ssm_doc["mainSteps"][0]
    assert step["action"] == "aws:runShellScript"
    assert step["inputs"]["workingDirectory"] == "/opt/ai-invoice-auditor"
    cmd_joined = "\n".join(step["inputs"]["runCommand"])
    assert "{{" not in cmd_joined
    assert "/opt/ai-invoice-auditor/bin/deploy.sh" in cmd_joined

    iam_policy = json.loads(IAM_POLICY_PATH.read_text(encoding="utf-8"))
    policy_text = json.dumps(iam_policy)
    assert "AWS-RunShellScript" not in policy_text
    assert "AIInvoiceAuditor-DeployRelease" in policy_text
    for forbidden in ("ec2:StartInstances", "ec2:StopInstances", "ec2:TerminateInstances"):
        assert forbidden not in policy_text


def test_bootstrap_script_contains_hardening_primitives():
    text = BOOTSTRAP_SCRIPT.read_text(encoding="utf-8")
    assert 'OPT_ROOT="/opt/ai-invoice-auditor"' in text
    assert 'BIN_DIR="${OPT_ROOT}/bin"' in text
    assert 'TRUSTED_ETC_DIR="/etc/ai-invoice-auditor"' in text
    assert 'STATE_ROOT="/var/lib/ai-invoice-auditor"' in text
    assert 'STATE_DIR="${STATE_ROOT}/deploy"' in text
    assert "install -d -m 0755 -o root -g root" in text
    assert "install -m 0755 -o root -g root" in text
    assert "chmod 0600" in text


# ---------------------------------------------------------------------------
# 4. Release Provenance Verification Regression Tests
# ---------------------------------------------------------------------------


def _run_provenance(
    tmp_path: Path, event_name: str, jobs_payload: list[dict] | None = None, with_digests: bool = False
):
    PROVENANCE_SCRIPT = REPO_ROOT / "scripts" / "deploy" / "verify_release_provenance.sh"
    mock_bin = tmp_path / "prov_bin"
    mock_bin.mkdir(parents=True, exist_ok=True)
    gh_log = tmp_path / "gh_calls.log"
    out_file = tmp_path / "prov_outputs.txt"
    jobs_json = json.dumps({"jobs": jobs_payload or []})

    _write_executable(
        mock_bin / "git",
        """#!/usr/bin/env python3
import sys
args = sys.argv[1:]
if args[0] == "fetch":
    sys.exit(0)
if args[0] == "merge-base":
    sys.exit(0)
if args[0] == "rev-list":
    print("42")
    sys.exit(0)
sys.exit(0)
""",
    )
    _write_executable(
        mock_bin / "gh",
        f"""#!/usr/bin/env python3
import json, sys
from pathlib import Path
Path({str(gh_log)!r}).open("a", encoding="utf-8").write(" ".join(sys.argv[1:]) + "\\n")
endpoint = sys.argv[2]
if "/runs?" in endpoint:
    print("999001")
    sys.exit(0)
if "/jobs?" in endpoint:
    print({jobs_json!r})
    sys.exit(0)
sys.exit(1)
""",
    )
    _write_executable(
        mock_bin / "docker",
        f"""#!/usr/bin/env python3
import json, sys
args = sys.argv[1:]
if "--raw" in args:
    print("mock-manifest-bytes")
    sys.exit(0)
if "--format" in args:
    print(json.dumps({{"image": {{"config": {{"Labels": {{"org.opencontainers.image.revision": {REL1_SHA!r}}}}}}}}}))
    sys.exit(0)
sys.exit(0)
""",
    )
    _write_executable(
        mock_bin / "jq",
        f"""#!/usr/bin/env python3
print({REL1_SHA!r})
""",
    )

    env = os.environ.copy()
    env["PATH"] = f"{mock_bin}:{env.get('PATH', '')}"
    env.update(
        {
            "EVENT_NAME": event_name,
            "INPUT_SHA": REL1_SHA,
            "REPO": "utkarsh-95-byte/AI-invoice-auditor",
            "INPUT_APP_DIGEST": REL1_APP_DIGEST if with_digests else "",
            "INPUT_LITELLM_DIGEST": REL1_LITELLM_DIGEST if with_digests else "",
            "GITHUB_OUTPUT": str(out_file),
        }
    )
    res = subprocess.run(["bash", str(PROVENANCE_SCRIPT)], env=env, capture_output=True, text=True, check=False)
    outputs = out_file.read_text(encoding="utf-8") if out_file.exists() else ""
    calls = gh_log.read_text(encoding="utf-8") if gh_log.exists() else ""
    return res, outputs, calls


def _full_ci_jobs(deploy_conclusion: str = "failure") -> list[dict]:
    return [
        {"name": "Code Quality", "conclusion": "success"},
        {"name": "Unit Tests", "conclusion": "success"},
        {"name": "Integration Tests", "conclusion": "success"},
        {"name": "Dependency Security", "conclusion": "success"},
        {"name": "Secret Scanning", "conclusion": "success"},
        {"name": "Docker Build Validation (app, docker/app.Dockerfile)", "conclusion": "success"},
        {"name": "Docker Build Validation (litellm, docker/litellm.Dockerfile)", "conclusion": "success"},
        {"name": "Container Vulnerability Scanning (app, invoice-auditor-app:ci)", "conclusion": "success"},
        {"name": "Container Vulnerability Scanning (litellm, invoice-auditor-litellm:ci)", "conclusion": "success"},
        {"name": "Publish Images to GHCR", "conclusion": "success"},
        {"name": "Deploy Release to EC2", "conclusion": deploy_conclusion},
    ]


@LINUX_SHELL_REQUIRED
def test_provenance_auto_mode_with_inherited_push_event(tmp_path):
    res, outputs, calls = _run_provenance(tmp_path, event_name="push", with_digests=True)
    assert res.returncode == 0, res.stderr
    assert "deploy_mode=auto" in outputs
    assert f"app_digest={REL1_APP_DIGEST}" in outputs
    assert calls == ""


@LINUX_SHELL_REQUIRED
def test_provenance_manual_succeeds_even_if_prior_deploy_job_failed(tmp_path):
    res, outputs, calls = _run_provenance(
        tmp_path, event_name="workflow_dispatch", jobs_payload=_full_ci_jobs(deploy_conclusion="failure")
    )
    assert res.returncode == 0, res.stderr
    assert "deploy_mode=manual" in outputs
    assert f"head_sha={REL1_SHA}" in calls


@LINUX_SHELL_REQUIRED
def test_provenance_manual_rejects_failed_security_or_test_job(tmp_path):
    bad_jobs = _full_ci_jobs()
    bad_jobs[7]["conclusion"] = "failure"  # Container Vulnerability Scanning (app)
    res, _, _ = _run_provenance(tmp_path, event_name="workflow_dispatch", jobs_payload=bad_jobs)
    assert res.returncode == 1
    assert "Refusing unverified release" in res.stderr
