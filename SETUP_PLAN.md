# SETUP_PLAN.md

## Inputs
- Repo: `madhuka-m-gamage/ipad-mini2` (visibility: `public`, plan: `free`)
- Project type and framework: Local Ubuntu companion server & ES5 web app hub, `Python 3.11+ / aiohttp` (Chrome CDP, `yt-dlp`, GStreamer/PipeWire, `xdg-desktop-portal`, `libimobiledevice`)
- Code starts in: `Antigravity folder` (`/home/madhuka/Antigravity Projects/ipad-mini2-work`, pushed and synced across `main`, `staging`, and `staging-antigravity`)
- Agents: `Claude Code + Antigravity`
- Secrets (names only): `None required` (runtime configuration uses CLI flags `--host-ip`, `--http-port`, `--https-port`, `--cdp-port`, `--data-dir`; no API keys or secrets needed)
- Hosting: `Local Ubuntu host (LAN / USB)` — cloud hosting (e.g., Vercel) is N/A because the hub requires local USB `libimobiledevice`, Google Chrome, `yt-dlp`, and Wayland PipeWire access
- Domains: `N/A — local LAN URLs` (`http://<lan-ip>:8080` onboarding, `https://<lan-ip>:8443` HTTPS companion hub)
- CI before auto-merge: `lint`, `test` (`pytest -v`), `build` (`python -m build` / editable install)

## Branches
- `main`: production (created, default branch, protected by the `protect-main` ruleset). Only PRs from `staging`, merged with "Create a merge commit" by the owner, or by Claude Code after the owner approves that merge in chat.
- `staging`: pre-production (created; protected by the `protect-staging` ruleset). Only PRs from `staging-claude` / `staging-antigravity`, merged automatically after CI passes.
- `staging-claude`: Claude Code (created). Task branches `claude/<task>`.
- `staging-antigravity`: Antigravity (already created and pushed). Task branches `antigravity/<task>`.
- Every task: fresh worktree cut from `origin/staging`; update the agent branch from `staging` first.

## Claude Code builds
1. [x] Branches `main` and `staging` (already created and synced with initial code); [x] create `staging-claude`.
2. [x] `README.md`, `docs/WORKFLOW.md`, `CLAUDE.md`, `AGENTS.md` (never push to `main` or `staging`, never force-push, never change repo settings, never commit secrets).
3. [x] `.github/workflows`: `ci-and-auto-merge.yml` (lint + test + build, then `gh pr merge --merge`), `main-only-from-staging.yml` (`check-source-branch`), `main-push-alarm.yml`.
4. [x] `scripts/vercel-ignore-build.sh`: skipped, N/A for local-only Ubuntu host (noted in `docs/WORKFLOW.md`).
5. [x] `.env.example` (names only — currently none required) and [x] `.gitignore` covering `.env*` (already added).
6. [x] `github-settings-commands.sh`: allow auto-merge, `protect-main` and `protect-staging` rulesets.
7. [x] PR into `staging` (#1, merged), then a `staging`-to-`main` PR for the owner (#2). Never merge into `main`.

## Antigravity builds
1. [x] Push existing code to `staging-antigravity`; [x] open PR into `staging` (#3, merged).
2. [x] `PROJECT_STATUS.md`: what the app does, what is built, what is next, how to run it, env var names.

## Owner does
1. [x] Create the empty repo (`madhuka-m-gamage/ipad-mini2`); [x] add it to the Claude project, install the Claude GitHub App.
2. [x] Run `github-settings-commands.sh` with `gh` signed in.
3. [x] Hosting: N/A (runs locally on Ubuntu via `./scripts/start_hub.sh`; no cloud domain/env var import needed).
4. [x] Check the `staging` preview/tests, merge `staging` to `main` with a merge commit (#2).
