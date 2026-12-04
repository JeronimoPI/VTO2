#!/bin/bash
# Usage: bash /app/memory/run_status.sh <run_id>   (job + step status of any VTO2 run)
source <(sed -n 2,3p /app/memory/gh_status.sh)
API=https://api.github.com/repos/JeronimoPI/VTO2
curl -s -H "Authorization: Bearer $T" "$API/actions/runs/$1" | python3 -c "import sys,json;r=json.load(sys.stdin);print('RUN',r['status'],r['conclusion'])"
for i in 1 2 3 4 5; do J=$(curl -s -H "Authorization: Bearer $T" "$API/actions/runs/$1/jobs"); echo "$J" | grep -q '"jobs"' && break; sleep 3; done
echo "$J" | python3 -c "
import sys,json
for j in json.load(sys.stdin)['jobs']:
    cur=[s['name'] for s in j.get('steps',[]) if s['status']=='in_progress']
    bad=[s['name'] for s in j.get('steps',[]) if s.get('conclusion')=='failure']
    print(' ',j['id'],j['name'][:45].ljust(45),j['status'],j['conclusion'],'NOW:'+','.join(cur) if cur else '','FAILED:'+','.join(bad) if bad else '')"
