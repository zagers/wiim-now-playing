from pathlib import Path

import pytest

from wiim_art.config import Config, load_dotenv

KEYS = (
    "WIIM_HOST",
    "TIDBYT_DEVICE_ID",
    "TIDBYT_API_TOKEN",
    "TIDBYT_INSTALLATION_ID",
    "POLL_SECONDS",
    "CLOCK_STYLE",
    "DISCOGS_TOKEN",
    "DISCOGS_USERNAME",
    "VINYL_BIND",
    "VINYL_PORT",
    "VINYL_TOKEN",
)


@pytest.fixture(autouse=True)
def _clean_environment(monkeypatch):
    for key in KEYS:
        monkeypatch.delenv(key, raising=False)


def test_load_dotenv_ignores_comments_and_quotes(tmp_path: Path):
    env = tmp_path / ".env"
    env.write_text('A=1\n# comment\nB="two"\n\nC=three\n')
    assert load_dotenv(env) == {"A": "1", "B": "two", "C": "three"}


def test_config_requires_token_and_device(tmp_path: Path):
    env = tmp_path / ".env"
    env.write_text("WIIM_HOST=wiim.local\n")
    try:
        Config.load(env)
    except ValueError as exc:
        assert "TIDBYT_API_TOKEN" in str(exc)
    else:
        raise AssertionError("expected ValueError")


def test_config_loads_env_from_working_directory(tmp_path: Path, monkeypatch):
    env = tmp_path / ".env"
    env.write_text(
        "WIIM_HOST=192.0.2.10\n"
        "TIDBYT_DEVICE_ID=test-device\n"
        "TIDBYT_API_TOKEN=test-token\n"
    )
    monkeypatch.chdir(tmp_path)
    config = Config.load()
    assert config.wiim_host == "192.0.2.10"
    assert config.tidbyt_device_id == "test-device"


def test_config_clock_style_defaults_and_normalizes(tmp_path: Path):
    env = tmp_path / ".env"
    env.write_text(
        "TIDBYT_DEVICE_ID=test-device\n"
        "TIDBYT_API_TOKEN=test-token\n"
    )
    assert Config.load(env).clock_style == "basic"

    env.write_text(
        "TIDBYT_DEVICE_ID=test-device\n"
        "TIDBYT_API_TOKEN=test-token\n"
        "CLOCK_STYLE=flip\n"
    )
    assert Config.load(env).clock_style == "flip"

    env.write_text(
        "TIDBYT_DEVICE_ID=test-device\n"
        "TIDBYT_API_TOKEN=test-token\n"
        "CLOCK_STYLE=nixie\n"
    )
    assert Config.load(env).clock_style == "nixie"

    env.write_text(
        "TIDBYT_DEVICE_ID=test-device\n"
        "TIDBYT_API_TOKEN=test-token\n"
        "CLOCK_STYLE=weird\n"
    )
    assert Config.load(env).clock_style == "basic"

def test_config_loads_discogs_and_vinyl_settings(tmp_path: Path):
    env = tmp_path / ".env"
    env.write_text(
        "TIDBYT_DEVICE_ID=test-device\n"
        "TIDBYT_API_TOKEN=test-token\n"
        "DISCOGS_TOKEN=discogs-token\n"
        "DISCOGS_USERNAME=myuser\n"
        "VINYL_BIND=0.0.0.0\n"
        "VINYL_PORT=8787\n"
        "VINYL_TOKEN=secret\n"
    )
    config = Config.load(env)
    assert config.discogs_token == "discogs-token"
    assert config.discogs_username == "myuser"
    assert config.vinyl_bind == "0.0.0.0"
    assert config.vinyl_port == 8787
    assert config.vinyl_token == "secret"


def test_config_vinyl_defaults_when_unset(tmp_path: Path):
    env = tmp_path / ".env"
    env.write_text(
        "TIDBYT_DEVICE_ID=test-device\n"
        "TIDBYT_API_TOKEN=test-token\n"
    )
    config = Config.load(env)
    assert config.discogs_token is None
    assert config.discogs_username is None
    assert config.vinyl_bind == "127.0.0.1"
    assert config.vinyl_port is None
    assert config.vinyl_token is None

