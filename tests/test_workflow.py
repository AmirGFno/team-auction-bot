"""Contract tests for .github/workflows/bot-runner.yml.

The self-trigger chain only works if these stay true — a refactor of the
workflow that breaks any of them silently stops the bot from restarting.
"""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

WORKFLOW_PATH = (
    Path(__file__).resolve().parents[1] / ".github" / "workflows" / "bot-runner.yml"
)


@pytest.fixture(scope="module")
def workflow() -> dict:
    return yaml.safe_load(WORKFLOW_PATH.read_text(encoding="utf-8"))


def _triggers(workflow: dict) -> dict:
    # PyYAML parses the bare `on:` key as boolean True (YAML 1.1).
    return workflow.get("on", workflow.get(True))


def test_workflow_run_trigger_on_bot_runner(workflow: dict):
    """The workflow must re-trigger itself when a 'Bot Runner' run on
    main completes (any conclusion), keeping the chain alive."""
    triggers = _triggers(workflow)
    assert "workflow_run" in triggers, "workflow_run self-trigger missing"
    wr = triggers["workflow_run"]
    assert "Bot Runner" in wr["workflows"]
    assert wr["types"] == ["completed"]
    assert wr["branches"] == ["main"]
    # The trigger matches the workflow's own name — rename breaks the chain.
    assert workflow["name"] == "Bot Runner"


def test_no_schedule_trigger(workflow: dict):
    """A schedule trigger combined with cancel-in-progress: true would
    cancel a healthy in-flight bot every 12 h and race the chain — the
    self-trigger chain plus manual workflow_dispatch are the only
    allowed triggers besides workflow_run."""
    triggers = _triggers(workflow)
    assert "schedule" not in triggers, (
        "schedule trigger must stay removed: it cancels running bots "
        "mid-cycle and races workflow_run-triggered runs"
    )
    assert set(triggers) == {"workflow_run", "workflow_dispatch"}


def test_concurrency_cancels_in_progress(workflow: dict):
    concurrency = workflow["concurrency"]
    assert concurrency["group"] == "bot-runner"
    assert concurrency["cancel-in-progress"] is True


def test_bot_step_timeout_is_340(workflow: dict):
    """Bot step capped at 340 min: a 10-min buffer under the 350-min
    job timeout, itself under GitHub's 6-hour job limit."""
    bot_job = workflow["jobs"]["bot"]
    assert bot_job["timeout-minutes"] == 350
    run_step = next(
        step
        for step in bot_job["steps"]
        if step.get("name") == "Run bot (long polling)"
    )
    assert run_step["timeout-minutes"] == 340
