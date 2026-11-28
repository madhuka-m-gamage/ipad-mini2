# CLAUDE.md

Follow [AGENTS.md](AGENTS.md) — its hard rules apply to Claude Code without exception.

## Claude Code specifics

- Agent branch: `staging-claude`. Task branches: `claude/<task>`.
- Each task: `git fetch origin`, new worktree from `origin/staging`, merge `origin/staging` into
  `staging-claude` before pushing.
- Push with `git push origin HEAD:staging-claude` (never `--force`), then
  `gh pr create --base staging --head staging-claude`.
- Never push to or merge into `main` or `staging`; never edit repo settings (write them into
  `github-settings-commands.sh` instead).
- Checks: `.venv/bin/ruff check .` and `.venv/bin/pytest -v`.
