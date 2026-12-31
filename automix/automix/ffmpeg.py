"""Find and run ffmpeg, and turn its failures into messages a person can act on.

Standard library only: ``dj.py doctor`` imports this before the Python packages are installed.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
from functools import lru_cache

# Homebrew's plain "ffmpeg" has no rubberband; "ffmpeg-full" has it but is keg-only (not on PATH).
_EXTRA = ["/opt/homebrew/opt/ffmpeg-full/bin/ffmpeg", "/usr/local/opt/ffmpeg-full/bin/ffmpeg",
          "/home/linuxbrew/.linuxbrew/opt/ffmpeg-full/bin/ffmpeg"]


class AutomixError(Exception):
    """A problem the user can fix. The command line prints it as one line, without a traceback."""


def install_hint(rubberband: bool = True) -> str:
    if sys.platform == "darwin":
        return "Install it with: brew install ffmpeg-full" + (
            " (Homebrew's plain 'ffmpeg' has no rubberband). automix finds it by itself." if rubberband else "")
    if os.name == "nt":
        return ("Install it with: winget install Gyan.FFmpeg  then restart the terminal and Claude Code. "
                "Or set AUTOMIX_FFMPEG to the full path of ffmpeg.exe.")
    return "Install it with your package manager, for example: sudo apt install ffmpeg"


def _candidates() -> list[str]:
    explicit = os.environ.get("AUTOMIX_FFMPEG", "").strip()
    if explicit:
        return [explicit]
    found = shutil.which("ffmpeg")
    return ([found] if found else []) + [p for p in _EXTRA if os.path.isfile(p)]


def _has_rubberband(exe: str) -> bool:
    try:
        out = subprocess.run([exe, "-hide_banner", "-filters"], capture_output=True, stdin=subprocess.DEVNULL,
                             timeout=30).stdout
    except (OSError, subprocess.SubprocessError):
        return False
    return b" rubberband " in out


@lru_cache(maxsize=None)
def find_ffmpeg() -> tuple[str | None, bool]:
    """(path, has_rubberband) of the best ffmpeg: the first with rubberband, else the first that exists."""
    cands = _candidates()
    for exe in cands:
        if _has_rubberband(exe):
            return exe, True
    for exe in cands:
        if os.path.isfile(exe) or shutil.which(exe):
            return exe, False
    return None, False


def not_found_text() -> str:
    explicit = os.environ.get("AUTOMIX_FFMPEG", "").strip()
    if explicit:
        return (f"The variable AUTOMIX_FFMPEG points to {explicit}, which does not work: "
                "correct it, or remove it to use an installed ffmpeg")
    return "ffmpeg was not found"


def ffmpeg_exe(rubberband: bool = False) -> str:
    """Path of ffmpeg, or an AutomixError that says how to install it."""
    exe, has_rb = find_ffmpeg()
    if exe is None:
        raise AutomixError(f"{not_found_text()}. {install_hint(rubberband)}")
    if rubberband and not has_rb:
        raise AutomixError(f"ffmpeg at {exe} was built without the rubberband filter, which mixing needs. {install_hint()}")
    return exe


def error_text(stderr: bytes | str | None, limit: int = 300) -> str:
    """The last meaningful lines of ffmpeg's stderr."""
    if isinstance(stderr, bytes):
        stderr = stderr.decode("utf-8", "replace")
    lines = [ln.strip() for ln in (stderr or "").splitlines() if ln.strip()]
    return " / ".join(lines[-2:])[-limit:]


def run_ffmpeg(args: list[str], what: str, rubberband: bool = False) -> subprocess.CompletedProcess:
    """Run ``ffmpeg <args>``. ``what`` completes the sentence "ffmpeg could not ..." when it fails."""
    exe = ffmpeg_exe(rubberband)
    try:
        return subprocess.run([exe, "-v", "error", "-nostdin", *args], check=True, capture_output=True)
    except subprocess.CalledProcessError as e:
        raise AutomixError(f"ffmpeg could not {what}: {error_text(e.stderr) or f'exit status {e.returncode}'}") from e
