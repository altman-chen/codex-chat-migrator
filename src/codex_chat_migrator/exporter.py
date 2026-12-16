"""Exporters for Codex sessions to Markdown, JSON, and JSONL."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Iterable, List, Optional

from .models import CodexSession, TaskRecord
from .parser import redact_text


def _slugify(value: str, max_len: int = 48) -> str:
    slug = re.sub(r"[^a-zA-Z0-9]+", "-", value.lower()).strip("-")
    if not slug:
        slug = "session"
    return slug[:max_len].strip("-") or "session"


def _maybe_redact(value: str, redact: bool) -> str:
    return redact_text(value) if redact else value


def filter_sessions(
    sessions: Iterable[CodexSession],
    since: Optional[str] = None,
    until: Optional[str] = None,
    query: Optional[str] = None,
    session_id: Optional[str] = None,
) -> List[CodexSession]:
    """Filter sessions by date prefix (YYYY-MM-DD), keyword query, or exact session ID."""
    result: List[CodexSession] = []
    q_lower = query.lower().strip() if query else ""

    for session in sessions:
        if session_id and session.session_id != session_id:
            continue

        date_str = (session.updated_at or session.created_at or "")[:10]
        if since and date_str and date_str < since:
            continue
        if until and date_str and date_str > until:
            continue

        if q_lower:
            haystack_parts = [session.title, session.cwd, session.model]
            haystack_parts.extend(m.content for m in session.messages)
            haystack = "\n".join(haystack_parts).lower()
            if q_lower not in haystack:
                continue

        result.append(session)
    return result


def render_session_markdown(
    session: CodexSession,
    include_tools: bool = False,
    redact: bool = False,
) -> str:
    """Render a single CodexSession into Markdown with YAML frontmatter."""
    title = _maybe_redact(session.title, redact)
    cwd = _maybe_redact(session.cwd, redact)
    safe_title = title.replace('"', '\\"')

    lines = [
        "---",
        f'id: "{session.session_id}"',
        f'title: "{safe_title}"',
        f'created_at: "{session.created_at}"',
        f'updated_at: "{session.updated_at}"',
        f'model: "{session.model}"',
        f'cwd: "{cwd}"',
        f"archived: {'true' if session.archived else 'false'}",
        f"message_count: {len(session.messages)}",
        f"total_tokens: {session.token_usage.total_tokens}",
        "---",
        "",
        f"# {title}",
        "",
        "| Field | Value |",
        "| --- | --- |",
        f"| Session ID | `{session.session_id}` |",
        f"| Model | `{session.model or 'unknown'}` |",
        f"| Workspace | `{cwd or 'n/a'}` |",
        f"| Updated | `{session.updated_at or 'n/a'}` |",
        f"| Tokens | in={session.token_usage.input_tokens}, out={session.token_usage.output_tokens}, total={session.token_usage.total_tokens} |",
        "",
        "## Conversation",
        "",
    ]

    if not session.messages:
        lines.append("_No conversation messages recorded._")
        lines.append("")
    else:
        for idx, msg in enumerate(session.messages, start=1):
            role_label = msg.role.capitalize()
            ts_suffix = f" ({msg.timestamp})" if msg.timestamp else ""
            lines.append(f"### {idx}. {role_label}{ts_suffix}")
            lines.append("")
            lines.append(_maybe_redact(msg.content, redact))
            lines.append("")

    if include_tools and session.tool_calls:
        lines.append("## Tool Calls")
        lines.append("")
        for idx, tc in enumerate(session.tool_calls, start=1):
            lines.append(f"<details><summary>{idx}. <code>{tc.name}</code></summary>")
            lines.append("")
            if tc.arguments:
                lines.append("**Arguments**")
                lines.append("```json")
                lines.append(_maybe_redact(tc.arguments, redact))
                lines.append("```")
            if tc.output:
                lines.append("**Output**")
                lines.append("```text")
                lines.append(_maybe_redact(tc.output, redact))
                lines.append("```")
            lines.append("</details>")
            lines.append("")

    return "\n".join(lines)


def _session_to_export_dict(
    session: CodexSession,
    include_tools: bool,
    redact: bool,
) -> dict:
    data = session.to_dict()
    if not include_tools:
        data["tool_calls"] = []
    if redact:
        data["title"] = redact_text(data.get("title", ""))
        data["cwd"] = redact_text(data.get("cwd", ""))
        data["source_path"] = redact_text(data.get("source_path", ""))
        for msg in data.get("messages", []):
            msg["content"] = redact_text(msg.get("content", ""))
        for tc in data.get("tool_calls", []):
            tc["arguments"] = redact_text(tc.get("arguments", ""))
            tc["output"] = redact_text(tc.get("output", ""))
    return data


def export_sessions(
    sessions: List[CodexSession],
    out_path: Path,
    fmt: str = "md",
    include_tools: bool = False,
    redact: bool = False,
    tasks: Optional[List[TaskRecord]] = None,
) -> List[Path]:
    """Export sessions to Markdown directory, JSON file, or JSONL file."""
    fmt_lower = fmt.lower()
    written: List[Path] = []

    if fmt_lower == "md":
        out_path.mkdir(parents=True, exist_ok=True)
        index_rows = [
            "# Codex Session Archive",
            "",
            f"Total sessions: **{len(sessions)}**",
            "",
            "| Updated | Title | Model | Messages | File |",
            "| --- | --- | --- | ---: | --- |",
        ]
        for session in sessions:
            date_prefix = (session.updated_at or session.created_at or "undated")[:10]
            slug = _slugify(session.title)
            short_id = session.session_id[:8]
            filename = f"{date_prefix}_{slug}_{short_id}.md"
            target = out_path / filename
            md = render_session_markdown(session, include_tools=include_tools, redact=redact)
            target.write_text(md, encoding="utf-8")
            written.append(target)

            clean_title = _maybe_redact(session.title, redact).replace("|", "\\|")
            index_rows.append(
                f"| `{date_prefix}` | {clean_title} | `{session.model or 'n/a'}` | {len(session.messages)} | [{filename}]({filename}) |"
            )

        if tasks:
            index_rows.extend(
                [
                    "",
                    "## Automations & Tasks",
                    "",
                    "| ID | Name | Schedule | Enabled |",
                    "| --- | --- | --- | --- |",
                ]
            )
            for task in tasks:
                index_rows.append(
                    f"| `{task.task_id}` | {_maybe_redact(task.name, redact)} | `{task.schedule or 'manual'}` | `{task.enabled}` |"
                )

        index_file = out_path / "INDEX.md"
        index_file.write_text("\n".join(index_rows) + "\n", encoding="utf-8")
        written.append(index_file)
        return written

    if fmt_lower == "json":
        out_path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "schema_version": "1.0",
            "session_count": len(sessions),
            "sessions": [
                _session_to_export_dict(s, include_tools=include_tools, redact=redact)
                for s in sessions
            ],
            "tasks": [
                {
                    "task_id": t.task_id,
                    "name": _maybe_redact(t.name, redact),
                    "schedule": t.schedule,
                    "prompt": _maybe_redact(t.prompt, redact),
                    "enabled": t.enabled,
                }
                for t in (tasks or [])
            ],
        }
        out_path.write_text(
            json.dumps(payload, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
        return [out_path]

    if fmt_lower == "jsonl":
        out_path.parent.mkdir(parents=True, exist_ok=True)
        with out_path.open("w", encoding="utf-8") as fh:
            for session in sessions:
                record = _session_to_export_dict(
                    session, include_tools=include_tools, redact=redact
                )
                fh.write(json.dumps(record, ensure_ascii=False) + "\n")
        return [out_path]

    raise ValueError(f"Unsupported export format: {fmt!r}. Expected 'md', 'json', or 'jsonl'.")
