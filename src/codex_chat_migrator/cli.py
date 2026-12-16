"""Command-line interface for codex-chat-migrator."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import List, Optional, Tuple

from . import __version__
from .exporter import export_sessions, filter_sessions
from .migrator import merge_codex_homes
from .parser import load_codex_home


def _parse_rewrite_args(items: Optional[List[str]]) -> List[Tuple[str, str]]:
    pairs: List[Tuple[str, str]] = []
    for item in items or []:
        if "=" not in item:
            raise argparse.ArgumentTypeError(
                f"Invalid --rewrite-cwd value {item!r}; expected OLD_PREFIX=NEW_PREFIX"
            )
        old_prefix, new_prefix = item.split("=", 1)
        if not old_prefix:
            raise argparse.ArgumentTypeError("--rewrite-cwd OLD_PREFIX must not be empty")
        pairs.append((old_prefix, new_prefix))
    return pairs


def _cmd_inspect(args: argparse.Namespace) -> int:
    codex_dir = Path(args.codex_dir).expanduser()
    if not codex_dir.is_dir():
        print(f"Error: directory not found: {codex_dir}", file=sys.stderr)
        return 2

    sessions, tasks = load_codex_home(codex_dir, include_archived=not args.no_archived)
    total_messages = sum(len(s.messages) for s in sessions)
    total_tokens = sum(s.token_usage.total_tokens for s in sessions)
    models = sorted({s.model for s in sessions if s.model})

    summary = {
        "codex_dir": str(codex_dir),
        "session_count": len(sessions),
        "archived_count": sum(1 for s in sessions if s.archived),
        "task_count": len(tasks),
        "total_messages": total_messages,
        "total_tokens": total_tokens,
        "models": models,
        "sessions": [
            {
                "id": s.session_id,
                "title": s.title,
                "updated_at": s.updated_at,
                "model": s.model,
                "messages": len(s.messages),
                "archived": s.archived,
            }
            for s in sessions
        ],
    }

    if args.json:
        print(json.dumps(summary, indent=2, ensure_ascii=False))
        return 0

    print(f"Codex Directory : {codex_dir}")
    print(f"Sessions        : {summary['session_count']} (archived: {summary['archived_count']})")
    print(f"Automations     : {summary['task_count']}")
    print(f"Total Messages  : {summary['total_messages']}")
    print(f"Total Tokens    : {summary['total_tokens']}")
    print(f"Models          : {', '.join(models) if models else 'n/a'}")
    if sessions:
        print("\nRecent Sessions:")
        for s in sessions[: args.limit]:
            flag = " [archived]" if s.archived else ""
            date = (s.updated_at or s.created_at or "undated")[:10]
            print(f"  - {date} | {s.session_id[:12]} | {s.title}{flag} ({len(s.messages)} msgs)")
    return 0


def _cmd_export(args: argparse.Namespace) -> int:
    codex_dir = Path(args.codex_dir).expanduser()
    if not codex_dir.is_dir():
        print(f"Error: directory not found: {codex_dir}", file=sys.stderr)
        return 2

    sessions, tasks = load_codex_home(codex_dir, include_archived=not args.no_archived)
    filtered = filter_sessions(
        sessions,
        since=args.since,
        until=args.until,
        query=args.query,
        session_id=args.session_id,
    )

    written = export_sessions(
        filtered,
        out_path=Path(args.out).expanduser(),
        fmt=args.format,
        include_tools=args.include_tools,
        redact=args.redact,
        tasks=tasks,
    )
    print(f"Exported {len(filtered)} session(s) -> {len(written)} file(s) at {args.out}")
    return 0


def _cmd_merge(args: argparse.Namespace) -> int:
    source_dir = Path(args.source_dir).expanduser()
    target_dir = Path(args.target_dir).expanduser()
    rewrites = _parse_rewrite_args(args.rewrite_cwd)

    report = merge_codex_homes(
        source_dir=source_dir,
        target_dir=target_dir,
        on_conflict=args.on_conflict,
        cwd_rewrites=rewrites,
        dry_run=args.dry_run,
    )

    if args.report:
        report_path = Path(args.report).expanduser()
        report_path.parent.mkdir(parents=True, exist_ok=True)
        report_path.write_text(
            json.dumps(report.to_dict(), indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )

    mode = "DRY-RUN" if report.dry_run else "APPLIED"
    print(f"Merge [{mode}] ({report.on_conflict}):")
    print(f"  Copied sessions      : {len(report.copied_sessions)}")
    print(f"  Skipped sessions     : {len(report.skipped_sessions)}")
    print(f"  Renamed sessions     : {len(report.renamed_sessions)}")
    print(f"  Overwritten sessions : {len(report.overwritten_sessions)}")
    print(f"  Index entries added  : {report.index_entries_added}")
    print(f"  Automations copied   : {len(report.copied_automations)}")
    print(f"  CWD rewrites applied : {report.cwd_rewrites_applied}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="codex-chat-migrator",
        description="Inspect, export, and losslessly merge local Codex sessions and tasks.",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    p_inspect = sub.add_parser("inspect", help="Inspect a Codex home directory")
    p_inspect.add_argument("codex_dir", help="Path to Codex home directory")
    p_inspect.add_argument("--json", action="store_true", help="Output JSON summary")
    p_inspect.add_argument("--no-archived", action="store_true", help="Exclude archived sessions")
    p_inspect.add_argument("--limit", type=int, default=20, help="Max sessions to display")
    p_inspect.set_defaults(func=_cmd_inspect)

    p_export = sub.add_parser("export", help="Export sessions to Markdown, JSON, or JSONL")
    p_export.add_argument("codex_dir", help="Path to Codex home directory")
    p_export.add_argument("--out", required=True, help="Output directory (md) or file (json/jsonl)")
    p_export.add_argument(
        "--format", choices=["md", "json", "jsonl"], default="md", help="Export format"
    )
    p_export.add_argument("--since", help="Filter sessions updated on/after YYYY-MM-DD")
    p_export.add_argument("--until", help="Filter sessions updated on/before YYYY-MM-DD")
    p_export.add_argument("--query", help="Case-insensitive text search filter")
    p_export.add_argument("--session-id", help="Export only a specific session ID")
    p_export.add_argument("--no-archived", action="store_true", help="Exclude archived sessions")
    p_export.add_argument("--include-tools", action="store_true", help="Include tool call records")
    p_export.add_argument(
        "--redact", action="store_true", help="Redact common API tokens and local user paths"
    )
    p_export.set_defaults(func=_cmd_export)

    p_merge = sub.add_parser("merge", help="Losslessly merge source Codex directory into target")
    p_merge.add_argument("source_dir", help="Source Codex directory")
    p_merge.add_argument("target_dir", help="Target Codex directory")
    p_merge.add_argument(
        "--on-conflict",
        choices=["skip", "rename", "overwrite"],
        default="skip",
        help="How to handle duplicate session IDs (default: skip)",
    )
    p_merge.add_argument(
        "--rewrite-cwd",
        action="append",
        help="Rewrite workspace cwd prefix OLD=NEW (repeatable)",
    )
    p_merge.add_argument("--dry-run", action="store_true", help="Preview merge without writing")
    p_merge.add_argument("--report", help="Write JSON merge report to path")
    p_merge.set_defaults(func=_cmd_merge)

    return parser


def main(argv: Optional[List[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
