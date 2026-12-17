#!/usr/bin/env bash
# Build ClutterAI for the CURRENT OS (macOS / Linux). Output: dist/ClutterAI(.app)
set -euo pipefail
python -m pip install -r requirements-build.txt
pyinstaller --noconfirm --clean --windowed --icon icon.icns --name ClutterAI \
  --collect-all streamlit --collect-all imagehash --collect-all webview \
  --copy-metadata streamlit --copy-metadata pandas --copy-metadata pillow \
  --add-data "app.py:." --add-data "organizer.py:." --add-data "ai_helper.py:." --add-data "folder_picker.py:." \
  launcher.py
echo "Built: dist/ClutterAI"
