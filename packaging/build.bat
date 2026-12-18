@echo off
REM Build ClutterAI for Windows.  Run from anywhere:  packaging\build.bat
REM All paths below are relative to the PROJECT ROOT (the script switches there first).
REM Output: dist\ClutterAI\ClutterAI.exe   (+ .env.example next to it)
cd /d "%~dp0.."
python -m pip install -r packaging\requirements-build.txt || exit /b 1
pyinstaller --noconfirm --clean --windowed --icon assets\icon.ico --name ClutterAI ^
  --collect-all streamlit --collect-all imagehash --collect-all webview ^
  --copy-metadata streamlit --copy-metadata pandas --copy-metadata pillow ^
  --hidden-import PIL --hidden-import pypdf --hidden-import docx --hidden-import openpyxl ^
  --add-data "src\app.py;." --add-data "src\organizer.py;." --add-data "src\ai_helper.py;." ^
  --add-data "src\folder_picker.py;." --add-data "src\demo_data.py;." ^
  src\launcher.py || exit /b 1
if exist .env.example copy /Y .env.example dist\ClutterAI\.env.example >nul
echo Built: dist\ClutterAI\ClutterAI.exe
echo To make an installer, open packaging\installer.iss in Inno Setup and press Compile.
exit /b 0
