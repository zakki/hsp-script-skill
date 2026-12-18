"""Claude Code CLI (`claude -p`) evaluation adapter."""

from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import threading
import time
from typing import Dict, List, Optional

from .base import AdapterConfig, AgentAdapter, ExecutionArtifact, ONESHOT_CONSTRAINT
from execution_checks import infrastructure_error


# Read-only Bash commands (cat, sed -n, rg, ls ...) are auto-approved by Claude
# Code, so oneshot runs can read documentation while compiler/runtime commands
# are rejected in non-interactive mode.
ONESHOT_TOOLS = ["Skill", "Read", "Grep", "Glob", "Write", "Edit"]
# Agentic runs may compile and run HSP. Bash runs inside Claude Code's sandbox,
# which limits writes to the isolated workspace.
AGENTIC_SETTINGS = {
    "sandbox": {
        "enabled": True,
        "autoAllowBashIfSandboxed": True,
        "allowUnsandboxedCommands": False,
    }
}
# Variables that would attach the child CLI to this parent Claude Code session.
PARENT_SESSION_ENV = ("CLAUDECODE", "CLAUDE_CODE_ENTRYPOINT", "CLAUDE_CODE_SSE_PORT")
CREDENTIALS_NAME = ".credentials.json"
_credentials_lock = threading.Lock()


def _real_config_dir() -> Path:
    return Path(os.environ.get("CLAUDE_CONFIG_DIR", str(Path.home() / ".claude")))


def _expires_at(path: Path) -> int:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return 0
    oauth = data.get("claudeAiOauth") if isinstance(data, dict) else None
    value = oauth.get("expiresAt") if isinstance(oauth, dict) else None
    return value if isinstance(value, int) else 0


def _sync_back_refreshed_credentials(isolated: Path, real: Path) -> None:
    """OAuth refresh tokens rotate: keep the user's login valid after a refresh."""
    with _credentials_lock:
        if isolated.is_file() and real.is_file() and _expires_at(isolated) > _expires_at(real):
            shutil.copy2(isolated, real)


def _last_result_text(stream_text: str) -> str:
    text = ""
    for line in stream_text.splitlines():
        if not line.startswith("{"):
            continue
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if isinstance(event, dict) and event.get("type") == "result" and isinstance(event.get("result"), str):
            text = event["result"]
    return text


class ClaudeAdapter(AgentAdapter):
    name = "claude"

    def detect_global_skill_paths(self) -> List[Path]:
        hits = [
            p for p in {Path.home() / ".claude" / "skills" / "hsp-script",
                        _real_config_dir() / "skills" / "hsp-script"}
            if p.exists()
        ]
        installed = _real_config_dir() / "plugins" / "installed_plugins.json"
        try:
            plugins = json.loads(installed.read_text(encoding="utf-8")).get("plugins", {})
        except (OSError, ValueError, AttributeError):
            plugins = {}
        hits.extend(installed for name in plugins if "hsp-script" in name)
        return sorted(set(hits))

    def _effective_prompt(self, prompt: str, mode: str) -> str:
        if mode == "oneshot":
            return ONESHOT_CONSTRAINT + prompt
        return prompt

    def build_command(
        self,
        workdir: Path,
        prompt: str,
        mode: str,
        config: AdapterConfig,
        output_last_message_path: Optional[Path] = None,
    ) -> List[str]:
        claude_bin = shutil.which("claude") or "claude"
        cmd = [
            claude_bin,
            "-p",
            self._effective_prompt(prompt, mode),
            "--output-format",
            "stream-json",
            "--verbose",
            "--permission-mode",
            "acceptEdits",
            "--strict-mcp-config",
            "--no-session-persistence",
            "--allowedTools",
            " ".join(ONESHOT_TOOLS),
        ]
        if mode != "oneshot":
            cmd.extend(["--settings", json.dumps(AGENTIC_SETTINGS)])
        if config.model:
            cmd.extend(["--model", config.model])
        if config.effort:
            cmd.extend(["--effort", config.effort])
        if config.extra_args:
            cmd.extend(config.extra_args)
        return cmd

    def run_trial(
        self,
        workdir: Path,
        skill_dir: Optional[Path],
        prompt: str,
        mode: str,
        config: AdapterConfig,
    ) -> ExecutionArtifact:
        warnings: List[str] = []
        if skill_dir is not None:
            dest = workdir / ".claude" / "skills" / "hsp-script"
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copytree(skill_dir, dest)
        else:
            global_hits = self.detect_global_skill_paths()
            if global_hits and not config.isolate_home:
                warnings.append(
                    "baseline running without HOME isolation while global hsp-script exists: "
                    + ", ".join(str(p) for p in global_hits)
                )

        env: Dict[str, str] = {k: v for k, v in os.environ.items() if k not in PARENT_SESSION_ENV}
        cmd = self.build_command(workdir, prompt, mode, config)

        with tempfile.TemporaryDirectory(prefix="hsp-eval-claude-home-") as tmp_home:
            tmp_path = Path(tmp_home)
            real_credentials = _real_config_dir() / CREDENTIALS_NAME
            iso_credentials = tmp_path / ".claude" / CREDENTIALS_NAME
            if config.isolate_home:
                iso_config = iso_credentials.parent
                iso_config.mkdir(parents=True)
                # Only authentication is copied: user skills, plugins, settings,
                # CLAUDE.md, and MCP servers stay out of the evaluated session.
                if real_credentials.is_file() and not env.get("ANTHROPIC_API_KEY") \
                        and not env.get("CLAUDE_CODE_OAUTH_TOKEN"):
                    shutil.copy2(real_credentials, iso_credentials)
                    os.chmod(iso_credentials, 0o600)
                env["CLAUDE_CONFIG_DIR"] = str(iso_config)
                env["HOME"] = str(tmp_path)

            start = time.monotonic()
            timed_out = False
            try:
                proc = subprocess.run(
                    cmd,
                    cwd=workdir,
                    env=env,
                    stdin=subprocess.DEVNULL,
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    timeout=config.timeout_sec if config.timeout_sec > 0 else None,
                )
                returncode = proc.returncode
                stdout = proc.stdout
                stderr = proc.stderr
            except subprocess.TimeoutExpired as exc:
                timed_out = True
                returncode = -2
                stdout = exc.stdout.decode("utf-8", errors="replace") if isinstance(exc.stdout, bytes) else (exc.stdout or "")
                stderr = exc.stderr.decode("utf-8", errors="replace") if isinstance(exc.stderr, bytes) else (exc.stderr or "")
                warnings.append(f"claude timed out after {config.timeout_sec}s")
            wall = time.monotonic() - start
            if config.isolate_home:
                _sync_back_refreshed_credentials(iso_credentials, real_credentials)

        return ExecutionArtifact(
            adapter=self.name,
            command=cmd,
            returncode=returncode,
            wall_time_sec=round(wall, 3),
            timed_out=timed_out,
            trace_stdout=stdout,
            stderr=stderr,
            last_message=_last_result_text(stdout),
            warnings=warnings,
            infrastructure_error=infrastructure_error(stderr, stdout),
        )
