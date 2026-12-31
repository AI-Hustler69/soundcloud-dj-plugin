"""The launcher dj.py: doctor and setup with stubs. Nothing is installed and nothing is mixed."""
from __future__ import annotations

import importlib.util
import sys
from pathlib import Path, PurePosixPath, PureWindowsPath
from types import SimpleNamespace

import pytest

_spec = importlib.util.spec_from_file_location("dj", Path(__file__).resolve().parents[1] / "dj.py")
dj = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(dj)

KEYS = ("SOUNDCLOUD_CLIENT_ID", "SOUNDCLOUD_CLIENT_SECRET")


@pytest.fixture(autouse=True)
def no_subprocess(monkeypatch):
    calls = []

    def run(cmd, **kw):
        calls.append(cmd)
        return SimpleNamespace(returncode=0, stdout="", stderr="")

    monkeypatch.setattr(dj.subprocess, "run", run)
    for k in KEYS:
        monkeypatch.delenv(k, raising=False)
    return calls


def _machine(monkeypatch, packages=None, ffmpeg=("/bin/ffmpeg", True), node=(22, "v22.1.0")):
    monkeypatch.setattr(dj, "_packages_problem", lambda py: packages)
    monkeypatch.setattr(dj, "_node_version", lambda: node)
    monkeypatch.setattr(dj, "_load_ffmpeg_helper",
                        lambda: SimpleNamespace(not_found_text=lambda: "ffmpeg was not found", find_ffmpeg=lambda: ffmpeg, install_hint=lambda *a: "INSTALL HINT"))


# ---------------------------------------------------------------- where the environment is

def test_python_path_on_windows_and_elsewhere(monkeypatch):
    # Only the name is changed on dj's own view of os: pathlib must keep working for the test run itself.
    monkeypatch.setattr(dj, "os", SimpleNamespace(name="nt"))
    assert dj.env_python(PureWindowsPath("C:/data/automix-venv")) == PureWindowsPath("C:/data/automix-venv/Scripts/python.exe")
    monkeypatch.setattr(dj, "os", SimpleNamespace(name="posix"))
    assert dj.env_python(PurePosixPath("/data/automix-venv")) == PurePosixPath("/data/automix-venv/bin/python")


def test_environment_folder(tmp_path):
    assert dj.env_dir(str(tmp_path)) == tmp_path.resolve() / "automix-venv"
    assert dj.env_dir(None) == dj.env_dir("") == dj.HERE / ".venv"


def test_running_without_an_environment_says_what_to_do(tmp_path, capsys, no_subprocess):
    assert dj.main(["--data", str(tmp_path), "demo"]) == 1
    assert "'setup' first" in capsys.readouterr().err
    assert no_subprocess == []


def test_commands_run_inside_the_environment(tmp_path, monkeypatch):
    py = dj.env_python(dj.env_dir(str(tmp_path)))
    py.parent.mkdir(parents=True)
    py.touch()
    seen = {}

    def run(cmd, env=None, **kw):
        seen.update(cmd=cmd, env=env)
        return SimpleNamespace(returncode=2)

    monkeypatch.setattr(dj, "_packages_problem", lambda py: None)
    monkeypatch.setattr(dj.subprocess, "run", run)
    assert dj.main(["--data", str(tmp_path), "mix", "--crate", "my crate.json"]) == 2  # automix's exit code is kept
    assert seen["cmd"] == [str(py), "-m", "automix", "mix", "--crate", "my crate.json"]
    assert seen["env"]["PYTHONPATH"].startswith(str(dj.HERE))


def test_an_interrupted_setup_is_named(tmp_path, monkeypatch, capsys):
    py = dj.env_python(dj.env_dir(str(tmp_path)))
    py.parent.mkdir(parents=True)
    py.touch()
    monkeypatch.setattr(dj, "_packages_problem", lambda py: "No module named 'librosa'")
    assert dj.main(["--data", str(tmp_path), "demo"]) == 1
    assert "'setup' again" in capsys.readouterr().err


# ---------------------------------------------------------------- doctor

def test_doctor_when_everything_works(tmp_path, monkeypatch, capsys):
    _machine(monkeypatch)
    assert dj.doctor(tmp_path) == 0
    out = capsys.readouterr().out
    assert "Ready to mix." in out and "[FIX" not in out
    assert "No SoundCloud API keys" in out  # optional: not a reason to fail


@pytest.mark.parametrize("state,say", [
    ({"packages": "not created yet"}, "'setup'"),
    ({"ffmpeg": (None, False)}, "ffmpeg was not found"),
    ({"ffmpeg": ("/bin/ffmpeg", False)}, "Videos of finished mixes already work"),
])
def test_doctor_names_what_is_missing(tmp_path, monkeypatch, capsys, state, say):
    _machine(monkeypatch, **state)
    assert dj.doctor(tmp_path) == 1
    out = capsys.readouterr().out
    assert say in out and "Not ready to mix yet" in out


def test_doctor_does_not_need_node_for_mixing(tmp_path, monkeypatch, capsys):
    _machine(monkeypatch, node=(18, "v18.0.0"))
    assert dj.doctor(tmp_path) == 0
    assert "v18.0.0 is too old" in capsys.readouterr().out


@pytest.mark.parametrize("values,say", [
    (("test-id-123", "test-secret-456"), "API keys are set"),
    (("test-id-123", ""), "Only one of"),
    (("${SOUNDCLOUD_CLIENT_ID}", "${SOUNDCLOUD_CLIENT_SECRET}"), "No SoundCloud API keys"),  # a placeholder is no key
])
def test_doctor_reports_keys_without_printing_them(tmp_path, monkeypatch, capsys, values, say):
    _machine(monkeypatch)
    for k, v in zip(KEYS, values):
        monkeypatch.setenv(k, v)
    dj.doctor(tmp_path)
    captured = capsys.readouterr()
    assert say in captured.out
    for v in values:
        assert not v or v not in captured.out + captured.err


def test_old_python_is_reported(tmp_path, monkeypatch, capsys, no_subprocess):
    _machine(monkeypatch)
    monkeypatch.setattr(dj, "MIN_PYTHON", (99, 0))
    assert dj.doctor(tmp_path) == 1
    assert "too old" in capsys.readouterr().out
    assert dj.setup(tmp_path / "env") == 1
    assert no_subprocess == []


# ---------------------------------------------------------------- setup

def test_setup_creates_the_environment_and_installs(tmp_path, monkeypatch, no_subprocess):
    _machine(monkeypatch)
    env = tmp_path / "with space" / "automix-venv"
    assert dj.setup(env) == 0
    assert no_subprocess[0] == [sys.executable, "-m", "venv", str(env)]
    assert no_subprocess[1][:4] == [str(dj.env_python(env)), "-m", "pip", "install"]
    assert no_subprocess[1][-1] == str(dj.REQUIREMENTS) and dj.REQUIREMENTS.is_file()


def test_setup_removes_a_half_made_environment(tmp_path, monkeypatch, capsys):
    env = tmp_path / "automix-venv"

    def failing_venv(cmd, **kw):
        env.mkdir()
        return SimpleNamespace(returncode=1)

    monkeypatch.setattr(dj.subprocess, "run", failing_venv)
    assert dj.setup(env) == 1
    assert not env.exists() and "python3-venv" in capsys.readouterr().err


def test_a_failed_install_is_explained(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(dj.subprocess, "run", lambda cmd, **kw: SimpleNamespace(returncode=int("pip" in cmd)))
    assert dj.setup(tmp_path / "env") == 1
    assert "pip could not install" in capsys.readouterr().err
