"""Parsers for Codex session_index.jsonl, rollout JSONL logs, and automations."""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from .models import CodexSession, Message, TaskRecord, TokenUsage, ToolCall

_SECRET_PATTERNS: List[Tuple[re.Pattern[str], str]] = [
    (re.compile(r"\bsk-[A-Za-z0-9_-]{16,}\b"), "[REDACTED_API_KEY]"),
    (re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,}\b"), "[REDACTED_GH_TOKEN]"),
    (re.compile(r"(?i)(Bearer\s+)[A-Za-z0-9._\-]{16,}"), r"\1[REDACTED_TOKEN]"),
    (re.compile(r"/Users/[^/\s\"']+"), "/Users/[REDACTED_USER]"),
    (re.compile(r"/home/[^/\s\"']+"), "/home/[REDACTED_USER]"),
    (re.compile(r"C:\\Users\\[^\\\s\"']+"), r"C:\\Users\\[REDACTED_USER]"),
]


def redact_text(text: str) -> str:
    """Redact common API tokens and local user home paths from text."""
    result = text
    for pattern, replacement in _SECRET_PATTERNS:
        result = pattern.sub(replacement, result)
    return result


def parse_session_index(index_path: Path) -> Dict[str, Dict[str, Any]]:
    """Read session_index.jsonl into a mapping keyed by session id."""
    entries: Dict[str, Dict[str, Any]] = {}
    if not index_path.exists():
        return entries
    with index_path.open("r", encoding="utf-8", errors="replace") as fh:
        for line in fh:
            raw = line.strip()
            if not raw:
                continue
            try:
                obj = json.loads(raw)
            except json.JSONDecodeError:
                continue
            if not isinstance(obj, dict):
                continue
            sid = str(obj.get("id") or obj.get("session_id") or "").strip()
            if not sid:
                continue
            existing = entries.get(sid)
            if existing is None or str(obj.get("updated_at", "")) >= str(
                existing.get("updated_at", "")
            ):
                entries[sid] = obj
    return entries


def _extract_content_text(content: Any) -> str:
    """Normalize string or block-list message content to plain text."""
    if isinstance(content, str):
        return content.strip()
    if isinstance(content, list):
        parts: List[str] = []
        for item in content:
            if isinstance(item, str):
                if item.strip():
                    parts.append(item.strip())
            elif isinstance(item, dict):
                text = item.get("text") or item.get("content") or ""
                if isinstance(text, str) and text.strip():
                    parts.append(text.strip())
        return "\n".join(parts).strip()
    return ""


def _parse_int(value: Any) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return 0


