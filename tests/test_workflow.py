"""The workflow contract: no cron, chain via a separate listener file.

Regression guards for two real defects:
1. GitHub rejects a workflow whose `on.workflow_run.workflows`
   contains its own name ("Workflow 'Bot Runner' cannot listen to
   itself") and marks the WHOLE file invalid — every event, including
   manual dispatch, then dies with "startup_failure / workflow file
   issue". The chain therefore lives in two files: bot-runner.yml
   (the bot) and bot-chain.yml (the listener).
2. A run started by a GITHUB_TOKEN dispatch never fires workflow_run
   listeners afterwards (recursion guard), so Bot Chain must dispatch
   with the CHAIN_TOKEN PAT secret — otherwise the chain dies after
   one hop.

The YAML key `on:` parses as boolean True in PyYAML — normalize it.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import yaml

WORKFLOW_PATH = (
    Path(__file__).resolve().parents[1] / ".github" / "workflows" / "bot-runner.yml"
)
CHAIN_PATH = (
    Path(__file__).resolve().parents[1] / ".github" / "workflows" / "bot-chain.yml"
)


def _load(path: Path) -> dict[str, Any]:
    data = yaml.safe_load(path.read_text())
    assert isinstance(data, dict)
    return data


def _triggers(wf: dict[str, Any]) -> dict[str, Any]:
    on = wf.get("on", wf.get(True))  # PyYAML parses bare `on:` as True
    assert isinstance(on, dict), f"unexpected on: {on!r}"
    return on


def test_bot_runner_triggers_are_manual_dispatch_only() -> None:
    """Bot Runner must NOT schedule itself and must NOT listen to itself.

    `workflow_run: workflows: ["Bot Runner"]` inside bot-runner.yml is
    the defect GitHub rejects at load time — assert it never returns.
    """
    wf = _load(WORKFLOW_PATH)
    triggers = _triggers(wf)
    assert set(triggers) == {"workflow_dispatch"}
    assert "schedule" not in triggers
    assert "workflow_run" not in triggers
    # The name is the contract: bot-chain.yml listens for exactly this.
    assert wf["name"] == "Bot Runner"


def test_bot_chain_listens_to_bot_runner() -> None:
    """The chain hop lives in the separate Bot Chain workflow."""
    chain = _load(CHAIN_PATH)
    assert chain["name"] == "Bot Chain"
    triggers = _triggers(chain)
    assert set(triggers) == {"workflow_run"}
    workflow_run = triggers["workflow_run"]
    assert workflow_run["workflows"] == ["Bot Runner"]
    assert workflow_run["types"] == ["completed"]
    assert workflow_run["branches"] == ["main"]
    # ...and never to itself, either.
    assert chain["name"] not in workflow_run["workflows"]
    # No cron on the chain side either.
    assert "schedule" not in triggers


def test_bot_chain_dispatches_next_run_with_pat() -> None:
    """The chain job must start Bot Runner with the CHAIN_TOKEN PAT.

    `github.token` is banned here: a run started by a GITHUB_TOKEN
    dispatch never fires workflow_run listeners afterwards (GitHub's
    recursion guard), dead-ending the chain after one hop — the defect
    this test locks out.
    """
    chain = _load(CHAIN_PATH)
    assert "actions" not in chain["permissions"]  # PAT does the work
    assert chain["concurrency"]["group"] == "bot-chain"
    assert chain["concurrency"]["cancel-in-progress"] is False
    steps = chain["jobs"]["requeue"]["steps"]
    run_steps = [str(s.get("run", "")) for s in steps]
    assert any("gh workflow run bot-runner.yml" in r for r in run_steps)
    # The active-run guard prevents dispatch-cancels-dispatch loops.
    assert any("in_progress" in r and "queued" in r for r in run_steps)
    env_text = json.dumps([s.get("env", {}) for s in steps])
    assert "CHAIN_TOKEN" in env_text
    assert "github.token" not in env_text


def test_cleanup_never_blocks_bot() -> None:
    """cleanup: continue-on-error (SPEC §2) + the env Settings requires.

    Regression: cleanup only received REDIS_URL, but pydantic Settings
    validates bot_token/redis_url/database_url together — the ValidationError
    failed cleanup and, without continue-on-error on cleanup, the bot
    job was skipped entirely.
    """
    wf = _load(WORKFLOW_PATH)
    cleanup = wf["jobs"]["cleanup"]
    assert cleanup["continue-on-error"] is True
    bot = wf["jobs"]["bot"]
    assert bot["needs"] == "cleanup"
    assert "continue-on-error" not in bot  # run conclusion must show bot failures
    run_step = next(
        s
        for s in cleanup["steps"]
        if str(s.get("run", "")).startswith("python scripts/cleanup.py")
    )
    env = run_step["env"]
    assert set(env) == {"BOT_TOKEN", "REDIS_URL", "DATABASE_URL"}


def test_concurrency_cancels_in_progress() -> None:
    wf = _load(WORKFLOW_PATH)
    assert wf["concurrency"]["cancel-in-progress"] is True


def test_bot_step_timeout_is_340() -> None:
    wf = _load(WORKFLOW_PATH)
    bot_steps = wf["jobs"]["bot"]["steps"]
    run_step = next(
        s for s in bot_steps if str(s.get("run", "")).startswith("python -m src.main")
    )
    assert run_step["timeout-minutes"] == 340
