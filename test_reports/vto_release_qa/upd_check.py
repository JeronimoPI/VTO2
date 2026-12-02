import os, sys
sys.path.insert(0, os.getcwd())
from vto import updates, version
res = []
def check(n, c, x=""):
    res.append(c); print(("PASS " if c else "FAIL ") + n, x)
r = updates.check_for_update("0.0.1", "cli/cli")
check("cli/cli newer release", bool(r) and r["download_url"].startswith("https://"), str(r and {k: r[k] for k in ('tag','download_url','asset_name')}))
r2 = updates.check_for_update("999.0.0", "cli/cli")
check("cli/cli not newer than 999", r2 is None)
try:
    updates.fetch_latest("octocat/Hello-World"); check("hello-world raises", False)
except updates.UpdateUnavailable as e:
    check("hello-world privé", "privé" in str(e), str(e))
try:
    updates.fetch_latest(""); check("no repo raises", False)
except updates.UpdateUnavailable as e:
    check("no repo (dev) raises", "ontwikkelversie" in str(e), str(e))
check("win", updates.asset_keyword("win32", "AMD64") == "Windows-Setup")
check("arm", updates.asset_keyword("darwin", "arm64") == "macOS-AppleSilicon")
check("intel", updates.asset_keyword("darwin", "x86_64") in ("macOS-Intel", "macOS-AppleSilicon"))
check("linux", updates.asset_keyword("linux", "x86_64") == "")
assets = [{"name": "VTO-1.2.3-macOS-Intel.dmg", "browser_download_url": "I"},
          {"name": "VTO-1.2.3-macOS-AppleSilicon.dmg", "browser_download_url": "A"},
          {"name": "VTO-1.2.3-Windows-Setup.exe", "browser_download_url": "W"},
          {"name": "SHA256SUMS.txt", "browser_download_url": "S"}]
d = {"tag_name": "v1.2.3", "html_url": "PAGE", "assets": assets}
for kw, exp in (("macOS-Intel", "I"), ("macOS-AppleSilicon", "A"), ("Windows-Setup", "W"), ("", "PAGE"), ("Nope", "PAGE")):
    check(f"parse_release {kw!r}", updates.parse_release(d, kw)["download_url"] == exp)
check("parse_release no assets", updates.parse_release({"tag_name": "v1.0.0", "html_url": "P"}, "Windows-Setup")["download_url"] == "P")
iv = version.is_newer
cases = [("v1.2.3", "1.2.3-dev.7", True), ("v1.2.3", "1.2.3", False), ("v1.2.4", "1.2.3", True), ("v1.10.0", "1.9.9", True),
         ("v1.2.3", "1.2.4-dev.1", False), ("garbage", "0.0.1", False), ("v2.0.0", "garbage", True)]
for c, cur, exp in cases:
    check(f"is_newer({c},{cur})", iv(c, cur) == exp, str(iv(c, cur)))
print("RESULT", sum(res), "/", len(res))
