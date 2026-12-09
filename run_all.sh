#!/usr/bin/env bash
# Download public data, link emissions to companies, read targets from text, score credibility.
set -euo pipefail
cd "$(dirname "$0")"
python3 src/download.py
python3 src/gleif_registry_index.py
python3 src/build_db.py
python3 src/extract_targets.py
python3 src/score.py
