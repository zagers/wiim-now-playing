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
    "LISTEN_ENABLED",
    "AUDD_API_KEY",
    "LISTEN_DEVICE",
    "LISTEN_SECONDS",
    "LISTEN_INTERVAL_SECONDS",
)


@pytest.fixture(autouse=True)
def _clean_environment(monkeypatch):
    for key in KEYS:
        monkeypatch.delenv(key, raising=False)


def test_load_dotenv_ignores_comments_and_quotes(tmp_path: Path):
    env = tmp_path / ".env"
    env.write_text('A=1\n# comment\nB="two"\n\nC=three\n')
    assert load_dotenv(env) == {"A": "1", "B": "two", "C": "three"}


def test_load_dotenv_strips_inline_comments_but_keeps_quoted_hash(tmp_path: Path):
    env = tmp_path / ".env"
    env.write_text(
        "VINYL_BIND=0.0.0.0        # listen on LAN so your phone can reach it\n"
        "AUDD_API_KEY=your-key     # optional\n"
        'TOKEN="abc#def"  # comment\n'
        "SINGLE='ghi#jkl' # comment\n"
    )
    assert load_dotenv(env) == {
        "VINYL_BIND": "0.0.0.0",
        "AUDD_API_KEY": "your-key",
        "TOKEN": "abc#def",
        "SINGLE": "ghi#jkl",
    }


def test_config_requires_vinyl_token_for_non_loopback_bind(tmp_path: Path):
    env = tmp_path / ".env"
    env.write_text(
        "TIDBYT_DEVICE_ID=test-device\n"
        "TIDBYT_API_TOKEN=test-token\n"
        "VINYL_BIND=0.0.0.0\n"
        "VINYL_PORT=8787\n"
    )
    try:
        Config.load(env)
    except ValueError as exc:
        assert "VINYL_TOKEN" in str(exc)
    else:
        raise AssertionError("expected ValueError")


def test_config_allows_loopback_without_vinyl_token(tmp_path: Path):
    env = tmp_path / ".env"
    env.write_text(
        "TIDBYT_DEVICE_ID=test-device\n"
        "TIDBYT_API_TOKEN=test-token\n"
        "VINYL_BIND=127.0.0.1\n"
        "VINYL_PORT=8787\n"
    )
    config = Config.load(env)
    assert config.vinyl_port == 8787
    assert config.vinyl_token is None


def test_config_requires_vinyl_token_when_listen_enabled(tmp_path: Path):
    env = tmp_path / ".env"
    env.write_text(
        "TIDBYT_DEVICE_ID=test-device\n"
        "TIDBYT_API_TOKEN=test-token\n"
        "VINYL_BIND=127.0.0.1\n"
        "VINYL_PORT=8787\n"
        "LISTEN_ENABLED=1\n"
    )
    with pytest.raises(ValueError, match="VINYL_TOKEN is required when LISTEN_ENABLED is on"):
        Config.load(env)



def test_config_allows_ipv4_loopback_range_without_vinyl_token(tmp_path: Path):
    env = tmp_path / ".env"
    env.write_text(
        "TIDBYT_DEVICE_ID=test-device\n"
        "TIDBYT_API_TOKEN=test-token\n"
        "VINYL_BIND=127.0.0.2\n"
        "VINYL_PORT=8787\n"
    )
    config = Config.load(env)
    assert config.vinyl_bind == "127.0.0.2"
    assert config.vinyl_token is None


def test_config_allows_non_loopback_with_vinyl_token(tmp_path: Path):
    env = tmp_path / ".env"
    env.write_text(
        "TIDBYT_DEVICE_ID=test-device\n"
        "TIDBYT_API_TOKEN=test-token\n"
        "VINYL_BIND=::\n"
        "VINYL_PORT=8787\n"
        "VINYL_TOKEN=secret\n"
    )
    config = Config.load(env)
    assert config.vinyl_bind == "::"
    assert config.vinyl_token == "secret"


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


def test_config_loads_listen_defaults_and_values(tmp_path: Path):
    env = tmp_path / ".env"
    base = "TIDBYT_DEVICE_ID=test-device\nTIDBYT_API_TOKEN=test-token\n"
    env.write_text(base)
    config = Config.load(env)
    assert config.listen_enabled is False
    assert config.audd_api_key == "test"
    assert config.listen_device == "default"
    assert config.listen_seconds == 10
    assert config.listen_interval_seconds == 20

    env.write_text(
        base
        + "VINYL_TOKEN=token\n"
        + "LISTEN_ENABLED=1\n"
        + "AUDD_API_KEY=custom-key\n"
        + "LISTEN_DEVICE=plughw:1,0\n"
        + "LISTEN_SECONDS=8\n"
        + "LISTEN_INTERVAL_SECONDS=30\n"
    )
    config = Config.load(env)
    assert config.listen_enabled is True
    assert config.audd_api_key == "custom-key"
    assert config.listen_device == "plughw:1,0"
    assert config.listen_seconds == 8
    assert config.listen_interval_seconds == 30


def test_config_clamps_out_of_range_listen_numbers(tmp_path: Path):
    env = tmp_path / ".env"
    env.write_text(
        "TIDBYT_DEVICE_ID=test-device\n"
        "TIDBYT_API_TOKEN=test-token\n"
        "LISTEN_SECONDS=99\n"
        "LISTEN_INTERVAL_SECONDS=1\n"
    )
    config = Config.load(env)
    assert config.listen_seconds == 20
    assert config.listen_interval_seconds == 5

