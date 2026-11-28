# AGENTS.md

Rules for every coding agent (Claude Code, Antigravity, others) working in this repo.
Full flow: [docs/WORKFLOW.md](docs/WORKFLOW.md).

## Hard rules

- Never push to `main` or `staging`. Push only to your agent branch (`staging-claude` / `staging-antigravity`)
  or your task branches (`claude/<task>`, `antigravity/<task>`).
- Never force-push.
- Never merge into `main` on your own. The only exception is Claude Code, which may merge a `staging` → `main`
  PR after the owner approves that specific merge in chat (see [CLAUDE.md](CLAUDE.md)).
- Never change repository settings, rulesets, secrets or GitHub Apps. Put needed changes in
  `github-settings-commands.sh` or a checklist for the owner.
- Never commit secrets. `.env*` is gitignored; `.env.example` holds names only.

## Every task

- Start from a fresh worktree cut from `origin/staging`, and update your agent branch from `staging` first.
- Before opening a PR, run `ruff check .` and `pytest -v`.
- Open PRs from your agent branch into `staging`; CI auto-merges them when lint, test and build pass.

## Project notes

- Python 3.11+, aiohttp, src layout (`src/ipad_hub`), tests in `tests/`.
- Browser code in `src/ipad_hub/static/` must stay strict ES5 for iOS 12 Safari; a test guards this.
- No env vars; configuration is CLI flags (`--host-ip`, `--http-port`, `--https-port`, `--cdp-port`, `--data-dir`).
