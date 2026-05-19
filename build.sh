#!/usr/bin/env bash
# Render build step. Render runs this, then the start command.
set -o errexit

pip install --upgrade pip
pip install -r requirements.txt

# Compile translation catalogs (.po -> .mo) so Flask-Babel can load Tamil/English
pybabel compile -d translations || echo "pybabel compile skipped (no catalogs?)"
