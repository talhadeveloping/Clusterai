#!/usr/bin/env bash
# Build ClutterAI for the CURRENT OS (macOS / Linux).  Run from anywhere:  bash packaging/build.sh
# All paths below are relative to the PROJECT ROOT (the script switches there first).
# Output: dist/ClutterAI  (+ dist/ClutterAI.app on macOS), with .env.example next to the binary.
set -euo pipefail
cd "$(dirname "$0")/.."

ICON_OPT=""
if [ "$(uname)" = "Darwin" ]; then ICON_OPT="--icon assets/icon.icns"; fi   # icons are Windows/macOS only

python -m pip install -r packaging/requirements-build.txt
pyinstaller --noconfirm --clean --windowed $ICON_OPT --name ClutterAI \
  --collect-all streamlit --collect-all imagehash --collect-all webview \
  --copy-metadata streamlit --copy-metadata pandas --copy-metadata pillow \
  --hidden-import PIL --hidden-import pypdf --hidden-import docx --hidden-import openpyxl \
  --add-data "src/app.py:." --add-data "src/organizer.py:." --add-data "src/ai_helper.py:." \
  --add-data "src/folder_picker.py:." --add-data "src/demo_data.py:." \
  src/launcher.py
if [ -f .env.example ]; then cp .env.example dist/ClutterAI/.env.example; fi   # optional extra
echo "Built: dist/ClutterAI"
