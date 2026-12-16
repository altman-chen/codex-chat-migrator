# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [0.1.0] - 2026-12-16

### Added
- Parser for Codex local storage (`session_index.jsonl`, `sessions/YYYY/MM/DD/rollout-*.jsonl`, `archived_sessions/`, and `automations/`).
- Exporters for Markdown (with YAML frontmatter, optional tool-call details, and `INDEX.md`), normalized JSON, and JSONL.
- Optional secret and local home-path redaction (`--redact`) during export.
- Lossless `merge` command with session deduplication, conflict policies (`skip`, `rename`, `overwrite`), workspace `cwd` prefix rewriting (`--rewrite-cwd`), dry-run mode, and migration reports.
- CLI (`codex-chat-migrator`) with `inspect`, `export`, and `merge` subcommands.
- Synthetic example dataset and pytest test suite.
