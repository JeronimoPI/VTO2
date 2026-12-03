#!/bin/bash
KEY="sk-emergent-eFb70A435Ce576727C"; BASE="${INTEGRATION_PROXY_URL:-https://integrations.emergentagent.com}"
T=$(curl -s -X POST "${BASE%/}/connectors/v2/access-token" -H "Authorization: Bearer $KEY" -H "Content-Type: application/json" -d '{"connection_id":"18cef014-1660-4b9b-afa3-6c292d0a7215"}' | python3 -c "import sys,json;print(json.load(sys.stdin).get('access_token',''),end='')")
R=$(curl -s -H "Authorization: Bearer $T" -H "Accept: application/vnd.github+json" "https://api.github.com/repos/JeronimoPI/VTO2/actions/workflows/release.yml/runs?per_page=1")
ID=$(echo "$R" | python3 -c "import sys,json;r=json.load(sys.stdin)['workflow_runs'];print(r[0]['id'] if r else '',end='')")
[ -z "$ID" ] && { echo "no release run yet"; exit 0; }
echo "$R" | python3 -c "import sys,json;r=json.load(sys.stdin)['workflow_runs'][0];print('RUN', r['id'], r['status'], r['conclusion'], r['created_at'])"
curl -s -H "Authorization: Bearer $T" -H "Accept: application/vnd.github+json" "https://api.github.com/repos/JeronimoPI/VTO2/actions/runs/$ID/jobs?per_page=50" | python3 -c "
import sys,json
for j in json.load(sys.stdin)['jobs']:
    bad=[s['name'] for s in j.get('steps',[]) if s.get('conclusion')=='failure']
    print(' ', j['name'][:60].ljust(60), j['status'], j['conclusion'], ('FAILED STEP: '+', '.join(bad)) if bad else '')"
