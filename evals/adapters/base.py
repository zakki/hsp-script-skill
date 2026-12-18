"""Base interface for agent CLI evaluation adapters."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import List, Optional


ONESHOT_CONSTRAINT = (
    "IMPORTANT EVALUATION CONSTRAINT: Reading task inputs, installed skills, skill "
    "references, and language documentation is allowed, including read-only shell "
    "commands such as cat, sed, and rg. Write the requested file(s) directly. "
    "Do NOT compile, execute, or test the generated solution, or use a compiler or "
    "runtime to check it.\n\n"
)


@dataclass
class AdapterConfig:
    model: Optional[str] = None
    effort: Optional[str] = None
    timeout_sec: int = 180
    isolate_home: bool = True
    extra_args: List[str] = field(default_factory=list)


@dataclass
class ExecutionArtifact:
    adapter: str
    command: List[str]
    returncode: int
    wall_time_sec: float
    timed_out: bool
    trace_stdout: str
    stderr: str
    last_message: str
    warnings: List[str] = field(default_factory=list)
    infrastructure_error: Optional[str] = None

    def to_meta_dict(self) -> dict:
        data = asdict(self)
        data.pop("trace_stdout", None)
        data.pop("stderr", None)
        data.pop("last_message", None)
        return data


class AgentAdapter(ABC):
    name: str = "base"

    @abstractmethod
    def detect_global_skill_paths(self) -> List[Path]:
        """Return any globally installed hsp-script skill paths that could leak into baseline."""

    @abstractmethod
    def build_command(
        self,
        workdir: Path,
        prompt: str,
        mode: str,
        config: AdapterConfig,
        output_last_message_path: Optional[Path] = None,
    ) -> List[str]:
        """Build the CLI command for a single trial (also used by --dry-run)."""

    @abstractmethod
    def run_trial(
        self,
        workdir: Path,
        skill_dir: Optional[Path],
        prompt: str,
        mode: str,
        config: AdapterConfig,
    ) -> ExecutionArtifact:
        """Prepare isolation, invoke the agent CLI, and return raw execution artifacts."""
