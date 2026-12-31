#!/usr/bin/env python3
"""One entry point for the Python tools, the same on Windows, macOS and Linux.

    python3 dj.py doctor                 check Python, packages, ffmpeg, Node and the API keys
    python3 dj.py setup                  create the Python environment and install the packages
    python3 dj.py demo|mix|analyze|visuals ...   run automix inside that environment

``--data DIR`` (before the command) says where the environment lives; the plugin's skills pass
Claude Code's plugin data folder, which survives updates. Without it, the environment is ``.venv``
next to this file. Works from any folder and needs nothing but Python itself.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
REQUIREMENTS = HERE / "requirements.txt"
MIN_PYTHON = (3, 11)
PACKAGES = "librosa, numpy, scipy, soundfile, PIL"


def _load_ffmpeg_helper():
    """automix/ffmpeg.py by path, so that no third-party package is needed."""
    import importlib.util

    spec = importlib.util.spec_from_file_location("_automix_ffmpeg", HERE / "automix" / "ffmpeg.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def env_dir(data: str | None) -> Path:
    return Path(data).expanduser().resolve() / "automix-venv" if data else HERE / ".venv"


def env_python(env: Path) -> Path:
    return env / "Scripts" / "python.exe" if os.name == "nt" else env / "bin" / "python"


def _python_hint() -> str:
    if os.name == "nt":
        return "Install Python 3.13 with: winget install Python.Python.3.13  then run this again with: py -3.13"
    if sys.platform == "darwin":
        return "Install a newer one with: brew install python@3.13  then run this again with: python3.13"
    return "Install a newer one with your package manager, for example: sudo apt install python3.13 python3.13-venv"


def _packages_problem(py: Path) -> str | None:
    if not py.exists():
        return "not created yet"
    r = subprocess.run([str(py), "-c", f"import {PACKAGES}"], capture_output=True, text=True, errors="replace")
    if r.returncode == 0:
        return None
    last = [ln for ln in r.stderr.splitlines() if ln.strip()][-1:]
    return last[0] if last else "the packages do not load"


def _node_version() -> tuple[int, str] | None:
    exe = shutil.which("node")
    if not exe:
        return None
    try:
        out = subprocess.run([exe, "--version"], capture_output=True, text=True, timeout=20).stdout.strip()
        return int(out.lstrip("v").split(".")[0]), out
    except (OSError, ValueError, subprocess.SubprocessError):
        return None


def _key(name: str) -> bool:
    v = os.environ.get(name, "").strip()
    return bool(v) and not v.startswith("${")


def doctor(env: Path) -> int:
    """Print what works and what to fix. Returns 0 when mixing works; the keys are optional."""
    rows: list[tuple[str, str, str]] = []
    mix_ok = video_ok = True

    ver = ".".join(map(str, sys.version_info[:3]))
    if sys.version_info[:2] >= MIN_PYTHON:
        rows.append(("OK", f"Python {ver}", ""))
    else:
        mix_ok = video_ok = False
        rows.append(("FIX", f"Python {ver} is too old (3.11 or newer is needed)", _python_hint()))

    problem = _packages_problem(env_python(env))
    if problem is None:
        rows.append(("OK", "Python packages", ""))
    else:
        mix_ok = video_ok = False
        rows.append(("FIX", f"Python packages: {problem}", "Run this script again with 'setup' instead of 'doctor' "
                                                           "(needs about 500 MB of disk space)."))

    ff = _load_ffmpeg_helper()
    exe, rubberband = ff.find_ffmpeg()
    if exe is None:
        mix_ok = video_ok = False
        rows.append(("FIX", ff.not_found_text(), ff.install_hint()))
    elif not rubberband:
        mix_ok = False
        rows.append(("FIX", f"ffmpeg at {exe} has no rubberband filter (videos work, mixing does not)", ff.install_hint()))
    else:
        rows.append(("OK", f"ffmpeg with rubberband ({exe})", ""))

    node = _node_version()
    if node and node[0] >= 20:
        rows.append(("OK", f"Node.js {node[1]}", ""))
    else:
        rows.append(("FIX", f"Node.js {node[1] + ' is too old' if node else 'was not found'} (20 or newer runs the SoundCloud tools; "
                            "mixing does not need it)", "Install it from https://nodejs.org and restart Claude Code."))

    have = [_key("SOUNDCLOUD_CLIENT_ID"), _key("SOUNDCLOUD_CLIENT_SECRET")]
    if all(have):
        rows.append(("OK", "SoundCloud API keys are set (not tested against SoundCloud)", ""))
    elif any(have):
        rows.append(("FIX", "Only one of SOUNDCLOUD_CLIENT_ID and SOUNDCLOUD_CLIENT_SECRET is set", "Set both, then restart Claude Code."))
    else:
        rows.append(("INFO", "No SoundCloud API keys: searching SoundCloud is off; mixing, videos and the demo work without them",
                     "See 'SoundCloud API keys' in the README."))

    for state, text, fix in rows:
        print(f"[{state:4}] {text}")
        if fix:
            print(f"       {fix}")
    print()
    print("Ready to mix." if mix_ok else "Not ready to mix yet: fix the lines marked FIX."
          + (" Videos of finished mixes already work." if video_ok else ""))
    if mix_ok:
        print("No music at hand? The 'demo' command builds four synthetic tracks and mixes them.")
    return 0 if mix_ok else 1


def setup(env: Path) -> int:
    if sys.version_info[:2] < MIN_PYTHON:
        print(f"Python {sys.version.split()[0]} is too old: 3.11 or newer is needed. {_python_hint()}", file=sys.stderr)
        return 1
    py = env_python(env)
    if not py.exists():
        print(f"creating the Python environment in {env} ...", flush=True)
        r = subprocess.run([sys.executable, "-m", "venv", str(env)])
        if r.returncode != 0:
            shutil.rmtree(env, ignore_errors=True)
            print("Python could not create the environment. On Debian or Ubuntu run: sudo apt install python3-venv", file=sys.stderr)
            return 1
    print("installing the packages (about 500 MB on disk, a few minutes the first time) ...", flush=True)
    r = subprocess.run([str(py), "-m", "pip", "install", "-q", "--disable-pip-version-check", "-r", str(REQUIREMENTS)])
    if r.returncode != 0:
        print("pip could not install the packages. Check the internet connection and the message above. On an Intel Mac use "
              "Python 3.11 to 3.13; on Windows for ARM use the x64 build of Python.", file=sys.stderr)
        return 1
    return doctor(env)


def main(argv: list[str]) -> int:
    for s in (sys.stdout, sys.stderr):  # Windows pipes use a legacy code page that cannot print every title
        if hasattr(s, "reconfigure"):
            s.reconfigure(encoding="utf-8", errors="replace")
    data = None
    if argv[:1] == ["--data"] and len(argv) > 1:
        data, argv = argv[1], argv[2:]
    env = env_dir(data)
    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__)
        return 0
    if argv[0] == "doctor":
        return doctor(env)
    if argv[0] == "setup":
        return setup(env)
    py = env_python(env)
    if not py.exists():
        print("The Python environment is missing. Run this script with 'setup' first, then again with your command.", file=sys.stderr)
        return 1
    problem = _packages_problem(py)  # for example after an interrupted setup
    if problem:
        print(f"The Python packages are not completely installed ({problem}). Run this script with 'setup' again, "
              "then your command.", file=sys.stderr)
        return 1
    environ = dict(os.environ)
    environ["PYTHONPATH"] = os.pathsep.join(p for p in (str(HERE), environ.get("PYTHONPATH", "")) if p)
    try:
        return subprocess.run([str(py), "-m", "automix", *argv], env=environ).returncode
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
