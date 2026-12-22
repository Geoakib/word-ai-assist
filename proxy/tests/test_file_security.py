from __future__ import annotations

import os
import stat
import subprocess
from pathlib import Path

import pytest

from app.file_security import allow_plaintext_env_key, secure_directory, secure_file


def test_allow_plaintext_env_key_requires_explicit_truthy_value(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("WORD_AI_ASSIST_ALLOW_ENV_KEY", raising=False)
    assert allow_plaintext_env_key() is False
    for value in ("0", "off", "false", ""):
        monkeypatch.setenv("WORD_AI_ASSIST_ALLOW_ENV_KEY", value)
        assert allow_plaintext_env_key() is False
    for value in ("1", "true", "YES", "on"):
        monkeypatch.setenv("WORD_AI_ASSIST_ALLOW_ENV_KEY", value)
        assert allow_plaintext_env_key() is True


def test_secure_file_rejects_missing_or_directory_paths(tmp_path: Path) -> None:
    assert secure_file(tmp_path / "missing.env") is False
    assert secure_file(tmp_path) is False
    assert secure_directory(tmp_path / "missing-dir") is False
    assert secure_directory(tmp_path / "missing-dir-file.txt") is False


def test_secure_file_restricts_env_permissions(tmp_path: Path) -> None:
    target = tmp_path / ".env"
    target.write_text("API_KEY=test-only\n", encoding="utf-8")
    assert secure_file(target) is True
    if os.name == "nt":
        output = subprocess.check_output(["icacls", str(target)], text=True)
        assert "Authenticated Users" not in output
        assert "BUILTIN\\Users" not in output
        assert "SYSTEM" in output
        assert "Administrators" in output
    else:
        assert stat.S_IMODE(target.stat().st_mode) == 0o600


def test_secure_directory_restricts_created_logs_permissions(tmp_path: Path) -> None:
    log_dir = tmp_path / "logs"
    log_dir.mkdir()
    assert secure_directory(log_dir) is True
    log_file = log_dir / "requests.jsonl"
    log_file.write_text("{}\n", encoding="utf-8")
    if os.name == "nt":
        output = subprocess.check_output(["icacls", str(log_dir)], text=True)
        assert "Authenticated Users" not in output
        assert "BUILTIN\\Users" not in output
        child = subprocess.check_output(["icacls", str(log_file)], text=True)
        assert "Authenticated Users" not in child
    else:
        assert stat.S_IMODE(log_dir.stat().st_mode) == 0o700
