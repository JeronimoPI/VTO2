#!/usr/bin/env bash
# Run VTO's headless logic tests (no display, hardware or media backends needed).
set -e
cd "$(dirname "$0")"
python -m unittest discover -s tests -v
