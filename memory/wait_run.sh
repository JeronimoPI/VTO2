#!/bin/bash
# Usage: bash wait_run.sh <run_id> [rounds]  -> polls a GitHub Actions run every 55 s
KEY="sk-emergent-eFb70A435Ce576727C"; BASE="${INTEGRATION_PROXY_URL:-https://integrations.emergentagent.com}"
T=$(curl -s -X POST "${BASE%/}/connectors/v2/access-token" -H "Authorization: Bearer $KEY" -H "Content-Type: application/json" -d '{"connection_id":"18cef014-1660-4b9b-afa3-6c292d0a7215"}' | python3 -c "import sys,json;print(json.load(sys.stdin).get('access_token',''),end='')")
for i in $(seq 1 ${2:-5}); do
  s=$(curl -s -H "Authorization: Bearer $T" "https://api.github.com/repos/JeronimoPI/VTO2/actions/runs/$1" | python3 -c "import sys,json;d=json.load(sys.stdin);print(d['status'],d['conclusion'])")
  echo "$(date +%T) $s"; [[ $s == completed* ]] && break; sleep 55
done
curl -s -H "Authorization: Bearer $T" "https://api.github.com/repos/JeronimoPI/VTO2/actions/runs/$1/jobs?per_page=50" | python3 -c "
import sys,json
for j in json.load(sys.stdin)['jobs']:
    bad=[s['name'] for s in j.get('steps',[]) if s.get('conclusion')=='failure']
    print(' ', j['name'][:50].ljust(50), j['status'], j['conclusion'], bad or '')"
