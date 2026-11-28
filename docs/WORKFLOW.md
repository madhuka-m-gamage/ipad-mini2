# Workflow

## Branches

| Branch | Role | Who writes to it |
|---|---|---|
| `main` | Production | Only PRs from `staging`, merged with **Create a merge commit** by the owner, or by Claude Code after the owner approves in chat |
| `staging` | Pre-production | Only PRs from `staging-claude` / `staging-antigravity`, auto-merged after CI passes |
| `staging-claude` | Claude Code integration | Claude Code (task branches `claude/<task>`) |
| `staging-antigravity` | Antigravity integration | Antigravity (task branches `antigravity/<task>`) |

## Every task

1. Fetch, then cut a fresh worktree from `origin/staging`:
   `git fetch origin && git worktree add ../wt-<task> -b <agent>/<task> origin/staging`
2. Bring the agent branch up to date with `staging` first (merge `origin/staging` into it).
3. Work and commit on `<agent>/<task>`; run `ruff check .` and `pytest -v` locally.
4. Push the work to the agent branch (`staging-claude` or `staging-antigravity`) — never to `staging` or `main`.
5. Open a PR from the agent branch into `staging`.

## What happens automatically

- **`ci-and-auto-merge.yml`** runs on every PR into `staging` or `main`: `lint` (ruff), `test` (pytest),
  `build` (`python -m build`). For PRs into `staging` from an agent branch, once all three pass it
  merges with `gh pr merge --merge`.
- **`main-only-from-staging.yml`** (`check-source-branch`) fails any PR into `main` whose head isn't `staging`.
- **`main-push-alarm.yml`** opens an `alarm` issue if a push lands on `main` that isn't a
  `Merge pull request #N from madhuka-m-gamage/staging` commit.
- Rulesets (`github-settings-commands.sh`) require the PR flow and passing checks on `main` and `staging`
  and block force-pushes and deletion.

## Releasing

After work lands in `staging`, Claude Code opens (or reuses) the `staging` → `main` PR and asks the owner in chat.
On an explicit yes, with all checks green, it merges with a merge commit (`gh pr merge <N> --merge`).
The owner can also merge it in GitHub. Antigravity and other agents never merge into `main`.

## Hosting

None. The hub runs on the owner's Ubuntu machine (`./scripts/start_hub.sh`) because it needs USB
`libimobiledevice`, Google Chrome, `yt-dlp` and Wayland PipeWire. There is no Vercel project, so no
`vercel-ignore-build.sh`, domains or hosted env vars.
