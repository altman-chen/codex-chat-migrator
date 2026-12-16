"""Data models for Codex sessions, messages, tool calls, tasks, and merge reports."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Dict, List, Optional


@dataclass
class TokenUsage:
    input_tokens: int = 0
    output_tokens: int = 0
    total_tokens: int = 0

    def add(self, other: "TokenUsage") -> None:
        self.input_tokens += other.input_tokens
        self.output_tokens += other.output_tokens
        self.total_tokens += other.total_tokens


@dataclass
class ToolCall:
    name: str
    arguments: str = ""
    output: str = ""
    call_id: str = ""
    timestamp: str = ""


@dataclass
class Message:
    role: str
    content: str
    timestamp: str = ""
    turn_id: str = ""


@dataclass
class TaskRecord:
    task_id: str
    name: str
    schedule: str = ""
    prompt: str = ""
    enabled: bool = True
    source_path: str = ""


@dataclass
class CodexSession:
    session_id: str
    title: str = ""
    created_at: str = ""
    updated_at: str = ""
    cwd: str = ""
    model: str = ""
    cli_version: str = ""
    archived: bool = False
    source_path: str = ""
    messages: List[Message] = field(default_factory=list)
    tool_calls: List[ToolCall] = field(default_factory=list)
    token_usage: TokenUsage = field(default_factory=TokenUsage)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class MergeReport:
    source_dir: str
    target_dir: str
    dry_run: bool
    on_conflict: str
    copied_sessions: List[str] = field(default_factory=list)
    skipped_sessions: List[str] = field(default_factory=list)
    renamed_sessions: Dict[str, str] = field(default_factory=dict)
    overwritten_sessions: List[str] = field(default_factory=list)
    copied_automations: List[str] = field(default_factory=list)
    index_entries_added: int = 0
    cwd_rewrites_applied: int = 0
    warnings: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)