def parse_rollout_file(
    rollout_path: Path,
    archived: bool = False,
    index_meta: Optional[Dict[str, Any]] = None,
) -> CodexSession:
    """Parse a single Codex rollout JSONL file into a CodexSession."""
    fallback_id = hashlib.sha256(str(rollout_path.name).encode("utf-8")).hexdigest()[:16]
    session = CodexSession(
        session_id=fallback_id,
        archived=archived,
        source_path=str(rollout_path),
    )

    pending_calls: Dict[str, ToolCall] = {}
    first_timestamp = ""
    last_timestamp = ""
    current_turn_id = ""
    seen_event_messages: set[Tuple[str, str]] = set()

    with rollout_path.open("r", encoding="utf-8", errors="replace") as fh:
        for line in fh:
            raw = line.strip()
            if not raw:
                continue
            try:
                record = json.loads(raw)
            except json.JSONDecodeError:
                continue
            if not isinstance(record, dict):
                continue

            ts = str(record.get("timestamp") or "")
            if ts:
                if not first_timestamp:
                    first_timestamp = ts
                last_timestamp = ts

            rec_type = str(record.get("type") or "")
            payload = record.get("payload")
            if not isinstance(payload, dict):
                payload = {}

            if rec_type == "session_meta":
                sid = str(payload.get("id") or payload.get("session_id") or "").strip()
                if sid:
                    session.session_id = sid
                if payload.get("cwd"):
                    session.cwd = str(payload["cwd"])
                if payload.get("cli_version"):
                    session.cli_version = str(payload["cli_version"])
                if payload.get("timestamp") and not session.created_at:
                    session.created_at = str(payload["timestamp"])
                if payload.get("title") and not session.title:
                    session.title = str(payload["title"])

            elif rec_type == "turn_context":
                if payload.get("turn_id"):
                    current_turn_id = str(payload["turn_id"])
                if payload.get("model"):
                    session.model = str(payload["model"])
                if payload.get("cwd") and not session.cwd:
                    session.cwd = str(payload["cwd"])

            elif rec_type == "response_item":
                item_type = str(payload.get("type") or "")
                if item_type == "message":
                    role = str(payload.get("role") or "assistant").lower()
                    if role in ("developer", "system"):
                        continue
                    text = _extract_content_text(payload.get("content"))
                    if text:
                        key = (role, text)
                        seen_event_messages.add(key)
                        session.messages.append(
                            Message(
                                role=role,
                                content=text,
                                timestamp=ts,
                                turn_id=current_turn_id,
                            )
                        )
                elif item_type in ("function_call", "custom_tool_call"):
                    call_id = str(payload.get("call_id") or payload.get("id") or "")
                    name = str(payload.get("name") or "tool")
                    args = payload.get("arguments") or payload.get("input") or ""
                    if not isinstance(args, str):
                        args = json.dumps(args, ensure_ascii=False)
                    tc = ToolCall(
                        name=name,
                        arguments=args,
                        call_id=call_id,
                        timestamp=ts,
                    )
                    session.tool_calls.append(tc)
                    if call_id:
                        pending_calls[call_id] = tc
                elif item_type in ("function_call_output", "custom_tool_call_output"):
                    call_id = str(payload.get("call_id") or "")
                    output = payload.get("output") or ""
                    if not isinstance(output, str):
                        output = json.dumps(output, ensure_ascii=False)
                    if call_id and call_id in pending_calls:
                        pending_calls[call_id].output = output

            elif rec_type == "event_msg":
                ev_type = str(payload.get("type") or "")
                if ev_type == "user_message":
                    text = _extract_content_text(
                        payload.get("message") or payload.get("text") or ""
                    )
                    if text and ("user", text) not in seen_event_messages:
                        seen_event_messages.add(("user", text))
                        session.messages.append(
                            Message(
                                role="user",
                                content=text,
                                timestamp=ts,
                                turn_id=current_turn_id,
                            )
                        )
                elif ev_type == "agent_message":
                    text = _extract_content_text(
                        payload.get("message") or payload.get("text") or ""
                    )
                    if text and ("assistant", text) not in seen_event_messages:
                        seen_event_messages.add(("assistant", text))
                        session.messages.append(
                            Message(
                                role="assistant",
                                content=text,
                                timestamp=ts,
                                turn_id=current_turn_id,
                            )
                        )

            elif rec_type == "token_usage_record":
                usage = payload.get("usage")
                if isinstance(usage, dict):
                    inp = _parse_int(usage.get("input_tokens"))
                    out = _parse_int(usage.get("output_tokens"))
                    tot = _parse_int(usage.get("total_tokens")) or (inp + out)
                    session.token_usage.add(
                        TokenUsage(input_tokens=inp, output_tokens=out, total_tokens=tot)
                    )

            elif rec_type == "message" and record.get("role"):
                # Generic JSONL fallback format: {"type": "message", "role": "...", "content": "..."}
                role = str(record.get("role")).lower()
                text = _extract_content_text(record.get("content"))
                if text:
                    session.messages.append(
                        Message(role=role, content=text, timestamp=ts, turn_id=current_turn_id)
                    )

    if not session.created_at:
        session.created_at = first_timestamp
    if not session.updated_at:
        session.updated_at = last_timestamp or session.created_at

    if index_meta and session.session_id in index_meta:
        meta = index_meta[session.session_id]
        if meta.get("thread_name"):
            session.title = str(meta["thread_name"])
        if meta.get("updated_at"):
            session.updated_at = str(meta["updated_at"])

    if not session.title:
        for msg in session.messages:
            if msg.role == "user" and msg.content:
                first_line = msg.content.splitlines()[0].strip()
                session.title = first_line[:80]
                break
        if not session.title:
            session.title = f"Session {session.session_id[:8]}"

    return session


def load_automations(codex_home: Path) -> List[TaskRecord]:
    """Load JSON automation/task definitions from <codex_home>/automations."""
    auto_dir = codex_home / "automations"
    tasks: List[TaskRecord] = []
    if not auto_dir.is_dir():
        return tasks

    for path in sorted(auto_dir.rglob("*.json")):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if not isinstance(data, dict):
            continue
        tasks.append(
            TaskRecord(
                task_id=str(data.get("id") or path.stem),
                name=str(data.get("name") or path.stem),
                schedule=str(data.get("schedule") or data.get("cron") or ""),
                prompt=str(data.get("prompt") or ""),
                enabled=bool(data.get("enabled", True)),
                source_path=str(path),
            )
        )
    return tasks


def load_codex_home(
    codex_home: Path,
    include_archived: bool = True,
) -> Tuple[List[CodexSession], List[TaskRecord]]:
    """Load all sessions and automation task records from a Codex home directory."""
    index_meta = parse_session_index(codex_home / "session_index.jsonl")
    sessions: List[CodexSession] = []
    seen_ids: set[str] = set()

    sessions_dir = codex_home / "sessions"
    if sessions_dir.is_dir():
        for rollout in sorted(sessions_dir.rglob("*.jsonl")):
            session = parse_rollout_file(rollout, archived=False, index_meta=index_meta)
            sessions.append(session)
            seen_ids.add(session.session_id)

    if include_archived:
        archived_dir = codex_home / "archived_sessions"
        if archived_dir.is_dir():
            for rollout in sorted(archived_dir.rglob("*.jsonl")):
                session = parse_rollout_file(rollout, archived=True, index_meta=index_meta)
                if session.session_id not in seen_ids:
                    sessions.append(session)
                    seen_ids.add(session.session_id)

    sessions.sort(key=lambda s: (s.updated_at or s.created_at or "", s.session_id), reverse=True)
    tasks = load_automations(codex_home)
    return sessions, tasks
