"""
launcher.py - Entry point for the packaged ClutterAI desktop app.

Normal start  : launches the Streamlit server in a child process, shows it in a native window
                (pywebview); falls back to your default browser if no native window is possible.
--run-server  : (internal) runs the Streamlit server on the given port.
--pick-folder : (internal) shows a native folder dialog and prints the chosen path.
"""
import atexit
import os
import socket
import subprocess
import sys
import threading
import time
import urllib.request
import webbrowser

APP_NAME = "ClutterAI"


def resource(name: str) -> str:
    """Path to a bundled file. From source: next to this script (src/). Frozen: PyInstaller's temp dir,
    where packaging/build.* places app.py and friends at the top level (--add-data "src/app.py:.")."""
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base, name)


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def run_server(port: int) -> None:
    from streamlit.web import cli as stcli
    sys.argv = ["streamlit", "run", resource("app.py"),
                "--global.developmentMode=false", "--server.headless=true",
                f"--server.port={port}", "--server.address=127.0.0.1",
                "--browser.gatherUsageStats=false", "--server.fileWatcherType=none",
                "--theme.primaryColor=#6366f1"]
    sys.exit(stcli.main())


def pick_folder() -> None:
    import tkinter
    from tkinter import filedialog
    root = tkinter.Tk()
    root.withdraw()
    root.attributes("-topmost", True)
    path = filedialog.askdirectory(title="Choose a folder to organize")
    print(path or "")


def wait_until_ready(url: str, timeout: int = 90) -> bool:
    end = time.time() + timeout
    while time.time() < end:
        try:
            urllib.request.urlopen(url, timeout=2)
            return True
        except Exception:
            time.sleep(0.5)
    return False


def main() -> None:
    if len(sys.argv) > 1 and sys.argv[1] == "--pick-folder":
        return pick_folder()
    if len(sys.argv) > 2 and sys.argv[1] == "--run-server":
        return run_server(int(sys.argv[2]))

    port = free_port()
    url = f"http://127.0.0.1:{port}"
    base_cmd = [sys.executable] if getattr(sys, "frozen", False) else [sys.executable, os.path.abspath(__file__)]
    server = subprocess.Popen(base_cmd + ["--run-server", str(port)])
    atexit.register(lambda: server.poll() is None and server.terminate())

    if not wait_until_ready(url):
        server.terminate()
        sys.exit("ClutterAI server failed to start.")
    try:
        import webview  # pywebview: native window
        webview.create_window(APP_NAME, url, width=1320, height=880, min_size=(900, 600))
        webview.start()
    except Exception:
        webbrowser.open(url)
        try:
            server.wait()
        except KeyboardInterrupt:
            pass
    finally:
        if server.poll() is None:
            server.terminate()


if __name__ == "__main__":
    main()
