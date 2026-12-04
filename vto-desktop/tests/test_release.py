import os
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

from vto import updates, version

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

RELEASE = {
    "tag_name": "v1.3.0",
    "name": "VTO 1.3.0",
    "body": "Nieuw: automatische releases",
    "html_url": "https://github.com/o/r/releases/tag/v1.3.0",
    "assets": [
        {"name": "VTO-1.3.0-macOS-Intel.dmg", "browser_download_url": "https://x/intel.dmg"},
        {"name": "VTO-1.3.0-macOS-AppleSilicon.dmg", "browser_download_url": "https://x/arm.dmg"},
        {"name": "VTO-1.3.0-Windows-Setup.exe", "browser_download_url": "https://x/setup.exe"},
    ],
}


class TestVersion(unittest.TestCase):
    def test_parse(self):
        self.assertEqual(version.parse_version("v1.2.3"), ((1, 2, 3), ()))
        self.assertEqual(version.parse_version("1.2.3-dev.7"), ((1, 2, 3), ("dev", 7)))
        self.assertEqual(version.parse_version("garbage")[1], ("invalid",))

    def test_is_newer(self):
        self.assertTrue(version.is_newer("v1.3.0", "1.2.9"))
        self.assertTrue(version.is_newer("v1.2.3", "1.2.3-dev.5"))
        self.assertFalse(version.is_newer("v1.2.3", "1.2.3"))
        self.assertFalse(version.is_newer("v1.2.2", "1.2.3"))
        self.assertFalse(version.is_newer("v1.10.0", "1.10.0"))
        self.assertTrue(version.is_newer("v1.10.0", "1.9.9"))
        self.assertFalse(version.is_newer("nightly", "1.0.0"))

    def test_source_run_is_dev_build(self):
        with mock.patch.object(version, "_bi", None):
            self.assertTrue(version.get_version().endswith("-dev"))
            self.assertEqual(version.get_repo(), "")
            self.assertIn("ontwikkelversie", version.window_title())

    def test_title_with_build_info(self):
        fake = mock.Mock(VERSION="1.2.3", BUILD_DATE="2026-12-02 10:00 UTC", REPO="o/r", COMMIT="abc")
        with mock.patch.object(version, "_bi", fake):
            t = version.window_title()
            self.assertIn("v1.2.3", t)
            self.assertIn("build 2026-12-02 10:00 UTC", t)
            self.assertTrue(version.is_release())


