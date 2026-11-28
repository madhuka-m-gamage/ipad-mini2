#!/usr/bin/env bash
# Owner-only: applies repo settings and branch rulesets. Run once with `gh` signed in as the repo owner.
# Safe to re-run: existing rulesets with the same name are updated.
set -euo pipefail

REPO="${REPO:-madhuka-m-gamage/ipad-mini2}"

# Merge commits only, allow auto-merge, keep agent branches after merge (staging-claude etc. are long-lived).
gh repo edit "$REPO" \
  --enable-merge-commit \
  --enable-squash-merge=false \
  --enable-rebase-merge=false \
  --enable-auto-merge \
  --delete-branch-on-merge=false

# Workflows get read-only tokens by default; the workflows request write only where needed.
gh api -X PUT "repos/$REPO/actions/permissions/workflow" \
  -f default_workflow_permissions=read \
  -F can_approve_pull_request_reviews=false

ruleset_json() {
  local name="$1" branch="$2" checks="$3"
  local contexts
  contexts=$(printf '%s\n' $checks | jq -R '{context: ., integration_id: 15368}' | jq -s .)
  jq -n --arg name "$name" --arg ref "refs/heads/$branch" --argjson checks "$contexts" '{
    name: $name,
    target: "branch",
    enforcement: "active",
    conditions: { ref_name: { include: [$ref], exclude: [] } },
    rules: [
      { type: "deletion" },
      { type: "non_fast_forward" },
      { type: "pull_request", parameters: {
          required_approving_review_count: 0,
          dismiss_stale_reviews_on_push: false,
          require_code_owner_review: false,
          require_last_push_approval: false,
          required_review_thread_resolution: false,
          allowed_merge_methods: ["merge"] } },
      { type: "required_status_checks", parameters: {
          strict_required_status_checks_policy: false,
          required_status_checks: $checks } }
    ]
  }'
}

apply_ruleset() {
  local name="$1" body="$2" id
  id=$(gh api "repos/$REPO/rulesets" --jq ".[] | select(.name == \"$name\") | .id")
  if [ -n "$id" ]; then
    gh api -X PUT "repos/$REPO/rulesets/$id" --input - <<<"$body" >/dev/null
    echo "Updated ruleset $name ($id)"
  else
    gh api -X POST "repos/$REPO/rulesets" --input - <<<"$body" >/dev/null
    echo "Created ruleset $name"
  fi
}

apply_ruleset protect-main "$(ruleset_json protect-main main "lint test build check-source-branch")"
apply_ruleset protect-staging "$(ruleset_json protect-staging staging "lint test build")"

gh api "repos/$REPO/rulesets" --jq '.[] | "\(.name)\t\(.enforcement)"'
