"""Codex CLI evaluation adapter (secondary cross-tool adapter)."""

from __future__ import annotations

import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import time
from typing import Dict, List, Optional

from .base import AdapterConfig, AgentAdapter, ExecutionArtifact, ONESHOT_CONSTRAINT
from execution_checks import infrastructure_error


class CodexAdapter(AgentAdapter):
    name = "codex"

    def detect_global_skill_paths(self) -> List[Path]:
        home = Path.home()
        candidates = [
            home / ".codex" / "skills" / "hsp-script",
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
        codex_bin = shutil.which("codex") or "codex"
        cmd = [
            codex_bin,
            "exec",
            "--config",
            'approval_policy="never"',
            "--cd",
            str(workdir),
            "--sandbox",
            "workspace-write",
            "--ephemeral",
            "--skip-git-repo-check",
            "--ignore-user-config",
            "--json",
        ]
        if config.model:
            cmd.extend(["--model", config.model])
        if config.effort:
            cmd.extend(["-c", f'model_reasoning_effort="{config.effort}"'])
        if output_last_message_path is not None:
            cmd.extend(["-o", str(output_last_message_path)])
        if config.extra_args:
            cmd.extend(config.extra_args)
        cmd.append(self._effective_prompt(prompt, mode))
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
            dest = workdir / ".agents" / "skills" / "hsp-script"
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copytree(skill_dir, dest)

        env: Dict[str, str] = dict(os.environ)
        # Codex refuses to install sandbox helpers when CODEX_HOME is under
        # the system temp directory. Keep isolated state in ignored run data.
        state_root = Path(__file__).resolve().parents[1] / "runs"
        state_root.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix=".codex-home-", dir=state_root) as tmp_home:
            tmp_path = Path(tmp_home)
            last_msg_path = tmp_path / "last_message.txt"

            if config.isolate_home:
                iso_codex = tmp_path / "codex_home"
                iso_codex.mkdir(parents=True, exist_ok=True)
                real_codex = Path(os.environ.get("CODEX_HOME", str(Path.home() / ".codex")))
                for auth_name in ("auth.json", ".credentials.json"):
                    src = real_codex / auth_name
                    if src.is_file():
                        shutil.copy2(src, iso_codex / auth_name)
                env["CODEX_HOME"] = str(iso_codex)
                env["HOME"] = str(tmp_path)
                runtime_dir = tmp_path / "runtime"
                runtime_dir.mkdir(mode=0o700)
                env["XDG_RUNTIME_DIR"] = str(runtime_dir)

            cmd = self.build_command(workdir, prompt, mode, config, last_msg_path)
            start = time.monotonic()
            # Check helper setup before spending a model invocation. --version
            # initializes Codex's executable aliases without calling the API.
            bootstrap_cmd = [cmd[0], "--version"]
            try:
                bootstrap = subprocess.run(
                    bootstrap_cmd, cwd=workdir, env=env, stdin=subprocess.DEVNULL,
                    capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=15,
                )
                bootstrap_error = infrastructure_error(bootstrap.stderr)
                if bootstrap.returncode != 0:
                    bootstrap_error = bootstrap_error or "Codex executable startup failed"
            except (OSError, subprocess.TimeoutExpired) as exc:
                bootstrap_error = f"Codex executable startup failed: {exc}"
                bootstrap = None
            if bootstrap_error:
                return ExecutionArtifact(
                    adapter=self.name, command=bootstrap_cmd, returncode=-3,
                    wall_time_sec=round(time.monotonic() - start, 3), timed_out=False,
                    trace_stdout="", stderr=bootstrap.stderr if bootstrap else bootstrap_error,
                    last_message="", warnings=warnings, infrastructure_error=bootstrap_error,
                )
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
                warnings.append(f"codex timed out after {config.timeout_sec}s")
            wall = time.monotonic() - start
            last_message = (
                last_msg_path.read_text(encoding="utf-8", errors="replace")
                if last_msg_path.is_file()
                else ""
            )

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
            infrastructure_error=infrastructure_error(stderr, stdout),
        )
