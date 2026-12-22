from __future__ import annotations

import os
import re
import shutil
import subprocess
from pathlib import Path

_SID_RE = re.compile(r"S-\d+(?:-\d+)+")
_WINDOWS_WELL_KNOWN = ("S-1-5-18", "S-1-5-32-544")
_ALLOW_ENV_KEY_VALUES = frozenset({"1", "true", "yes", "on"})
_SID_CACHE: str | None = None


def allow_plaintext_env_key() -> bool:
    """Plaintext .env key storage requires an explicit opt-in."""
    raw = os.environ.get("WORD_AI_ASSIST_ALLOW_ENV_KEY", "").strip().lower()
    return raw in _ALLOW_ENV_KEY_VALUES


def _current_user_sid() -> str | None:
    global _SID_CACHE
    if _SID_CACHE:
        return _SID_CACHE
    whoami = shutil.which("whoami")
    if not whoami:
        return None
    try:
        output = subprocess.check_output(
            [whoami, "/user", "/fo", "csv", "/nh"],
            text=True,
            timeout=10,
            stderr=subprocess.DEVNULL,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    match = _SID_RE.search(output)
    if not match:
        return None
    _SID_CACHE = match.group(0)
    return _SID_CACHE


def _apply_icacls(target: Path, *, directory: bool) -> bool:
    icacls = shutil.which("icacls")
    sid = _current_user_sid()
    if not icacls or not sid:
        return False
    inheritance = "(OI)(CI)(F)" if directory else "(F)"
    grants = [
        f"*{sid}:{inheritance}",
        f"*{_WINDOWS_WELL_KNOWN[0]}:(OI)(CI)(F)" if directory else f"*{_WINDOWS_WELL_KNOWN[0]}:(F)",
        f"*{_WINDOWS_WELL_KNOWN[1]}:(OI)(CI)(F)" if directory else f"*{_WINDOWS_WELL_KNOWN[1]}:(F)",
    ]
    try:
        result = subprocess.run(
            [icacls, str(target), "/inheritance:r", "/grant:r", *grants],
            capture_output=True,
            text=True,
            timeout=20,
        )
    except (OSError, subprocess.SubprocessError):
        return False
    return result.returncode == 0


def secure_file(path: Path | str) -> bool:
    """Restrict a secret-bearing file to the current user, SYSTEM, and Administrators.

    On Windows this replaces inherited ACLs with an explicit DACL; POSIX uses 0600.
    Returns False when the platform tooling could not apply the restriction.
    """
    target = Path(path)
    if not target.exists() or target.is_dir():
        return False
    if os.name == "nt":
        return _apply_icacls(target, directory=False)
    try:
        os.chmod(target, 0o600)
        return True
    except OSError:
        return False


def secure_directory(path: Path | str) -> bool:
    target = Path(path)
    if not target.exists() or not target.is_dir():
        return False
    if os.name == "nt":
        return _apply_icacls(target, directory=True)
    try:
        os.chmod(target, 0o700)
        return True
    except OSError:
        return False
