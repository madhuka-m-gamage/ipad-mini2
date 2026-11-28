# CLAUDE.md

Follow [AGENTS.md](AGENTS.md) — its hard rules apply to Claude Code without exception.

## Claude Code specifics

- Agent branch: `staging-claude`. Task branches: `claude/<task>`.
- Each task: `git fetch origin`, new worktree from `origin/staging`, merge `origin/staging` into
  `staging-claude` before pushing.
- Push with `git push origin HEAD:staging-claude` (never `--force`), then
  `gh pr create --base staging --head staging-claude`.
- Never push to `main` or `staging`, and never merge into `staging` by hand (CI auto-merges it). Never edit repo
  settings (write them into `github-settings-commands.sh` instead).
- Merging into `main`: after a PR into `staging` merges, open (or reuse) the `staging` → `main` PR and ask the owner
  in chat whether to merge it. Only after an explicit yes for that PR, and with all checks green, run
  `gh pr merge <N> --merge` (merge commit only, never squash/rebase/`--admin`). One approval covers one merge.
- CI's auto-merge into `staging` uses `GITHUB_TOKEN`, which doesn't trigger workflows, so an already-open
  `staging` → `main` PR gets no checks for the new head. Before asking, run `gh pr close <N> && gh pr reopen <N>`
  (or open a fresh PR) so `lint`, `test`, `build` and `check-source-branch` run on the current head.
- Checks: `.venv/bin/ruff check .` and `.venv/bin/pytest -v`.
