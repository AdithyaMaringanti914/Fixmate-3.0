import os
import pytest

from agent.actions.freefall_bridge import FreefallBridge
from agent.actions.registry import (
    ACTION_ALLOWLIST,
    get_action_risk_tier,
    get_allowed_actions_documentation,
)


def test_registry_exposes_freefall_actions():
    assert "freefall_gui_preview" in ACTION_ALLOWLIST
    assert "freefall_gui_action" in ACTION_ALLOWLIST
    assert get_action_risk_tier("freefall_gui_preview", {}) == "low"
    assert get_action_risk_tier("freefall_gui_action", {}) == "medium"
    docs = get_allowed_actions_documentation()
    assert "freefall_gui_preview" in docs
    assert "freefall_gui_action" in docs


def test_provider_resolution(monkeypatch):
    monkeypatch.delenv("FREEFALL_PROVIDER", raising=False)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)

    bridge = FreefallBridge()
    assert bridge.resolve_provider() == "fake:demo"

    monkeypatch.setenv("GEMINI_API_KEY", "test-key-value")
    monkeypatch.setenv("GEMINI_MODEL", "gemini-2.5-flash")
    assert bridge.resolve_provider() == "gemini:gemini-2.5-flash"

    monkeypatch.setenv("FREEFALL_PROVIDER", "gemini:gemini-3.1-flash-lite")
    assert bridge.resolve_provider() == "gemini:gemini-3.1-flash-lite"


def test_safety_guards_reject_unsafe_modes():
    bridge = FreefallBridge()

    ok, msg, _ = bridge.run_task("", mode="dry-run")
    assert not ok
    assert "empty" in msg.lower()

    ok, msg, _ = bridge.run_task("click settings", mode="drive")
    assert not ok
    assert "unsupported mode" in msg.lower()

    ok, msg, _ = bridge.run_task("click settings", mode="background", private_app=None)
    assert not ok
    assert "private_app" in msg.lower()


def test_parse_client_output():
    sample = [
        "session s_abc123 with freefall/0.2",
        "hosted services: none, stays on this computer",
        "c_000000000001 ok=true ",
        "c_000000000002 ok=true ",
        "c_000000000003 ok=false reason=blocked",
        "say: This is a dry run.",
    ]
    parsed = FreefallBridge._parse_client_output(sample)
    assert parsed["session_id"] == "s_abc123"
    assert parsed["commands_ok"] == 2
    assert parsed["commands_failed"] == 1
    assert parsed["replies"] == ["This is a dry run."]


def test_live_dry_run_against_local_freefall_brain():
    bridge = FreefallBridge()
    status = bridge.is_available()
    if not (status["ready"] and status["brain_listening"]):
        pytest.skip("Local Freefall binary or brain server not running")

    logs = []
    ok, summary, details = bridge.preview_plan(
        instruction="hi",
        fake=True,
        timeout_sec=20,
        log_callback=logs.append,
    )
    assert ok, f"Expected dry-run to succeed, got: {summary}"
    assert details["commands_ok"] >= 1
    assert any("[Freefall]" in line for line in logs)
