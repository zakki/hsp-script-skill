"""OpenHSP compiler and HSPCL runtime wrapper, preferring /usr/local."""

from __future__ import annotations

from dataclasses import asdict, dataclass
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
from typing import Optional


COMPILE_ERROR_RE = re.compile(r":\s*error\s+(\d+)\s*:\s*(.+)")
PREPROC_ERROR_RE = re.compile(r"^#Error:(.+)$", re.MULTILINE)
RUNTIME_ERROR_RE = re.compile(r"#Error\s+(\d+)(?:\r?\n-->\s*(.+))?")


@dataclass
class Toolchain:
    hspcmp: Optional[Path]
    hsp3cl: Optional[Path]
    compath: Optional[Path]
    uses_usr_local_wrapper: bool = False

    def to_dict(self) -> dict:
        return {
            "hspcmp": str(self.hspcmp) if self.hspcmp else None,
            "hsp3cl": str(self.hsp3cl) if self.hsp3cl else None,
            "compath": str(self.compath) if self.compath else None,
            "uses_usr_local_wrapper": self.uses_usr_local_wrapper,
        }


@dataclass
class CompileResult:
    ok: bool
    returncode: int
    stdout: str
    stderr: str
    error_code: Optional[int]
    error_message: Optional[str]
    ax_bytes: Optional[bytes] = None

    def to_dict(self) -> dict:
        data = asdict(self)
        data.pop("ax_bytes", None)
        return data


@dataclass
class RunResult:
    ok: bool
    returncode: int
    stdout: str
    stderr: str
    timed_out: bool
    runtime_error_code: Optional[int]
    runtime_error_message: Optional[str]

    def to_dict(self) -> dict:
        return asdict(self)


def _is_executable(path: Path) -> bool:
    return path.is_file() and os.access(path, os.X_OK)


def discover_toolchain(
    hspcmp: Optional[str] = None,
    hsp3cl: Optional[str] = None,
    compath: Optional[str] = None,
) -> Toolchain:
    """Resolve OpenHSP binaries, preferring /usr/local before PATH and OPENHSP_ROOT."""
    openhsp_root = os.environ.get("OPENHSP_ROOT")
    root_path = Path(openhsp_root) if openhsp_root else None

    def resolve_bin(explicit: Optional[str], name: str) -> Optional[Path]:
        if explicit:
            p = Path(explicit)
            return p if _is_executable(p) else None
        usr_local = Path("/usr/local/bin") / name
        if _is_executable(usr_local):
            return usr_local
        from_path = shutil.which(name)
        if from_path:
            return Path(from_path)
        if root_path:
            candidate = root_path / name
            if _is_executable(candidate):
                return candidate
        return None

    hspcmp_path = resolve_bin(hspcmp, "hspcmp")
    hsp3cl_path = resolve_bin(hsp3cl, "hsp3cl")

    uses_wrapper = False
    if hspcmp_path and hspcmp_path == Path("/usr/local/bin/hspcmp"):
        try:
            text = hspcmp_path.read_text(encoding="utf-8", errors="ignore")
            if "--compath=" in text:
                uses_wrapper = True
        except OSError:
            pass

    compath_path: Optional[Path] = None
    if compath:
        p = Path(compath)
        if p.is_dir():
            compath_path = p
    elif Path("/usr/local/lib/openhsp/common").is_dir():
        compath_path = Path("/usr/local/lib/openhsp/common")
    elif root_path and (root_path / "common").is_dir():
        compath_path = root_path / "common"

    return Toolchain(
        hspcmp=hspcmp_path,
        hsp3cl=hsp3cl_path,
        compath=compath_path,
        uses_usr_local_wrapper=uses_wrapper,
    )


def _normalize_compath(path: Path) -> str:
    value = str(path)
    if not value.endswith(("/", os.sep)):
        value += "/"
    return value


