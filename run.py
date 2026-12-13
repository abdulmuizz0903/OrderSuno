#!/usr/bin/env python3
"""Start OrderSuno: python run.py

One command does everything, and skips what's already done:

  1. Makes a Python environment in server/.venv and installs the packages
     (again only when server/requirements.txt changes).
  2. Builds the web app into web/dist (again only when web/ changes).
     Needs Node.js the first time; after that, a built copy is enough.
  3. Reads settings and keys from .env, if there is one (all optional).
  4. Starts the server: the app, the API and the live audio on one port,
     and opens it in the browser.

Options:
  --port 8000      the port (default 8000)
  --lan            listen on the Wi-Fi too, not just this computer
  --no-browser     don't open the browser
  --skip-build     start with whatever web/dist already holds
  --reload         restart the server when Python code changes (development)
"""

from __future__ import annotations

import argparse
import hashlib
import os
import shutil
import subprocess
import sys
import threading
import time
import urllib.request
import venv
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SERVER = ROOT / "server"
WEB = ROOT / "web"
VENV = SERVER / ".venv"
VENV_PYTHON = VENV / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
REQUIREMENTS = SERVER / "requirements.txt"
DIST = WEB / "dist"


def say(message: str) -> None:
    print(f"==> {message}", flush=True)  # plain ASCII: any Windows console can print it


def fail(message: str) -> None:
    print(f"\nERROR: {message}", file=sys.stderr)
    sys.exit(1)


def run(cmd: list[str], cwd: Path) -> None:
    try:
        subprocess.run(cmd, cwd=cwd, check=True)
    except subprocess.CalledProcessError as exc:
        fail(f"This step failed: {' '.join(map(str, cmd))} (exit {exc.returncode})")


# ---------------------------------------------------------------- 1. Python packages


def python_ready() -> None:
    if sys.version_info < (3, 11):
        fail(f"OrderSuno needs Python 3.11 or newer; this is {sys.version.split()[0]}.")
    if not VENV_PYTHON.exists():
        say("Making a Python environment in server/.venv (first run only)")
        venv.create(VENV, with_pip=True)

    stamp = VENV / ".requirements.sha256"
    wanted = hashlib.sha256(REQUIREMENTS.read_bytes()).hexdigest()
    if stamp.exists() and stamp.read_text().strip() == wanted:
        return
    say("Installing Python packages (first run takes a few minutes)")
    run([str(VENV_PYTHON), "-m", "pip", "install", "--upgrade", "pip", "-q"], SERVER)
    run([str(VENV_PYTHON), "-m", "pip", "install", "-r", str(REQUIREMENTS)], SERVER)
    stamp.write_text(wanted)


# ---------------------------------------------------------------- 2. the web app


def newest_change(paths: list[Path]) -> float:
    newest = 0.0
    for path in paths:
        if path.is_file():
            newest = max(newest, path.stat().st_mtime)
        elif path.is_dir():
            for file in path.rglob("*"):
                if file.is_file():
                    newest = max(newest, file.stat().st_mtime)
    return newest


def web_ready(skip_build: bool) -> None:
    built = DIST / "index.html"
    if skip_build:
        if not built.exists():
            fail("--skip-build, but web/dist has no build yet. Run once without it.")
        return

    sources = [WEB / "src", WEB / "public", WEB / "index.html", WEB / "package.json", WEB / "vite.config.ts"]
    if built.exists() and built.stat().st_mtime >= newest_change(sources):
        return  # the build is newer than every source file

    npm = shutil.which("npm")
    if npm is None:
        if built.exists():
            say("Node.js not found: starting with the existing build in web/dist")
            return
        fail("Building the web app needs Node.js (https://nodejs.org), the first time only.")

    lock, installed = WEB / "package-lock.json", WEB / "node_modules" / ".package-lock.json"
    if not installed.exists() or installed.stat().st_mtime < lock.stat().st_mtime:
        say("Installing web packages (first run only)")
        run([npm, "ci", "--no-audit", "--no-fund"], WEB)
    say("Building the web app")
    run([npm, "run", "build"], WEB)


# ---------------------------------------------------------------- 3. settings


def load_env_file() -> None:
    """KEY=value lines from .env, without overriding what the shell already set."""
    env_file = ROOT / ".env"
    if not env_file.exists():
        return
    for raw in env_file.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        value = value.split(" #", 1)[0].strip().strip('"').strip("'")
        os.environ.setdefault(key.strip(), value)


# ---------------------------------------------------------------- 4. the server


def open_when_ready(url: str) -> None:
    for _ in range(120):
        try:
            with urllib.request.urlopen(f"{url}/api/health", timeout=2):
                webbrowser.open(url)
                return
        except OSError:
            time.sleep(1)


def main() -> None:
    parser = argparse.ArgumentParser(description="Start OrderSuno")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--lan", action="store_true", help="listen on the Wi-Fi too")
    parser.add_argument("--no-browser", action="store_true")
    parser.add_argument("--skip-build", action="store_true")
    parser.add_argument("--reload", action="store_true", help="restart on Python code changes")
    args = parser.parse_args()

    python_ready()
    web_ready(args.skip_build)
    load_env_file()
    os.environ.setdefault("STATIC_DIR", str(DIST))

    host = "0.0.0.0" if args.lan else "127.0.0.1"
    url = f"http://localhost:{args.port}"
    say(f"OrderSuno is starting at {url}   (Ctrl+C to stop)")
    if args.lan:
        print("  On other devices, the mic works only over https. On this computer, use localhost.")
    if not args.no_browser:
        threading.Thread(target=open_when_ready, args=(url,), daemon=True).start()

    cmd = [str(VENV_PYTHON), "-m", "uvicorn", "app.main:app", "--host", host, "--port", str(args.port)]
    if args.reload:
        cmd.append("--reload")
    try:
        subprocess.run(cmd, cwd=SERVER, check=False)
    except KeyboardInterrupt:
        pass
    print("\nOrderSuno stopped.")


if __name__ == "__main__":
    main()
