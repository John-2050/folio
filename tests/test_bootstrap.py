import json
import os
import subprocess
import sys

import pytest
from cryptography.fernet import Fernet

from folio.bootstrap import credentials
from folio.storage import Store


def test_generates_and_reuses_local_credentials(tmp_path, monkeypatch):
    monkeypatch.delenv("FOLIO_KEY", raising=False)
    monkeypatch.delenv("FOLIO_PASSWORD", raising=False)
    first = credentials(tmp_path)
    assert Fernet(first["key"].encode())
    assert len(first["password"]) >= 16
    assert credentials(tmp_path) == first
    assert json.loads((tmp_path / "credentials.json").read_text()) == first


def test_requires_original_credentials_for_existing_database(tmp_path, monkeypatch):
    monkeypatch.delenv("FOLIO_KEY", raising=False)
    monkeypatch.delenv("FOLIO_PASSWORD", raising=False)
    (tmp_path / "folio.db").touch()
    with pytest.raises(RuntimeError, match="original"):
        credentials(tmp_path)
    assert not (tmp_path / "credentials.json").exists()


def test_respects_explicit_credentials(tmp_path, monkeypatch):
    key = Fernet.generate_key().decode()
    monkeypatch.setenv("FOLIO_KEY", key)
    monkeypatch.setenv("FOLIO_PASSWORD", "testing-password-123")
    assert credentials(tmp_path) == {"key": key, "password": "testing-password-123"}
    assert not (tmp_path / "credentials.json").exists()
    monkeypatch.delenv("FOLIO_PASSWORD")
    with pytest.raises(RuntimeError, match="both"):
        credentials(tmp_path)


def test_recovery_uses_generated_credentials(tmp_path, monkeypatch):
    monkeypatch.delenv("FOLIO_KEY", raising=False)
    monkeypatch.delenv("FOLIO_PASSWORD", raising=False)
    generated = credentials(tmp_path)
    Store(tmp_path / "folio.db", generated["key"])
    env = {**os.environ, "FOLIO_DATA": str(tmp_path)}
    result = subprocess.run(
        [sys.executable, "-m", "folio.recovery", "admin"],
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )
    assert result.stdout.startswith("Single-use recovery code")
