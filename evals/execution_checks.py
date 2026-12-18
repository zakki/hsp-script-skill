"""Identify infrastructure failures that cannot measure skill effectiveness."""

from __future__ import annotations

import json
from typing import Optional


DIAGNOSTICS = (
    ("file change approval is not supported in exec mode", "Codex exec cannot obtain file-write approval"),
    ("approval request failed", "Codex tool approval failed"),
    ("cannot create codex helper binaries", "Codex sandbox helpers could not be installed"),
    ("bwrap: execvp codex-linux-sandbox: no such file or directory", "Codex sandbox helper is missing"),
    ("error building bubblewrap command", "Codex sandbox startup failed"),
    ("app-server socket directory must be a user-owned directory with mode 0700", "Codex socket permissions are invalid"),
    ("please run /login", "Claude Code is not logged in"),
    ("invalid api key", "Claude API key is invalid"),
)


CLAUDE_API_MARKERS = (
    "not logged in", "please run /login", "invalid api key", "oauth token",
    "authentication_error", "credit balance is too low", "usage limit",
    "rate limit", "overloaded", "api error", "connection error",
)


def _claude_api_failure(event: dict) -> Optional[str]:
    """Claude Code reports service failures in the final result event."""
    status = event.get("api_error_status")
    if status is not None:
        return f"Claude API request failed (status {status})"
    text = str(event.get("result", "")).lower()
    if event.get("subtype") == "success" and any(m in text for m in CLAUDE_API_MARKERS):
        return "Claude API request failed"
    return None


def infrastructure_error(stderr: str, trace: str = "") -> Optional[str]:
    """Use runtime diagnostics, never the assistant's explanation of a failure."""
    for marker, reason in DIAGNOSTICS:
        if marker in stderr.lower():
            return reason
    for line in trace.splitlines():
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if not isinstance(event, dict):
            continue
        item = event.get("item", {})
        if isinstance(item, dict) and item.get("type") == "command_execution":
            output = str(item.get("aggregated_output", "")).lower()
            if item.get("status") == "failed" or item.get("exit_code") not in (0, None):
                for marker, reason in DIAGNOSTICS:
                    if marker in output:
                        return reason
        if event.get("type") == "result" and "num_turns" in event and event.get("is_error"):
            reason = _claude_api_failure(event)
            if reason:
                return reason
        if event.get("type") == "turn.failed":
            message = str(event.get("error", {}).get("message", "")).lower()
            if any(marker in message for marker in (
                "workspace routing discovery failed", "error sending request", "failed to connect",
            )):
                return "Codex service connection failed"
    return None
