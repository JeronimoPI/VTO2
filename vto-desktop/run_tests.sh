#!/usr/bin/env bash
# Install the pinned dependencies and run VTO's full unit test suite.
set -e
cd "$(dirname "$0")"
PYTHON="${PYTHON:-python}"
# Same dependencies and versions as CI and the app builds.
"$PYTHON" -m pip install -q -r requirements-build.txt -c constraints.txt
"$PYTHON" -m pip check
"$PYTHON" -m unittest discover -s tests -v
