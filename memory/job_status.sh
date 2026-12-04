#!/bin/bash
# Usage: bash /app/memory/job_status.sh <job_id>...  (steps of single jobs; more reliable than run/jobs)
source <(sed -n 2,3p /app/memory/gh_status.sh)
for id in "$@"; do
  curl -s -m 15 -H "Authorization: Bearer $T" "https://api.github.com/repos/JeronimoPI/VTO2/actions/jobs/$id" | python3 -c "
import sys,json
try: j=json.load(sys.stdin)
except Exception: print('  $id: api error'); sys.exit()
if 'name' not in j: print('  $id:', j.get('message')); sys.exit()
st=j.get('steps',[])
cur=[s['name'] for s in st if s['status']=='in_progress']
done=sum(1 for s in st if s['status']=='completed')
bad=[s['name'] for s in st if s.get('conclusion')=='failure']
print(' ',j['name'][:30].ljust(30),j['status'],j['conclusion'],f'{done}/{len(st)} steps','NOW:'+','.join(cur) if cur else '','FAILED:'+','.join(bad) if bad else '')"
done
