#!/usr/bin/env bash
# One-click VTO release (run by the agent when the user says "release").
# 1) checks that GitHub branch VideoTakeOff contains the local code (= "Save to GitHub" done)
# 2) fast-forwards main to VideoTakeOff (never forces)
# 3) starts "VTO — Release" on main with the given version (default: next patch number)
# 4) waits and reports jobs, assets and the public VTO-releases copy.
# Usage: GH_TOKEN=<connector token> bash /app/memory/release.sh [1.2.3]
set -euo pipefail
: "${GH_TOKEN:?GH_TOKEN missing: fetch the GitHub connector access token first}"
OWNER=JeronimoPI; REPO=VTO2; BRANCH=VideoTakeOff; PUBLIC=VTO-releases
API="https://api.github.com/repos/$OWNER"
gh() { curl -sf -H "Authorization: Bearer $GH_TOKEN" -H "Accept: application/vnd.github+json" "$@"; }
j() { python3 -c "import sys,json;d=json.load(sys.stdin);print($1)"; }

LOCAL=$(git -C /app rev-parse HEAD)
REMOTE=$(gh "$API/$REPO/branches/$BRANCH" | j "d['commit']['sha']")
if [ "$LOCAL" != "$REMOTE" ]; then
  STATUS=$( (gh "$API/$REPO/compare/$LOCAL...$REMOTE" 2>/dev/null || echo '{}') | j "d.get('status','')" 2>/dev/null || true)
  if echo "$STATUS" | grep -qE "identical|ahead"; then
    echo "OK: $BRANCH ($REMOTE) contains local HEAD $LOCAL"
  else
    echo "STOP: local HEAD $LOCAL is not on GitHub branch $BRANCH ($REMOTE). Ask the user to click 'Save to GitHub' first."
    exit 2
  fi
fi

VERSION="${1:-}"
if [ -z "$VERSION" ]; then
  LAST=$(gh "$API/$REPO/tags?per_page=100" | python3 -c "
import sys,json,re
v=[tuple(map(int,m.groups())) for t in json.load(sys.stdin) if (m:=re.match(r'^v(\d+)\.(\d+)\.(\d+)$',t['name']))]
print('.'.join(map(str,max(v))) if v else '0.0.0')")
  VERSION=$(python3 -c "a,b,c='$LAST'.split('.');print(f'{a}.{b}.{int(c)+1}')")
fi
VERSION=${VERSION#v}
if gh "$API/$REPO/git/ref/tags/v$VERSION" >/dev/null 2>&1; then echo "STOP: tag v$VERSION already exists"; exit 3; fi

MAIN=$(gh "$API/$REPO/branches/main" | j "d['commit']['sha']")
if [ "$MAIN" != "$REMOTE" ]; then
  gh -X PATCH "$API/$REPO/git/refs/heads/main" -d "{\"sha\":\"$REMOTE\",\"force\":false}" >/dev/null \
    || { echo "STOP: main cannot be fast-forwarded to $BRANCH (main has commits of its own)"; exit 4; }
  echo "main: ${MAIN:0:10} -> ${REMOTE:0:10}"
else
  echo "main already at ${REMOTE:0:10}"
fi

START=$(date -u -d '-2 min' +%Y-%m-%dT%H:%M:%SZ)  # tolerate clock skew with GitHub
gh -X POST "$API/$REPO/actions/workflows/release.yml/dispatches" -d "{\"ref\":\"main\",\"inputs\":{\"version\":\"$VERSION\"}}" >/dev/null
echo "Release v$VERSION started"
RUN=""
for _ in $(seq 1 20); do
  sleep 5
  RUN=$(gh "$API/$REPO/actions/workflows/release.yml/runs?event=workflow_dispatch&per_page=5" | python3 -c "
import sys,json
r=[x for x in json.load(sys.stdin)['workflow_runs'] if x['head_sha']=='$REMOTE' and x['created_at']>='$START']
print(r[0]['id'] if r else '')")
  [ -n "$RUN" ] && break
done
[ -z "$RUN" ] && { echo "STOP: run did not appear"; exit 5; }
echo "Run: https://github.com/$OWNER/$REPO/actions/runs/$RUN"
echo "$RUN" > /tmp/vto_release_run
for _ in $(seq 1 "${WAIT_ROUNDS:-8}"); do
  ST=$( (gh "$API/$REPO/actions/runs/$RUN" || echo '{}') | j "d.get('status','?')+' '+str(d.get('conclusion'))" 2>/dev/null || echo "?")
  echo "$(date +%T) $ST"; [[ $ST == completed* ]] && break; sleep 30
done
(gh "$API/$REPO/actions/runs/$RUN/jobs" || echo '{"jobs":[]}') | python3 -c "
import sys,json
for x in json.load(sys.stdin)['jobs']: print('  ', x['name'], x['status'], x['conclusion'])"
for R in $REPO $PUBLIC; do
  gh "$API/$R/releases/tags/v$VERSION" 2>/dev/null | python3 -c "import sys,json;d=json.load(sys.stdin);print('$R:',d['html_url'],[a['name'] for a in d['assets']])" || echo "$R: no release v$VERSION (yet)"
done