def compile_hsp(
    source_path: Path,
    toolchain: Toolchain,
    utf8_input: bool = True,
    explicit_compath: Optional[Path] = None,
    timeout_sec: int = 15,
) -> CompileResult:
    """Compile a .hsp script in an isolated temp dir so hsptmp never pollutes workspace."""
    if not toolchain.hspcmp:
        return CompileResult(
            ok=False,
            returncode=-1,
            stdout="",
            stderr="hspcmp binary not found",
            error_code=None,
            error_message="hspcmp binary not found",
        )

    if not source_path.is_file():
        return CompileResult(
            ok=False,
            returncode=-1,
            stdout="",
            stderr=f"Source file not found: {source_path}",
            error_code=None,
            error_message="source file not found",
        )

    with tempfile.TemporaryDirectory(prefix="hsp-eval-compile-") as tmp:
        tmp_dir = Path(tmp)
        local_src = tmp_dir / source_path.name
        shutil.copy2(source_path, local_src)
        out_ax = tmp_dir / "out.ax"

        cmd = [str(toolchain.hspcmp)]
        chosen_compath = explicit_compath
        if chosen_compath is None and not toolchain.uses_usr_local_wrapper:
            chosen_compath = toolchain.compath
        if chosen_compath is not None:
            cmd.append(f"--compath={_normalize_compath(chosen_compath)}")
        if utf8_input:
            cmd.append("-i")
        cmd.append(f"-o{out_ax}")
        cmd.append(str(local_src))

        try:
            proc = subprocess.run(
                cmd,
                cwd=tmp_dir,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=timeout_sec,
            )
        except subprocess.TimeoutExpired:
            return CompileResult(
                ok=False,
                returncode=-2,
                stdout="",
                stderr=f"hspcmp timed out after {timeout_sec}s",
                error_code=None,
                error_message="compile timeout",
            )

        combined = f"{proc.stdout}\n{proc.stderr}"
        match = COMPILE_ERROR_RE.search(combined)
        error_code = int(match.group(1)) if match else None
        error_message = match.group(2).strip() if match else None
        if error_message is None:
            pre_match = PREPROC_ERROR_RE.search(combined)
            if pre_match:
                error_message = f"preprocessor: {pre_match.group(1).strip()}"

        ax_bytes = out_ax.read_bytes() if proc.returncode == 0 and out_ax.is_file() else None
        ok = proc.returncode == 0 and ax_bytes is not None

        return CompileResult(
            ok=ok,
            returncode=proc.returncode,
            stdout=proc.stdout,
            stderr=proc.stderr,
            error_code=error_code,
            error_message=error_message,
            ax_bytes=ax_bytes,
        )


def run_hsp3cl(
    ax_bytes: bytes,
    toolchain: Toolchain,
    timeout_sec: int = 5,
    stdin_text: Optional[str] = None,
) -> RunResult:
    """Run compiled HSPCL bytecode (.ax) inside an isolated temporary directory."""
    if not toolchain.hsp3cl:
        return RunResult(
            ok=False,
            returncode=-1,
            stdout="",
            stderr="hsp3cl binary not found",
            timed_out=False,
            runtime_error_code=None,
            runtime_error_message="hsp3cl binary not found",
        )

    with tempfile.TemporaryDirectory(prefix="hsp-eval-run-") as tmp:
        tmp_dir = Path(tmp)
        ax_path = tmp_dir / "run.ax"
        ax_path.write_bytes(ax_bytes)
        try:
            proc = subprocess.run(
                [str(toolchain.hsp3cl), str(ax_path)],
                cwd=tmp_dir,
                input=stdin_text,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=timeout_sec,
            )
        except subprocess.TimeoutExpired as exc:
            stdout = exc.stdout.decode("utf-8", errors="replace") if isinstance(exc.stdout, bytes) else (exc.stdout or "")
            stderr = exc.stderr.decode("utf-8", errors="replace") if isinstance(exc.stderr, bytes) else (exc.stderr or "")
            return RunResult(
                ok=False,
                returncode=-2,
                stdout=stdout,
                stderr=stderr,
                timed_out=True,
                runtime_error_code=None,
                runtime_error_message=f"runtime timeout after {timeout_sec}s",
            )

        combined = f"{proc.stdout}\n{proc.stderr}"
        match = RUNTIME_ERROR_RE.search(combined)
        rt_code = int(match.group(1)) if match else None
        rt_msg = match.group(2).strip() if match and match.group(2) else None
        ok = proc.returncode == 0 and rt_code is None

        return RunResult(
            ok=ok,
            returncode=proc.returncode,
            stdout=proc.stdout,
            stderr=proc.stderr,
            timed_out=False,
            runtime_error_code=rt_code,
            runtime_error_message=rt_msg,
        )