class TestBuildInfoTool(unittest.TestCase):
    def test_writes_importable_module(self):
        out = os.path.join(tempfile.mkdtemp(), "bi.py")
        r = subprocess.run([sys.executable, os.path.join(ROOT, "tools", "write_build_info.py"),
                            "--version", "v2.0.1", "--repo", "o/r", "--commit", "0123456789abcdef",
                            "--date", "2026-12-02 10:00 UTC", "--out", out], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        ns = {}
        with open(out, encoding="utf-8") as fh:
            exec(fh.read(), ns)
        self.assertEqual((ns["VERSION"], ns["REPO"], ns["COMMIT"], ns["BUILD_DATE"]),
                         ("2.0.1", "o/r", "0123456789ab", "2026-12-02 10:00 UTC"))

    def test_rejects_bad_version(self):
        r = subprocess.run([sys.executable, os.path.join(ROOT, "tools", "write_build_info.py"),
                            "--version", "latest", "--out", os.path.join(tempfile.mkdtemp(), "x.py")],
                           capture_output=True, text=True)
        self.assertNotEqual(r.returncode, 0)

    def test_generated_file_is_gitignored(self):
        with open(os.path.join(ROOT, ".gitignore"), encoding="utf-8") as fh:
            self.assertIn("vto/_build_info.py", fh.read())


class TestUpdates(unittest.TestCase):
    def test_asset_keyword(self):
        self.assertEqual(updates.asset_keyword("win32", "AMD64"), "Windows-Setup")
        self.assertEqual(updates.asset_keyword("darwin", "arm64"), "macOS-AppleSilicon")
        with mock.patch.object(updates, "_running_under_rosetta", return_value=False):
            self.assertEqual(updates.asset_keyword("darwin", "x86_64"), "macOS-Intel")
        with mock.patch.object(updates, "_running_under_rosetta", return_value=True):
            self.assertEqual(updates.asset_keyword("darwin", "x86_64"), "macOS-AppleSilicon")

    def test_parse_release_picks_platform_asset(self):
        rel = updates.parse_release(RELEASE, "macOS-AppleSilicon")
        self.assertEqual((rel["version"], rel["download_url"]), ("1.3.0", "https://x/arm.dmg"))
        rel = updates.parse_release(RELEASE, "Windows-Setup")
        self.assertEqual(rel["asset_name"], "VTO-1.3.0-Windows-Setup.exe")

    def test_missing_asset_falls_back_to_release_page(self):
        rel = updates.parse_release({**RELEASE, "assets": []}, "macOS-Intel")
        self.assertEqual(rel["download_url"], RELEASE["html_url"])

    def _resp(self, status, data=None):
        r = mock.Mock(status_code=status)
        r.json.return_value = data or {}
        return r

    def test_check_newer_and_not_newer(self):
        with mock.patch("requests.get", return_value=self._resp(200, RELEASE)) as get:
            self.assertIsNotNone(updates.check_for_update("1.2.0", "o/r"))
            self.assertIn("/repos/o/r/releases/latest", get.call_args.args[0])
            self.assertIsNone(updates.check_for_update("1.3.0", "o/r"))

    def test_private_repo_is_unavailable(self):
        with mock.patch("requests.get", return_value=self._resp(404)):
            with self.assertRaisesRegex(updates.UpdateUnavailable, "privé"):
                updates.check_for_update("1.0.0", "o/private")

    def test_rate_limit_and_offline(self):
        import requests

        with mock.patch("requests.get", return_value=self._resp(403)):
            with self.assertRaises(updates.UpdateUnavailable):
                updates.fetch_latest("o/r")
        with mock.patch("requests.get", side_effect=requests.ConnectionError("offline")):
            with self.assertRaisesRegex(updates.UpdateUnavailable, "verbinding"):
                updates.fetch_latest("o/r")

    def test_no_repo_in_dev_build(self):
        with mock.patch.object(updates, "get_update_repo", return_value=""):
            with self.assertRaises(updates.UpdateUnavailable):
                updates.fetch_latest()


class TestWorkflows(unittest.TestCase):
    def _load(self, name):
        import yaml

        with open(os.path.join(ROOT, "..", ".github", "workflows", name), encoding="utf-8") as fh:
            return yaml.safe_load(fh)

    def test_release_workflow(self):
        wf = self._load("release.yml")
        on = wf.get("on", wf.get(True))
        self.assertEqual(on["push"]["tags"], ["v*.*.*"])
        self.assertIn("version", on["workflow_dispatch"]["inputs"])
        self.assertEqual(wf["permissions"]["contents"], "write")
        jobs = wf["jobs"]
        for j, f in (("macos-intel", "build-macos-intel.yml"), ("macos-apple-silicon", "build-macos-apple-silicon.yml"),
                     ("windows", "build-windows.yml")):
            self.assertEqual(jobs[j]["uses"], f"./.github/workflows/{f}")
        self.assertEqual(set(jobs["publish"]["needs"]), {"prepare", "macos-intel", "macos-apple-silicon", "windows"})

    def test_release_publishes_to_public_repo(self):
        steps = self._load("release.yml")["jobs"]["publish"]["steps"]
        pub = next(st for st in steps if "public download" in st.get("name", ""))
        self.assertEqual(pub["env"]["GH_TOKEN"], "${{ secrets.RELEASES_TOKEN }}")
        self.assertIn("VTO-releases", pub["env"]["PUBLIC_REPO"])
        self.assertIn('--repo "$PUBLIC_REPO"', pub["run"])
        self.assertIn("exit 0", pub["run"])  # missing secret: warning, the private release still stands

    def test_update_repo_preferred_over_source_repo(self):
        fake = mock.Mock(VERSION="1.0.0", BUILD_DATE="", REPO="o/private", UPDATE_REPO="o/VTO-releases", COMMIT="")
        with mock.patch.object(version, "_bi", fake):
            self.assertEqual(version.get_update_repo(), "o/VTO-releases")
        fake.UPDATE_REPO = ""
        with mock.patch.object(version, "_bi", fake):
            self.assertEqual(version.get_update_repo(), "o/private")
        with mock.patch.object(updates, "get_update_repo", return_value="o/VTO-releases"), \
                mock.patch("requests.get", return_value=mock.Mock(status_code=200, json=lambda: {"tag_name": "v9.0.0"})) as get:
            self.assertEqual(updates.check_for_update("1.0.0")["version"], "9.0.0")
            self.assertIn("/repos/o/VTO-releases/releases/latest", get.call_args.args[0])

    def test_build_workflows_callable_with_version(self):
        groups = set()
        for f in ("build-macos-intel.yml", "build-macos-apple-silicon.yml", "build-windows.yml"):
            wf = self._load(f)
            on = wf.get("on", wf.get(True))
            self.assertIn("version", on["workflow_call"]["inputs"])
            # Only via release.yml or the Run workflow button: saves must not burn build minutes.
            self.assertNotIn("push", on)
            self.assertNotIn("pull_request", on)
            self.assertIn("workflow_dispatch", on)
            groups.add(wf["concurrency"]["group"])
            steps = " ".join(str(s.get("run", "")) for s in wf["jobs"]["build"]["steps"])
            self.assertIn("tools/write_build_info.py", steps)
            self.assertIn("--update-repo", steps)
            self.assertIn("VTO-releases", steps)
        self.assertEqual(len(groups), 3, "concurrency groups must differ, or the release jobs cancel each other")


if __name__ == "__main__":
    unittest.main()
