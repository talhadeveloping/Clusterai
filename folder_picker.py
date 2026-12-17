"""folder_picker.py - native 'Browse...' dialog, run in a separate process (safe with Streamlit/macOS)."""
import subprocess
import sys
from pathlib import Path
from typing import Optional


def pick_folder() -> Optional[str]:
    if getattr(sys, "frozen", False):                      # packaged app: the exe handles the flag
        cmd = [sys.executable, "--pick-folder"]
    else:
        cmd = [sys.executable, str(Path(__file__).with_name("launcher.py")), "--pick-folder"]
    try:
        out = subprocess.run(cmd, capture_output=True, text=True, timeout=300).stdout.strip()
        return out or None
    except Exception:
        return None
