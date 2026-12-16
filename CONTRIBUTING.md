# Contributing to codex-chat-migrator

Thank you for your interest in contributing to `codex-chat-migrator`!

## Development Setup

1. Clone the repository and create a virtual environment:
   ```bash
   python3 -m venv .venv
   source .venv/bin/activate
   pip install -e ".[dev]"
   ```
2. Run the test suite:
   ```bash
   pytest
   ```

## Guidelines

- Keep runtime dependencies at zero (Python 3.9+ standard library only) unless there is a strong reason.
- Never commit real personal chat logs, API keys, tokens, or local user paths. Use synthetic fixtures under `examples/` and `tests/`.
- Add unit tests for any new parser behavior, export format, or merge conflict handling.
- Update `CHANGELOG.md` and `README.md` when adding user-facing CLI flags or commands.

## Pull Request Checklist

- [ ] All tests pass with `pytest`
- [ ] Code is compatible with Python 3.9+
- [ ] No real user data or secrets in fixtures or examples
- [ ] Documentation updated for CLI or schema changes
