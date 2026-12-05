"""Usage: python3 push_branch.py <branch> <message> <file>...  -> one commit on top of the branch head (token in /tmp/ght)."""
import base64, json, sys, urllib.request
T = open('/tmp/ght').read().strip(); API = "https://api.github.com/repos/JeronimoPI/VTO2"
def gh(method, path, data=None):
    r = urllib.request.Request(API + path, method=method, data=json.dumps(data).encode() if data else None,
                               headers={"Authorization": "Bearer " + T, "Accept": "application/vnd.github+json"})
    return json.load(urllib.request.urlopen(r))
branch, msg, files = sys.argv[1], sys.argv[2], sys.argv[3:]
head = gh("GET", f"/git/ref/heads/{branch}")["object"]["sha"]
tree = gh("GET", f"/git/commits/{head}")["tree"]["sha"]
import os  # a file missing locally is deleted on the branch
items = [{"path": f, "mode": "100644", "type": "blob",
          "sha": gh("POST", "/git/blobs", {"content": base64.b64encode(open('/app/' + f, "rb").read()).decode(), "encoding": "base64"})["sha"]}
         if os.path.isfile('/app/' + f) else {"path": f, "mode": "100644", "type": "blob", "sha": None}
         for f in files]
t = gh("POST", "/git/trees", {"base_tree": tree, "tree": items})
c = gh("POST", "/git/commits", {"message": msg, "tree": t["sha"], "parents": [head]})
gh("PATCH", f"/git/refs/heads/{branch}", {"sha": c["sha"]})
print(c["sha"])
