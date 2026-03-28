"""Tests for database_url in AppConfig."""

from __future__ import annotations

import json
import tempfile
from pathlib import Path

import yaml

from deerflow.config.app_config import AppConfig, reset_app_config, get_app_config

_SANDBOX = {"use": "deerflow.sandbox.local:LocalSandboxProvider"}
_EXTENSIONS = {"mcpServers": {}, "skills": {}}
_DEFAULT_DB_URL = "postgresql://deerflow:deerflow@localhost:5432/deerflow"


def _write_extensions(path: Path) -> None:
    path.write_text(json.dumps(_EXTENSIONS), encoding="utf-8")


def test_database_url_attribute_exists_with_default():
    """AppConfig must expose a database_url attribute that defaults to the standard URL."""
    config = AppConfig(sandbox=_SANDBOX)
    assert hasattr(config, "database_url")
    assert config.database_url == _DEFAULT_DB_URL


def test_database_url_loaded_from_config_file(tmp_path, monkeypatch):
    """database_url is populated from config.yaml database.url field."""
    expected_url = "postgresql://user:pass@db-host:5432/mydb"
    config_path = tmp_path / "config.yaml"
    extensions_path = tmp_path / "extensions_config.json"
    _write_extensions(extensions_path)
    config_path.write_text(
        yaml.safe_dump(
            {
                "sandbox": _SANDBOX,
                "database": {"url": expected_url},
            }
        ),
        encoding="utf-8",
    )

    monkeypatch.setenv("DEER_FLOW_CONFIG_PATH", str(config_path))
    monkeypatch.setenv("DEER_FLOW_EXTENSIONS_CONFIG_PATH", str(extensions_path))
    reset_app_config()

    try:
        cfg = get_app_config()
        assert cfg.database_url == expected_url
    finally:
        reset_app_config()


def test_database_url_default_when_database_section_absent(tmp_path, monkeypatch):
    """When the database section is missing, database_url falls back to the default."""
    config_path = tmp_path / "config.yaml"
    extensions_path = tmp_path / "extensions_config.json"
    _write_extensions(extensions_path)
    config_path.write_text(
        yaml.safe_dump({"sandbox": _SANDBOX}),
        encoding="utf-8",
    )

    monkeypatch.setenv("DEER_FLOW_CONFIG_PATH", str(config_path))
    monkeypatch.setenv("DEER_FLOW_EXTENSIONS_CONFIG_PATH", str(extensions_path))
    reset_app_config()

    try:
        cfg = get_app_config()
        assert cfg.database_url == _DEFAULT_DB_URL
    finally:
        reset_app_config()


def test_database_url_env_var_default_syntax(tmp_path, monkeypatch):
    """${VAR:-default} syntax in database.url is resolved correctly."""
    config_path = tmp_path / "config.yaml"
    extensions_path = tmp_path / "extensions_config.json"
    _write_extensions(extensions_path)
    # Use a literal string (not shell-expanded) that matches the ${VAR:-default} syntax
    config_path.write_text(
        "sandbox:\n  use: deerflow.sandbox.local:LocalSandboxProvider\n"
        "database:\n  url: ${MY_DB_URL:-postgresql://deerflow:deerflow@localhost:5432/deerflow}\n",
        encoding="utf-8",
    )

    monkeypatch.setenv("DEER_FLOW_CONFIG_PATH", str(config_path))
    monkeypatch.setenv("DEER_FLOW_EXTENSIONS_CONFIG_PATH", str(extensions_path))
    monkeypatch.delenv("MY_DB_URL", raising=False)
    reset_app_config()

    try:
        cfg = get_app_config()
        assert cfg.database_url == _DEFAULT_DB_URL
    finally:
        reset_app_config()


def test_database_url_env_var_overrides_default(tmp_path, monkeypatch):
    """When the env var in ${VAR:-default} is set, its value is used."""
    custom_url = "postgresql://custom:secret@remote:5432/prod"
    config_path = tmp_path / "config.yaml"
    extensions_path = tmp_path / "extensions_config.json"
    _write_extensions(extensions_path)
    config_path.write_text(
        "sandbox:\n  use: deerflow.sandbox.local:LocalSandboxProvider\n"
        "database:\n  url: ${MY_DB_URL:-postgresql://deerflow:deerflow@localhost:5432/deerflow}\n",
        encoding="utf-8",
    )

    monkeypatch.setenv("DEER_FLOW_CONFIG_PATH", str(config_path))
    monkeypatch.setenv("DEER_FLOW_EXTENSIONS_CONFIG_PATH", str(extensions_path))
    monkeypatch.setenv("MY_DB_URL", custom_url)
    reset_app_config()

    try:
        cfg = get_app_config()
        assert cfg.database_url == custom_url
    finally:
        reset_app_config()
