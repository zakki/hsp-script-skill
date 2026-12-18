"""Antigravity CLI (agy) evaluation adapter."""

from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import time
from typing import Dict, List, Optional

from .base import AdapterConfig, AgentAdapter, ExecutionArtifact, ONESHOT_CONSTRAINT


# Files/dirs under ~/.gemini/antigravity-cli that must NOT be copied when isolating HOME
# because they can leak user skills/plugins or cause cross-run lock contention.
EXCLUDED_AGY_DATA_NAMES = {
    "skills",
    "plugins",
    "extensions",
    "brain",
    "log",
    "crashes",
    "conversations",
    "tmp",
}


def _extract_last_message_from_stream(stream_text: str) -> str:
    """Best-effort extraction of final assistant text from agy stream-json output."""
    last_text = ""
    chunks: List[str] = []
    for raw_line in stream_text.splitlines():
        line = raw_line.strip()
        if not line or not line.startswith("{"):
            continue
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        if not isinstance(event, dict):
            continue

        # Antigravity CLI result envelope: {"event": "result", "result": {"response": "..."}}
        if event.get("event") == "result" and isinstance(event.get("result"), dict):
            resp = event["result"].get("response")
            if isinstance(resp, str) and resp.strip():
                last_text = resp

        # Generic result envelope style: {"type": "result", "result": "..."}
        if event.get("type") == "result":
            for key in ("result", "text", "output", "response"):
                val = event.get(key)
                if isinstance(val, str) and val.strip():
                    last_text = val
                    break

        # Message/delta style
        msg = event.get("message")
        if isinstance(msg, dict):
            content = msg.get("content")
            if isinstance(content, str) and content.strip():
                last_text = content
            elif isinstance(content, list):
                parts = [
                    p.get("text", "")
                    for p in content
                    if isinstance(p, dict) and isinstance(p.get("text"), str)
                ]
                joined = "".join(parts).strip()
                if joined:
                    last_text = joined

        for key in ("delta", "text", "content"):
            val = event.get(key)
            if isinstance(val, str) and val and event.get("type") in (
                "assistant",
                "text",
                "content_block_delta",
                "message",
            ):
                chunks.append(val)

    if last_text:
        return last_text
    if chunks:
        return "".join(chunks)
    return stream_text.strip()


def _prepare_isolated_home(real_home: Path, isolated_home: Path) -> List[str]:
    """Create a temporary HOME with agy auth state but zero user-installed skills."""
    warnings: List[str] = []
    real_gemini = real_home / ".gemini"
    iso_gemini = isolated_home / ".gemini"
    iso_agy = iso_gemini / "antigravity-cli"
    iso_agy.mkdir(parents=True, exist_ok=True)
    # Explicitly create empty skill roots so discovery finds nothing globally.
    (iso_gemini / "skills").mkdir(parents=True, exist_ok=True)
    (iso_gemini / "config" / "skills").mkdir(parents=True, exist_ok=True)
    (iso_agy / "skills").mkdir(parents=True, exist_ok=True)

    real_agy = real_gemini / "antigravity-cli"
    if real_agy.is_dir():
        for entry in real_agy.iterdir():
            if entry.name in EXCLUDED_AGY_DATA_NAMES:
                continue
            target = iso_agy / entry.name
            try:
                if entry.is_dir():
                    shutil.copytree(entry, target, dirs_exist_ok=True)
                elif entry.is_file():
                    shutil.copy2(entry, target)
            except OSError as exc:
                warnings.append(f"could not copy {entry.name} into isolated HOME: {exc}")
    else:
        warnings.append(f"{real_agy} does not exist; agy authentication may be unavailable")

    # Preserve common XDG / Google auth directories if present (read-only symlinks).
    for rel in (".config/gcloud", ".config/antigravity", ".local/share/keyrings"):
        src = real_home / rel
        if src.exists():
            dst = isolated_home / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            try:
                dst.symlink_to(src)
            except OSError:
                pass

    return warnings


class AgyAdapter(AgentAdapter):
    name = "agy"

    def detect_global_skill_paths(self) -> List[Path]:
        home = Path.home()
        candidates = [
            home / ".gemini" / "skills" / "hsp-script",
            home / ".gemini" / "config" / "skills" / "hsp-script",
            home / ".gemini" / "antigravity-cli" / "skills" / "hsp-script",
            home / ".agents" / "skills" / "hsp-script",
        ]
        return [p for p in candidates if p.exists()]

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
        agy_bin = shutil.which("agy") or "agy"
        cmd = [
            agy_bin,
            "-p",
            self._effective_prompt(prompt, mode),
            "--output-format",
            "stream-json",
            "--mode",
            "auto",
            "--sandbox",
            "--new-project",
        ]
        if config.model:
            cmd.extend(["--model", config.model])
        if config.effort:
            cmd.extend(["--effort", config.effort])
        if config.timeout_sec > 0:
            cmd.extend(["--print-timeout", f"{config.timeout_sec}s"])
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

        # Place workspace-scoped skill when evaluating current/candidate.
        # Workspace skills override global skills in Antigravity precedence.
        if skill_dir is not None:
            dest = workdir / ".agents" / "skills" / "hsp-script"
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copytree(skill_dir, dest)
        else:
            global_hits = self.detect_global_skill_paths()
            if global_hits and not config.isolate_home:
                warnings.append(
                    "baseline running without HOME isolation while global hsp-script exists: "
                    + ", ".join(str(p) for p in global_hits)
                )

        cmd = self.build_command(workdir, prompt, mode, config)
        env: Dict[str, str] = dict(os.environ)

        with tempfile.TemporaryDirectory(prefix="hsp-eval-agy-home-") as tmp_home:
            if config.isolate_home:
                iso_warnings = _prepare_isolated_home(Path.home(), Path(tmp_home))
                warnings.extend(iso_warnings)
                env["HOME"] = tmp_home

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
                    timeout=config.timeout_sec + 30 if config.timeout_sec > 0 else None,
                )
                returncode = proc.returncode
                stdout = proc.stdout
                stderr = proc.stderr
            except subprocess.TimeoutExpired as exc:
                timed_out = True
                returncode = -2
                stdout = exc.stdout.decode("utf-8", errors="replace") if isinstance(exc.stdout, bytes) else (exc.stdout or "")
                stderr = exc.stderr.decode("utf-8", errors="replace") if isinstance(exc.stderr, bytes) else (exc.stderr or "")
                warnings.append(f"agy timed out after {config.timeout_sec}s")
            wall = time.monotonic() - start

        last_message = _extract_last_message_from_stream(stdout)
        return ExecutionArtifact(
            adapter=self.name,
            command=cmd,
            returncode=returncode,
            wall_time_sec=round(wall, 3),
            timed_out=timed_out,
            trace_stdout=stdout,
            stderr=stderr,
            last_message=last_message,
            warnings=warnings,
        )
