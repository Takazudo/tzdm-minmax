#!/usr/bin/env bash
# Mechanical checks of both 3U boards that need only the Python standard library.
set -euo pipefail
cd "$(dirname "$0")/.."
python3 test/fit.py --mutate
