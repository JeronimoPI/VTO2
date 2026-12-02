"""Guards against missing dependencies: every third-party module the app imports must be
declared in requirements.txt, installed, and pinned in constraints.txt within range.
A new import without a requirement makes this test (and therefore CI) fail."""
import ast
import os
import re
import sys
import unittest
from importlib import metadata

from packaging.requirements import Requirement
from packaging.utils import canonicalize_name

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _canon(name: str) -> str:
    return canonicalize_name(name)


def _source_files():
    yield os.path.join(ROOT, "main.py")
    for base, _dirs, files in os.walk(os.path.join(ROOT, "vto")):
        for f in files:
            if f.endswith(".py"):
                yield os.path.join(base, f)


def third_party_imports():
    mods = {}
    for path in _source_files():
        with open(path, encoding="utf-8") as fh:
            tree = ast.parse(fh.read(), filename=path)
        for node in ast.walk(tree):
            names = []
            if isinstance(node, ast.Import):
                names = [a.name for a in node.names]
            elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                names = [node.module]
            for n in names:
                top = n.split(".")[0]
                if top == "vto" or top in sys.stdlib_module_names or top == "__future__":
                    continue
                mods.setdefault(top, os.path.relpath(path, ROOT))
    return mods


def read_requirements(name: str):
    reqs = []
    with open(os.path.join(ROOT, name), encoding="utf-8") as fh:
        for line in fh:
            line = line.split("#", 1)[0].strip()
            if line and not line.startswith("-"):
                reqs.append(Requirement(line))
    return reqs


class TestDependencies(unittest.TestCase):
    def test_every_import_is_declared(self):
        declared = {_canon(r.name) for r in read_requirements("requirements.txt")}
        dist_map = metadata.packages_distributions()
        problems = []
        for mod, where in sorted(third_party_imports().items()):
            dists = dist_map.get(mod)
            if not dists:
                problems.append(f"'{mod}' (imported in {where}) is not installed — add its package to requirements.txt")
            elif not any(_canon(d) in declared for d in dists):
                problems.append(f"'{mod}' (imported in {where}) comes from {dists}, which is missing in requirements.txt")
        self.assertEqual(problems, [], "\n".join(problems))

    def test_declared_packages_installed_in_range(self):
        problems = []
        for req in read_requirements("requirements.txt"):
            try:
                version = metadata.version(req.name)
            except metadata.PackageNotFoundError:
                problems.append(f"{req.name} is not installed (pip install -r requirements.txt -c constraints.txt)")
                continue
            if not req.specifier.contains(version, prereleases=True):
                problems.append(f"{req.name} {version} is outside {req.specifier}")
        self.assertEqual(problems, [], "\n".join(problems))

    def test_constraints_pin_every_requirement_within_range(self):
        pins = {}
        for c in read_requirements("constraints.txt"):
            m = re.fullmatch(r"==(.+)", str(c.specifier))
            self.assertIsNotNone(m, f"constraints.txt must use exact pins: {c}")
            pins[_canon(c.name)] = m.group(1)
        build = [r for r in read_requirements("requirements-build.txt")]
        for req in read_requirements("requirements.txt") + build:
            pin = pins.get(_canon(req.name))
            self.assertIsNotNone(pin, f"{req.name} has no exact pin in constraints.txt")
            self.assertTrue(req.specifier.contains(pin, prereleases=True),
                            f"constraints.txt pins {req.name}=={pin}, outside {req.specifier}")

    def test_python_version_file_matches_runtime(self):
        with open(os.path.join(ROOT, ".python-version"), encoding="utf-8") as fh:
            wanted = fh.read().strip()
        self.assertTrue(wanted.count(".") >= 1)
        major, minor = (int(x) for x in wanted.split(".")[:2])
        self.assertGreaterEqual(sys.version_info[:2], (3, 11), "VTO needs Python 3.11+ (cyndilib)")
        self.assertEqual((major, minor), (3, 11))


if __name__ == "__main__":
    unittest.main()
