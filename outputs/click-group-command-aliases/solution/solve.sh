#!/bin/bash
set -euo pipefail
cd /app
git apply /solution/solution.patch
pip install --quiet --no-cache-dir --no-deps --no-build-isolation -e .
