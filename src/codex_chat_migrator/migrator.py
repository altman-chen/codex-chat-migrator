"""Lossless merge engine for combining two Codex home directories."""

from __future__ import annotations

import json
import shutil
import uuid
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from .models import MergeReport
from .parser import parse_rollout_file, parse_session_index


def _rewrite_rollout_lines(
    src_file: Path,
    cwd_rewrites: List[Tuple[str, str]],
    new_session_id: Optional[str] = None,
) -> Tuple[str, int]:
    """Read a rollout JSONL file, optionally rewriting cwd prefixes and session ID."""
    rewritten_lines: List[str] = []
    rewrite_count = 0

    with src_file.open("r", encoding="utf-8", errors="replace") as fh:
        for line in fh:
            raw = line.strip()
            if not raw:
                continue
            try:
                obj = json.loads(raw)
            except json.JSONDecodeError:
                rewritten_lines.append(raw)
                continue

            if isinstance(obj, dict):
                payload = obj.get("payload")
                if isinstance(payload, dict):
                    if new_session_id and obj.get("type") == "session_meta":
                        if "id" in payload:
                            payload["id"] = new_session_id
                        if "session_id" in payload:
                            payload["session_id"] = new_session_id
                    if cwd_rewrites and isinstance(payload.get("cwd"), str):
                        cwd_val = payload["cwd"]
                        for old_prefix, new_prefix in cwd_rewrites:
                            if cwd_val.startswith(old_prefix):
                                payload["cwd"] = new_prefix + cwd_val[len(old_prefix) :]
                                rewrite_count += 1
                                break
            rewritten_lines.append(json.dumps(obj, ensure_ascii=False))

    return "\n".join(rewritten_lines) + ("\n" if rewritten_lines else ""), rewrite_count


def _collect_rollouts(codex_dir: Path) -> Dict[str, Tuple[Path, Path]]:
    """Return mapping of session_id -> (absolute_path, relative_path_under_codex_dir)."""
    found: Dict[str, Tuple[Path, Path]] = {}
    for subdir, archived in (("sessions", False), ("archived_sessions", True)):
        root = codex_dir / subdir
        if not root.is_dir():
            continue
        for path in sorted(root.rglob("*.jsonl")):
            session = parse_rollout_file(path, archived=archived)
            found[session.session_id] = (path, path.relative_to(codex_dir))
    return found


def merge_codex_homes(
    source_dir: Path,
    target_dir: Path,
    on_conflict: str = "skip",
    cwd_rewrites: Optional[List[Tuple[str, str]]] = None,
    dry_run: bool = False,
) -> MergeReport:
    """Losslessly merge sessions, session_index.jsonl, and automations from source into target."""
    if on_conflict not in ("skip", "rename", "overwrite"):
        raise ValueError(
            f"Invalid on_conflict policy: {on_conflict!r}. Must be 'skip', 'rename', or 'overwrite'."
        )

    rewrites = cwd_rewrites or []
    report = MergeReport(
        source_dir=str(source_dir),
        target_dir=str(target_dir),
        dry_run=dry_run,
        on_conflict=on_conflict,
    )

    if not source_dir.is_dir():
        raise FileNotFoundError(f"Source directory does not exist: {source_dir}")

    if not dry_run:
        target_dir.mkdir(parents=True, exist_ok=True)

    source_rollouts = _collect_rollouts(source_dir)
    target_rollouts = _collect_rollouts(target_dir) if target_dir.is_dir() else {}

    source_index = parse_session_index(source_dir / "session_index.jsonl")
    target_index = (
        parse_session_index(target_dir / "session_index.jsonl")
        if target_dir.is_dir()
        else {}
    )

    id_remap: Dict[str, str] = {}

    for sid, (src_abs, rel_path) in source_rollouts.items():
        conflict = sid in target_rollouts
        if conflict and on_conflict == "skip":
            report.skipped_sessions.append(sid)
            continue

        new_sid: Optional[str] = None
        dest_rel = rel_path

        if conflict and on_conflict == "rename":
            new_sid = f"{sid}-migrated-{uuid.uuid4().hex[:6]}"
            id_remap[sid] = new_sid
            dest_rel = rel_path.with_name(f"{rel_path.stem}-migrated-{new_sid[-6:]}.jsonl")
            report.renamed_sessions[sid] = new_sid
        elif conflict and on_conflict == "overwrite":
            _, existing_rel = target_rollouts[sid]
            dest_rel = existing_rel
            report.overwritten_sessions.append(sid)
        else:
            report.copied_sessions.append(sid)

        dest_abs = target_dir / dest_rel
        content, count = _rewrite_rollout_lines(src_abs, rewrites, new_session_id=new_sid)
        report.cwd_rewrites_applied += count

        if not dry_run:
            dest_abs.parent.mkdir(parents=True, exist_ok=True)
            dest_abs.write_text(content, encoding="utf-8")

    # Merge session_index.jsonl deterministically without dropping target entries
    merged_index = dict(target_index)
    for sid, entry in source_index.items():
        if sid in report.skipped_sessions:
            continue
        effective_id = id_remap.get(sid, sid)
        if effective_id not in merged_index or sid in report.overwritten_sessions:
            new_entry = dict(entry)
            new_entry["id"] = effective_id
            if effective_id != sid and new_entry.get("thread_name"):
                new_entry["thread_name"] = f"{new_entry['thread_name']} (migrated)"
            merged_index[effective_id] = new_entry
            report.index_entries_added += 1

    if not dry_run and merged_index:
        sorted_entries = sorted(
            merged_index.values(),
            key=lambda item: (str(item.get("updated_at") or ""), str(item.get("id") or "")),
        )
        index_path = target_dir / "session_index.jsonl"
        with index_path.open("w", encoding="utf-8") as fh:
            for item in sorted_entries:
                fh.write(json.dumps(item, ensure_ascii=False) + "\n")

    # Merge automation JSON files without overwriting existing files unless overwrite policy
    src_auto = source_dir / "automations"
    if src_auto.is_dir():
        for auto_file in sorted(src_auto.rglob("*.json")):
            rel = auto_file.relative_to(source_dir)
            dest = target_dir / rel
            if dest.exists() and on_conflict != "overwrite":
                continue
            report.copied_automations.append(str(rel))
            if not dry_run:
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(auto_file, dest)

    return report
