# codex-chat-migrator

Inspect, export, and losslessly merge local Codex CLI/App chat sessions, rollout JSONL logs, and task records across machines.

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Python 3.9+](https://img.shields.io/badge/python-3.9+-blue.svg)](https://www.python.org/)

## Why

When switching workstations or archiving coding sessions, Codex stores conversation rollouts across `session_index.jsonl`, nested `sessions/YYYY/MM/DD/rollout-*.jsonl` files, `archived_sessions/`, and `automations/`. Manually copying folders risks overwriting existing conversations or breaking workspace paths.

`codex-chat-migrator` provides a zero-dependency Python CLI to:

- **Inspect** local Codex directories (session counts, models, date spans, token usage, and automation tasks).
- **Export** sessions to readable **Markdown** (with YAML frontmatter and an `INDEX.md`), normalized **JSON**, or **JSONL**, with optional date/keyword filtering and automatic secret/path redaction.
- **Losslessly Merge** a source Codex directory into a target Codex directory without deleting existing history—handling deduplication, conflict policies (`skip`, `rename`, `overwrite`), workspace `cwd` path rewriting, and dry-run previews.

## Installation

```bash
pip install -e .
```

Or run directly without installation:

```bash
PYTHONPATH=src python3 -m codex_chat_migrator --help
```

## Quick Start

### 1. Inspect a Codex directory

```bash
codex-chat-migrator inspect examples/sample_codex_home
codex-chat-migrator inspect examples/sample_codex_home --json
```

### 2. Export sessions to Markdown, JSON, or JSONL

```bash
# Export all sessions to Markdown with an index and redacted paths/secrets
codex-chat-migrator export examples/sample_codex_home \
  --out ./exported_md \
  --format md \
  --include-tools \
  --redact

# Export matching sessions since a given date to JSON
codex-chat-migrator export examples/sample_codex_home \
  --out ./exported.json \
  --format json \
  --since 2026-12-01 \
  --query "refactor"
```

### 3. Losslessly merge two Codex directories

```bash
# Preview the merge first
codex-chat-migrator merge \
  examples/sample_merge_source \
  ./target_codex_copy \
  --rewrite-cwd "/Users/old-dev/workspace=/Users/new-dev/workspace" \
  --dry-run

# Execute the merge and save a JSON report
codex-chat-migrator merge \
  examples/sample_merge_source \
  ./target_codex_copy \
  --on-conflict skip \
  --rewrite-cwd "/Users/old-dev/workspace=/Users/new-dev/workspace" \
  --report merge-report.json
```

## Supported Storage Layout

`codex-chat-migrator` reads standard Codex local directory layouts:

```text
<codex_home>/
├── session_index.jsonl
├── sessions/
│   └── YYYY/MM/DD/
│       └── rollout-<timestamp>-<id>.jsonl
├── archived_sessions/
│   └── rollout-<timestamp>-<id>.jsonl
└── automations/
    └── <task>.json
```

## Configuration & Options

| Flag | Command | Description |
| --- | --- | --- |
| `--format md\|json\|jsonl` | `export` | Output format (default: `md`) |
| `--since YYYY-MM-DD` | `export` | Include sessions updated on or after this date |
| `--until YYYY-MM-DD` | `export` | Include sessions updated on or before this date |
| `--query TEXT` | `export` | Case-insensitive substring filter across title and messages |
| `--include-tools` | `export` | Include tool/function call blocks in Markdown output |
| `--redact` | `export` | Redact common API tokens and local user home paths |
| `--on-conflict skip\|rename\|overwrite` | `merge` | Strategy when a session ID already exists in target (default: `skip`) |
| `--rewrite-cwd OLD=NEW` | `merge` | Rewrite workspace `cwd` prefix in copied rollout files (repeatable) |
| `--dry-run` | `merge` | Compute merge plan without modifying target files |

## Running Tests

```bash
pytest -v
```

---

## 中文说明

`codex-chat-migrator` 是一个零第三方运行时依赖的开源工具，用于在多台设备之间**盘点、导出和无损合并**本地 Codex 聊天会话与任务记录。

### 核心能力

1. **会话盘点（`inspect`）**：解析 `session_index.jsonl`、`sessions/`、`archived_sessions/` 与 `automations/`，统计会话数量、模型、时间范围与 Token 消耗。
2. **多格式导出（`export`）**：支持导出为带目录索引（`INDEX.md`）的 Markdown 文档、结构化 JSON 或 JSONL，支持按日期/关键词过滤，并内置 `--redact` 选项自动脱敏常见密钥与本机路径。
3. **无损迁移合并（`merge`）**：将旧设备中的 Codex 会话增量合并到新设备目录，保留目标端已有记录不覆盖，支持冲突策略（`skip`/`rename`/`overwrite`）、工作目录前缀替换（`--rewrite-cwd`）与 `--dry-run` 演练模式。

### 快速示例

```bash
# 查看示例目录中的会话概览
codex-chat-migrator inspect examples/sample_codex_home

# 导出为 Markdown 并开启脱敏
codex-chat-migrator export examples/sample_codex_home --out ./out_md --format md --redact

# 演练将源目录无损合并至目标目录
codex-chat-migrator merge examples/sample_merge_source ./target_codex --dry-run
```

## License

MIT License. Copyright (c) 2026 altman-chen.
