"""Tests for codex-chat-migrator parser, exporter, migrator, and CLI."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

from codex_chat_migrator.cli import main
from codex_chat_migrator.exporter import export_sessions, filter_sessions
from codex_chat_migrator.migrator import merge_codex_homes
from codex_chat_migrator.parser import load_codex_home, redact_text

REPO_ROOT = Path(__file__).resolve().parents[1]
SAMPLE_HOME = REPO_ROOT / "examples" / "sample_codex_home"
SAMPLE_MERGE_SRC = REPO_ROOT / "examples" / "sample_merge_source"


def test_load_codex_home_reads_sessions_archived_and_tasks() -> None:
    sessions, tasks = load_codex_home(SAMPLE_HOME, include_archived=True)
    assert len(sessions) == 3
    assert len(tasks) == 1
    assert tasks[0].task_id == "auto-weekly-deps"

    by_id = {s.session_id: s for s in sessions}
    assert by_id["sess-demo-001"].title == "Refactor CLI Argument Parser"
    assert len(by_id["sess-demo-001"].messages) == 2
    assert len(by_id["sess-demo-001"].tool_calls) == 1
    assert by_id["sess-demo-001"].tool_calls[0].output == "12 passed in 0.14s"
    assert by_id["sess-demo-001"].token_usage.total_tokens == 1160

    assert by_id["sess-demo-002"].messages[0].role == "user"
    assert by_id["sess-demo-arch-003"].archived is True


def test_load_codex_home_can_exclude_archived() -> None:
    sessions, _ = load_codex_home(SAMPLE_HOME, include_archived=False)
    assert len(sessions) == 2
    assert all(not s.archived for s in sessions)


def test_filter_sessions_by_date_and_query() -> None:
    sessions, _ = load_codex_home(SAMPLE_HOME)
    recent = filter_sessions(sessions, since="2026-12-01")
    assert len(recent) == 2

    matched = filter_sessions(sessions, query="backoff")
    assert [s.session_id for s in matched] == ["sess-demo-002"]


def test_redact_text_masks_tokens_and_home_paths() -> None:
    raw = (
        r"key=sk-testdummy1234567890abcd path=/Users/alice/projects/app "
        r"win=C:\Users\bob\code auth=Bearer tok_1234567890abcdef"
    )
    cleaned = redact_text(raw)
    assert "sk-testdummy1234567890abcd" not in cleaned
    assert "[REDACTED_API_KEY]" in cleaned
    assert "/Users/[REDACTED_USER]/projects/app" in cleaned
    assert r"C:\Users\[REDACTED_USER]\code" in cleaned
    assert "[REDACTED_TOKEN]" in cleaned


def test_export_markdown_json_and_jsonl(tmp_path: Path) -> None:
    sessions, tasks = load_codex_home(SAMPLE_HOME)

    md_dir = tmp_path / "md_out"
    written_md = export_sessions(
        sessions, md_dir, fmt="md", include_tools=True, redact=True, tasks=tasks
    )
    assert (md_dir / "INDEX.md").exists()
    assert len(written_md) == 4  # 3 sessions + INDEX.md
    md_contents = "\n".join(p.read_text(encoding="utf-8") for p in written_md)
    assert "/Users/[REDACTED_USER]" in md_contents
    assert "run_tests" in md_contents

    json_file = tmp_path / "export.json"
    export_sessions(sessions, json_file, fmt="json", include_tools=False, redact=True, tasks=tasks)
    data = json.loads(json_file.read_text(encoding="utf-8"))
    assert data["session_count"] == 3
    assert len(data["tasks"]) == 1
    assert all(s["tool_calls"] == [] for s in data["sessions"])

    jsonl_file = tmp_path / "export.jsonl"
    export_sessions(sessions, jsonl_file, fmt="jsonl")
    lines = [line for line in jsonl_file.read_text(encoding="utf-8").splitlines() if line.strip()]
    assert len(lines) == 3


def test_merge_lossless_skip_and_cwd_rewrite(tmp_path: Path) -> None:
    target = tmp_path / "target_codex"
    shutil.copytree(SAMPLE_HOME, target)

    # Dry-run should not write new files
    dry_report = merge_codex_homes(
        source_dir=SAMPLE_MERGE_SRC,
        target_dir=target,
        on_conflict="skip",
        cwd_rewrites=[("/Users/old-dev/workspace", "/Users/new-dev/workspace")],
        dry_run=True,
    )
    assert dry_report.copied_sessions == ["sess-incoming-004"]
    assert dry_report.cwd_rewrites_applied == 2
    sessions_before, _ = load_codex_home(target)
    assert len(sessions_before) == 3

    # Real merge
    report = merge_codex_homes(
        source_dir=SAMPLE_MERGE_SRC,
        target_dir=target,
        on_conflict="skip",
        cwd_rewrites=[("/Users/old-dev/workspace", "/Users/new-dev/workspace")],
        dry_run=False,
    )
    assert report.copied_sessions == ["sess-incoming-004"]
    assert report.index_entries_added == 1

    sessions_after, _ = load_codex_home(target)
    assert len(sessions_after) == 4
    by_id = {s.session_id: s for s in sessions_after}
    assert by_id["sess-incoming-004"].cwd == "/Users/new-dev/workspace/db-helper"
    assert by_id["sess-incoming-004"].title == "Migrate SQLite Schema Helper"


def test_merge_rename_conflict_policy(tmp_path: Path) -> None:
    target = tmp_path / "target_codex"
    shutil.copytree(SAMPLE_HOME, target)

    # Merge SAMPLE_HOME into itself with rename policy -> duplicates get new IDs
    report = merge_codex_homes(
        source_dir=SAMPLE_HOME,
        target_dir=target,
        on_conflict="rename",
        dry_run=False,
    )
    assert len(report.renamed_sessions) == 3
    sessions_after, _ = load_codex_home(target)
    assert len(sessions_after) == 6


def test_cli_inspect_export_and_merge(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    rc = main(["inspect", str(SAMPLE_HOME), "--json"])
    assert rc == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["session_count"] == 3

    out_json = tmp_path / "cli_out.json"
    rc = main(["export", str(SAMPLE_HOME), "--out", str(out_json), "--format", "json", "--redact"])
    assert rc == 0
    assert out_json.exists()

    target = tmp_path / "cli_target"
    shutil.copytree(SAMPLE_HOME, target)
    report_path = tmp_path / "report.json"
    rc = main(
        [
            "merge",
            str(SAMPLE_MERGE_SRC),
            str(target),
            "--rewrite-cwd",
            "/Users/old-dev/workspace=/Users/new-dev/workspace",
            "--report",
            str(report_path),
        ]
    )
    assert rc == 0
    report_data = json.loads(report_path.read_text(encoding="utf-8"))
    assert report_data["copied_sessions"] == ["sess-incoming-004"]
