import sys, yaml, re, os, subprocess, tempfile
W = "/app/.github/workflows"
docs = {}
for f in sorted(os.listdir(W)):
    with open(os.path.join(W, f)) as fh:
        docs[f] = yaml.safe_load(fh)
    print("PARSE OK", f)
rel = docs["release.yml"]
on = rel[True] if True in rel else rel["on"]
print("release triggers:", on)
assert on["push"]["tags"] == ["v*.*.*"]
assert on["workflow_dispatch"]["inputs"]["version"]["required"] is True
assert rel["permissions"]["contents"] == "write"
jobs = rel["jobs"]
pairs = {"macos-intel": "build-macos-intel.yml", "macos-apple-silicon": "build-macos-apple-silicon.yml", "windows": "build-windows.yml"}
uploads = {}
groups = set()
for job, wf in pairs.items():
    j = jobs[job]
    assert j["uses"] == f"./.github/workflows/{wf}", j
    assert j["secrets"] == "inherit"
    assert "version" in j["with"]
    assert j["needs"] == "prepare"
    d = docs[wf]
    o = d[True] if True in d else d["on"]
    assert "tags" not in (o.get("push") or {}), wf
    assert o["push"].get("branches"), wf
    assert "version" in o["workflow_call"]["inputs"], wf
    groups.add(d["concurrency"]["group"].split("${{")[0])
    steps = d["jobs"]["build"]["steps"]
    names = [s.get("name", s.get("uses", "")) for s in steps]
    ti = next(i for i, n in enumerate(names) if "unit test" in n)
    bi = next(i for i, n in enumerate(names) if "Write build info" in n)
    assert bi == ti + 1, (wf, names)
    run = steps[bi]["run"]
    assert "inputs.version" in run and "write_build_info.py" in run and "VTO_VERSION" in run and "-dev.${{ github.run_number }}" in run
    for s in steps:
        if s.get("uses", "").startswith("actions/upload-artifact") and "selftest" not in s["with"]["name"]:
            uploads[s["with"]["name"]] = os.path.basename(s["with"]["path"])
print("concurrency prefixes:", groups)
assert len(groups) == 3
print("uploads:", uploads)
pub = jobs["publish"]
assert set(pub["needs"]) == {"prepare", "macos-intel", "macos-apple-silicon", "windows"}
collect = next(s for s in pub["steps"] if s.get("name") == "Collect installers")["run"]
for m in re.finditer(r"cp dl/([^/]+)/(\S+)", collect):
    name, file = m.group(1), m.group(2)
    assert uploads.get(name) == file, (name, file, uploads)
    print("artifact match", name, file)
win = docs["build-windows.yml"]["jobs"]["build"]["steps"]
assert any("/DMyAppVersion=$env:VTO_VERSION" in (s.get("run") or "") for s in win)
# macOS: does the dmg build rename produce the uploaded file?
for wf in ("build-macos-intel.yml", "build-macos-apple-silicon.yml"):
    d = docs[wf]["jobs"]["build"]
    print(wf, "ARCH", d["env"]["ARCH"])
validate = next(s for s in jobs["prepare"]["steps"] if s.get("name") == "Validate version")["run"]
open("/tmp/rel/validate.sh", "w").write(validate)
print("ALL WORKFLOW CHECKS OK")
