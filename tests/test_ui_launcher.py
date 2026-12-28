"""Tests for the single-command `jobhunt ui` launcher."""
from __future__ import annotations

import importlib
import sys
from pathlib import Path
from unittest.mock import Mock

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from jobhunt import cli, ui


def test_valid_port() -> None:
    assert ui.valid_port("1") == 1
    assert ui.valid_port("5173") == 5173
    assert ui.valid_port("65535") == 65535

    for bad in ("0", "-1", "65536", "abc"):
        with pytest.raises(cli.argparse.ArgumentTypeError):
            ui.valid_port(bad)


def test_check_prerequisites(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(ui.importlib.util, "find_spec", lambda name: None if name == "uvicorn" else object())
    npm_path, err = ui.check_prerequisites(tmp_path)
    assert npm_path is None
    assert "requirements.txt" in (err or "")

    monkeypatch.setattr(ui.importlib.util, "find_spec", lambda _name: object())
    npm_path, err = ui.check_prerequisites(tmp_path)
    assert npm_path is None
    assert "Frontend directory not found" in (err or "")

    frontend = tmp_path / "frontend"
    frontend.mkdir()
    monkeypatch.setattr(ui.shutil, "which", lambda _cmd: None)
    npm_path, err = ui.check_prerequisites(tmp_path)
    assert npm_path is None
    assert "npm not found" in (err or "")

    monkeypatch.setattr(ui.shutil, "which", lambda _cmd: "/usr/bin/npm")
    npm_path, err = ui.check_prerequisites(tmp_path)
    assert npm_path is None
    assert "npm ci" in (err or "")

    (frontend / "node_modules").mkdir()
    npm_path, err = ui.check_prerequisites(tmp_path)
    assert npm_path == "/usr/bin/npm"
    assert err is None


def test_launch_ui_rejects_same_port_and_busy_port(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    assert ui.launch_ui(tmp_path, api_port=8000, ui_port=8000) == 1
    assert "must be different" in capsys.readouterr().out

    monkeypatch.setattr(ui, "check_prerequisites", lambda _root: ("npm", None))
    monkeypatch.setattr(ui, "_is_port_in_use", lambda _host, port: port == 8000)
    assert ui.launch_ui(tmp_path, api_port=8000, ui_port=5173) == 1
    assert "8000" in capsys.readouterr().out


def test_launch_ui_starts_and_stops_both_servers(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "frontend").mkdir()
    monkeypatch.setattr(ui, "check_prerequisites", lambda _root: ("npm.cmd", None))
    monkeypatch.setattr(ui, "_is_port_in_use", lambda _host, _port: False)

    spawned: list[tuple[list[str], dict]] = []
    terminated: list[object] = []

    class FakeProc:
        def __init__(self, pid: int) -> None:
            self.pid = pid
            self._polls = 0

        def poll(self):
            self._polls += 1
            return None

    procs = [FakeProc(101), FakeProc(202)]

    def fake_popen(cmd, **kwargs):
        spawned.append((cmd, kwargs))
        return procs[len(spawned) - 1]

    monkeypatch.setattr(ui.subprocess, "Popen", fake_popen)
    monkeypatch.setattr(ui, "_terminate_process", lambda p: terminated.append(p))
    monkeypatch.setattr(ui.time, "sleep", Mock(side_effect=KeyboardInterrupt))

    rc = ui.launch_ui(tmp_path, host="localhost", api_port=8010, ui_port=5180, reload=False)
    assert rc == 0
    assert len(spawned) == 2

    api_cmd, api_kwargs = spawned[0]
    assert api_cmd == [
        sys.executable, "-m", "uvicorn", "api.main:app",
        "--host", "localhost", "--port", "8010",
    ]
    assert api_kwargs["cwd"] == str(tmp_path)
    assert api_kwargs["env"]["JOBSCOUT_UI_PORT"] == "5180"

    ui_cmd, ui_kwargs = spawned[1]
    assert ui_cmd == [
        "npm.cmd", "run", "dev", "--",
        "--host", "localhost", "--port", "5180", "--strictPort",
    ]
    assert ui_kwargs["cwd"] == str(tmp_path / "frontend")
    assert ui_kwargs["env"]["VITE_API_TARGET"] == "http://localhost:8010"

    assert terminated == [procs[1], procs[0]]


def test_launch_ui_exits_nonzero_if_child_crashes_and_cleans_up(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "frontend").mkdir()
    monkeypatch.setattr(ui, "check_prerequisites", lambda _root: ("npm", None))
    monkeypatch.setattr(ui, "_is_port_in_use", lambda _host, _port: False)

    api_proc = Mock()
    api_proc.poll.return_value = None
    ui_proc = Mock()
    ui_proc.poll.return_value = 2

    monkeypatch.setattr(ui.subprocess, "Popen", Mock(side_effect=[api_proc, ui_proc]))
    terminated: list[object] = []
    monkeypatch.setattr(ui, "_terminate_process", lambda p: terminated.append(p))

    rc = ui.launch_ui(tmp_path)
    assert rc == 1
    assert terminated == [ui_proc, api_proc]


def test_launch_ui_terminates_api_if_ui_popen_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "frontend").mkdir()
    monkeypatch.setattr(ui, "check_prerequisites", lambda _root: ("npm", None))
    monkeypatch.setattr(ui, "_is_port_in_use", lambda _host, _port: False)

    api_proc = Mock()
    api_proc.poll.return_value = None
    terminated: list[object] = []
    monkeypatch.setattr(ui.subprocess, "Popen", Mock(side_effect=[api_proc, OSError("boom")]))
    monkeypatch.setattr(ui, "_terminate_process", lambda p: terminated.append(p))

    with pytest.raises(OSError, match="boom"):
        ui.launch_ui(tmp_path)
    assert terminated == [None, api_proc]


def test_cli_ui_subcommand_and_skips_load_env(monkeypatch: pytest.MonkeyPatch) -> None:
    load_env_mock = Mock()
    launch_mock = Mock(return_value=0)
    monkeypatch.setattr(cli, "_load_env", load_env_mock)
    monkeypatch.setattr(cli.ui_mod, "launch_ui", launch_mock)

    rc = cli.main(["ui", "--host", "localhost", "--port", "5179", "--api-port", "8005", "--no-reload", "--open"])
    assert rc == 0
    load_env_mock.assert_not_called()
    launch_mock.assert_called_once_with(
        cli.ROOT,
        host="localhost",
        api_port=8005,
        ui_port=5179,
        reload=False,
        open_browser=True,
    )


def test_api_main_supports_custom_ui_port_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("JOBSCOUT_UI_PORT", "5188")
    import api.main as api_main

    reloaded = importlib.reload(api_main)
    try:
        assert "http://127.0.0.1:5188" in reloaded.ALLOWED_ORIGINS
        assert "http://localhost:5188" in reloaded.ALLOWED_ORIGINS
    finally:
        monkeypatch.delenv("JOBSCOUT_UI_PORT", raising=False)
        importlib.reload(api_main)
