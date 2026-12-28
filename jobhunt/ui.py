"""Single-command launcher for the local FastAPI backend and Vite frontend."""
from __future__ import annotations

import argparse
import importlib.util
import os
import shutil
import signal
import socket
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
import webbrowser
from pathlib import Path
from typing import Any


def valid_port(value: str) -> int:
    """Parse and validate a TCP port number (1-65535)."""
    try:
        port = int(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"invalid port: {value!r}") from exc
    if not (1 <= port <= 65535):
        raise argparse.ArgumentTypeError(f"port must be between 1 and 65535, got {port}")
    return port


def check_prerequisites(root: Path) -> tuple[str | None, str | None]:
    """Verify Python API dependencies, Node/npm, and frontend node_modules exist."""
    if importlib.util.find_spec("uvicorn") is None or importlib.util.find_spec("fastapi") is None:
        return None, "Missing API dependencies (fastapi/uvicorn). Install with: pip install -r requirements.txt"

    frontend_dir = root / "frontend"
    if not frontend_dir.is_dir():
        return None, f"Frontend directory not found: {frontend_dir}"

    npm_path = shutil.which("npm")
    if not npm_path:
        return None, "npm not found on PATH. Install Node.js 20+ to run the frontend dev server."

    if not (frontend_dir / "node_modules").is_dir():
        return None, f"Frontend dependencies not installed. Run `npm ci` inside {frontend_dir}."

    return npm_path, None


def _is_port_in_use(host: str, port: int) -> bool:
    """Return True if a local process is already accepting connections on host:port."""
    try:
        with socket.create_connection((host, port), timeout=0.2):
            return True
    except OSError:
        return False


def _popen_kwargs(cwd: Path, env: dict[str, str]) -> dict[str, Any]:
    """Build cross-platform subprocess.Popen options isolating child process groups."""
    kwargs: dict[str, Any] = {
        "cwd": str(cwd),
        "env": env,
        "stdin": subprocess.DEVNULL,
    }
    if os.name == "nt":
        kwargs["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP
    else:
        kwargs["start_new_session"] = True
    return kwargs


def _terminate_process(proc: Any) -> None:
    """Terminate a spawned process and its child tree without leaving orphans."""
    if proc is None or proc.poll() is not None:
        return
    if os.name == "nt":
        # Use /F /T so cmd.exe / npm.cmd wrappers and uvicorn --reload workers
        # terminate immediately instead of hanging on a "Terminate batch job?" prompt.
        subprocess.run(
            ["taskkill", "/F", "/T", "/PID", str(proc.pid)],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=False,
        )
        try:
            proc.wait(timeout=3)
        except subprocess.TimeoutExpired:
            proc.kill()
        return

    try:
        os.killpg(os.getpgid(proc.pid), signal.SIGTERM)
    except ProcessLookupError:
        return
    try:
        proc.wait(timeout=3)
    except subprocess.TimeoutExpired:
        try:
            os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
        except ProcessLookupError:
            pass


def _url_ready(url: str) -> bool:
    """Return True when an HTTP endpoint responds with status < 500."""
    try:
        with urllib.request.urlopen(url, timeout=0.5) as resp:
            return int(resp.status) < 500
    except urllib.error.HTTPError as err:
        return int(err.code) < 500
    except (urllib.error.URLError, OSError):
        return False


def _open_browser_when_ready(
    ui_url: str,
    api_health_url: str,
    stop_event: threading.Event,
    *,
    timeout: float = 20.0,
) -> None:
    """Poll backend and frontend readiness, then open the dashboard in a browser."""
    deadline = time.monotonic() + timeout
    while not stop_event.is_set() and time.monotonic() < deadline:
        if _url_ready(api_health_url) and _url_ready(ui_url):
            webbrowser.open(ui_url)
            return
        stop_event.wait(0.25)


def launch_ui(
    root: Path,
    *,
    host: str = "127.0.0.1",
    api_port: int = 8000,
    ui_port: int = 5173,
    reload: bool = True,
    open_browser: bool = False,
) -> int:
    """Start the FastAPI backend and Vite dev server together and supervise both."""
    if api_port == ui_port:
        print(f"API port and UI port must be different (both set to {api_port}).")
        return 1

    npm_path, err = check_prerequisites(root)
    if err or npm_path is None:
        print(err or "Unable to start UI.")
        return 1

    for label, port in (("API", api_port), ("UI", ui_port)):
        if _is_port_in_use(host, port):
            print(f"{label} port {port} on {host} is already in use.")
            return 1

    frontend_dir = root / "frontend"
    api_url = f"http://{host}:{api_port}"
    ui_url = f"http://{host}:{ui_port}"

    api_cmd = [
        sys.executable,
        "-m",
        "uvicorn",
        "api.main:app",
        "--host",
        host,
        "--port",
        str(api_port),
    ]
    if reload:
        api_cmd.append("--reload")

    ui_cmd = [
        npm_path,
        "run",
        "dev",
        "--",
        "--host",
        host,
        "--port",
        str(ui_port),
        "--strictPort",
    ]

    api_env = os.environ.copy()
    api_env["JOBSCOUT_UI_PORT"] = str(ui_port)

    ui_env = os.environ.copy()
    ui_env["VITE_API_TARGET"] = api_url

    print("Starting Job Scout dashboard...")
    print(f"  UI:  {ui_url}")
    print(f"  API: {api_url}/api/health")
    print("Press Ctrl+C to stop both servers.\n", flush=True)

    api_proc = None
    ui_proc = None
    stop_event = threading.Event()
    prev_handlers: list[tuple[signal.Signals, Any]] = []

    def _handle_stop_signal(_signum: int, _frame: Any) -> None:
        raise KeyboardInterrupt

    stop_signals = [signal.SIGTERM]
    if hasattr(signal, "SIGBREAK"):
        stop_signals.append(signal.SIGBREAK)

    try:
        try:
            for sig in stop_signals:
                prev_handlers.append((sig, signal.getsignal(sig)))
                signal.signal(sig, _handle_stop_signal)
        except ValueError:
            pass

        api_proc = subprocess.Popen(api_cmd, **_popen_kwargs(root, api_env))
        ui_proc = subprocess.Popen(ui_cmd, **_popen_kwargs(frontend_dir, ui_env))

        if open_browser:
            threading.Thread(
                target=_open_browser_when_ready,
                args=(ui_url, f"{api_url}/api/health", stop_event),
                daemon=True,
            ).start()

        while True:
            api_code = api_proc.poll()
            if api_code is not None:
                print(f"\nAPI server exited (code {api_code}); stopping UI server...")
                return 1 if api_code != 0 else 0

            ui_code = ui_proc.poll()
            if ui_code is not None:
                print(f"\nUI server exited (code {ui_code}); stopping API server...")
                return 1 if ui_code != 0 else 0

            time.sleep(0.25)
    except KeyboardInterrupt:
        print("\nStopping Job Scout servers...")
        return 0
    finally:
        stop_event.set()
        _terminate_process(ui_proc)
        _terminate_process(api_proc)
        for sig, handler in prev_handlers:
            try:
                signal.signal(sig, handler)
            except ValueError:
                pass
