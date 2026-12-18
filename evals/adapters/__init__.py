"""Agent CLI adapters for isolated skill evaluation."""

from .agy import AgyAdapter
from .claude import ClaudeAdapter
from .base import AdapterConfig, AgentAdapter, ExecutionArtifact
from .codex import CodexAdapter

ADAPTERS = {
    "agy": AgyAdapter,
    "codex": CodexAdapter,
    "claude": ClaudeAdapter,
}

__all__ = [
    "ADAPTERS",
    "AdapterConfig",
    "AgentAdapter",
    "AgyAdapter",
    "ClaudeAdapter",
    "CodexAdapter",
    "ExecutionArtifact",
]
