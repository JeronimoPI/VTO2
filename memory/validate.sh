#!/usr/bin/env bash
# Pre-release validation (no release is created).
# 1) checks that GitHub branch VideoTakeOff contains the local code (= "Save to GitHub" done)
# 2) starts "VTO — Pre-release validation" on VideoTakeOff and reports the run + per-job result.
# Usage: GH_TOKEN=<connector token> bash /app/memory/validate.sh
set -euo pipefail
: "${GH_TOKEN:?GH_TOKEN missing: fetch the GitHub connector access token first}"
OWNER=JeronimoPI; REPO=VTO2; BRANCH=VideoTakeOff
API="https://api.github.com/repos/$OWNER/$REPO"
gh() { curl -sf -H "Authorization: Bearer $GH_TOKEN" -H "Accept: application/vnd.github+json" "$@"; }

LOCAL=$(git -C /app rev-parse HEAD)
REMOTE=$(gh "$API/branches/$BRANCH" | python3 -c "import sys,json;print(json.load(sys.stdin)['commit']['sha'])")
STATUS=$( (gh "$API/compare/$LOCAL...$REMOTE" 2>/dev/null || echo '{}') | python3 -c "import sys,json;print(json.load(sys.stdin).get('status',''))")
if [ "$LOCAL" != "$REMOTE" ] && ! echo "$STATUS" | grep -qE "identical|ahead"; then
  echo "STOP: local HEAD $LOCAL is not on GitHub branch $BRANCH ($REMOTE). Ask the user to click 'Save to GitHub' first."
  exit 2
fi
START=$(date -u -d '-2 min' +%Y-%m-%dT%H:%M:%SZ)
gh -X POST "$API/actions/workflows/validate.yml/dispatches" -d "{\"ref\":\"$BRANCH\"}" >/dev/null
echo "Validation started for $BRANCH @ ${REMOTE:0:10}"
RUN=""
for _ in $(seq 1 20); do
  sleep 5
  RUN=$(gh "$API/actions/workflows/validate.yml/runs?per_page=5" | python3 -c "
import sys,json
r=[x for x in json.load(sys.stdin)['workflow_runs'] if x['head_sha']=='$REMOTE' and x['created_at']>='$START']
print(r[0]['id'] if r else '')")
  [ -n "$RUN" ] && break
done
[ -z "$RUN" ] && { echo "STOP: run did not appear"; exit 5; }
echo "$RUN" > /tmp/vto_validate_run
echo "Run: https://github.com/$OWNER/$REPO/actions/runs/$RUN  commit $REMOTE"
