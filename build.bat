@echo off
REM Build ClutterAI for Windows. Output: dist\ClutterAI\ClutterAI.exe
python -m pip install -r requirements-build.txt || exit /b 1
pyinstaller --noconfirm --clean --windowed --icon icon.ico --name ClutterAI ^
  --collect-all streamlit --collect-all imagehash --collect-all webview ^
  --copy-metadata streamlit --copy-metadata pandas --copy-metadata pillow ^
  --add-data "app.py;." --add-data "organizer.py;." --add-data "ai_helper.py;." --add-data "folder_picker.py;." ^
  launcher.py || exit /b 1
echo Built: dist\ClutterAI\ClutterAI.exe
echo To make an installer, open installer.iss in Inno Setup and press Compile.
