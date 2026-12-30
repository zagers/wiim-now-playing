import os
import stat
import threading
from pathlib import Path

import wiim_art.settings as settings
from wiim_art.settings import EnvSettingsStore

KNOWN_KEYS = [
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
]


def test_read_returns_known_keys_with_empty_missing_values(tmp_path: Path):
    env = tmp_path / ".env"
    env.write_text(
        "# comment\n"
        "WIIM_HOST=wiim.local\n"
        "CLOCK_STYLE=flip\n"
        "UNKNOWN=keep\n"
    )

    values = EnvSettingsStore(env).read()

    assert values["WIIM_HOST"] == "wiim.local"
    assert values["CLOCK_STYLE"] == "flip"
    assert set(values) == set(KNOWN_KEYS)
    assert values["TIDBYT_DEVICE_ID"] == ""


def test_update_preserves_comments_unknown_keys_and_appends_missing(tmp_path: Path):
    env = tmp_path / ".env"
    env.write_text(
        "# keep me\n"
        "WIIM_HOST=old.local\n"
        "UNKNOWN=keep\n"
    )
    store = EnvSettingsStore(env)

    result = store.update(
        {
            "WIIM_HOST": "new.local",
            "TIDBYT_DEVICE_ID": "device",
            "TIDBYT_API_TOKEN": "token",
            "TIDBYT_INSTALLATION_ID": "wiimart",
            "POLL_SECONDS": "2",
            "CLOCK_STYLE": "nixie",
            "DISCOGS_TOKEN": "discogs",
            "DISCOGS_USERNAME": "user",
            "VINYL_BIND": "0.0.0.0",
            "VINYL_PORT": "8787",
            "VINYL_TOKEN": "vinyl",
        }
    )

    text = env.read_text()
    assert "# keep me\n" in text
    assert "UNKNOWN=keep\n" in text
    assert "WIIM_HOST=new.local\n" in text
    assert "TIDBYT_DEVICE_ID=device\n" in text
    assert "CLOCK_STYLE=nixie\n" in text
    assert result["WIIM_HOST"] == "new.local"
    assert result["VINYL_TOKEN"] == "vinyl"
    assert store.read()["DISCOGS_TOKEN"] == "discogs"


def test_update_blank_secrets_keep_existing_values(tmp_path: Path):
    env = tmp_path / ".env"
    env.write_text(
        "TIDBYT_API_TOKEN=old-tidbyt\n"
        "DISCOGS_TOKEN=old-discogs\n"
        "VINYL_TOKEN=old-vinyl\n"
        "AUDD_API_KEY=old-audd\n"
    )
    store = EnvSettingsStore(env)

    result = store.update(
        {
            "TIDBYT_API_TOKEN": "",
            "DISCOGS_TOKEN": "",
            "VINYL_TOKEN": "",
            "AUDD_API_KEY": "",
            "CLOCK_STYLE": "basic",
        }
    )

    text = env.read_text()
    assert "TIDBYT_API_TOKEN=old-tidbyt\n" in text
    assert "DISCOGS_TOKEN=old-discogs\n" in text
    assert "VINYL_TOKEN=old-vinyl\n" in text
    assert "AUDD_API_KEY=old-audd\n" in text
    assert result["TIDBYT_API_TOKEN"] == "old-tidbyt"
    assert result["DISCOGS_TOKEN"] == "old-discogs"
    assert result["VINYL_TOKEN"] == "old-vinyl"
    assert result["AUDD_API_KEY"] == "old-audd"


def test_read_strips_inline_comments(tmp_path: Path):
    env = tmp_path / ".env"
    env.write_text(
        "VINYL_BIND=0.0.0.0 # listen on LAN\n"
        'VINYL_TOKEN="abc#def" # comment\n'
        "CLOCK_STYLE=flip # clock\n"
    )
    values = EnvSettingsStore(env).read()
    assert values["VINYL_BIND"] == "0.0.0.0"
    assert values["VINYL_TOKEN"] == "abc#def"
    assert values["CLOCK_STYLE"] == "flip"


def test_update_quotes_values_containing_hash(tmp_path: Path):
    env = tmp_path / ".env"
    env.write_text("CLOCK_STYLE=basic\n")
    store = EnvSettingsStore(env)

    result = store.update({"CLOCK_STYLE": "basic", "VINYL_TOKEN": "abc#def"})

    assert result["VINYL_TOKEN"] == "abc#def"
    assert store.read()["VINYL_TOKEN"] == "abc#def"


def test_update_round_trips_hash_value_with_both_quotes(tmp_path: Path):
    env = tmp_path / ".env"
    env.write_text("CLOCK_STYLE=basic\n")
    store = EnvSettingsStore(env)
    value = 'a"b\'c#d'

    result = store.update({"CLOCK_STYLE": "basic", "VINYL_TOKEN": value})

    assert result["VINYL_TOKEN"] == value
    assert store.read()["VINYL_TOKEN"] == value


def test_update_round_trips_quoted_values_without_hash(tmp_path: Path):
    env = tmp_path / ".env"
    env.write_text("CLOCK_STYLE=basic\n")
    store = EnvSettingsStore(env)
    value = '"starts_with_quote'

    result = store.update({"CLOCK_STYLE": "basic", "VINYL_TOKEN": value})

    assert result["VINYL_TOKEN"] == value
    assert store.read()["VINYL_TOKEN"] == value


def test_update_rejects_newlines_in_values(tmp_path: Path):
    env = tmp_path / ".env"
    env.write_text("CLOCK_STYLE=basic\n")
    store = EnvSettingsStore(env)

    import pytest
    with pytest.raises(ValueError, match="newlines"):
        store.update({"CLOCK_STYLE": "basic\nINJECTED=1"})

    with pytest.raises(ValueError, match="newlines"):
        store.update({"CLOCK_STYLE": "basic\rINJECTED=1"})



def test_update_tightens_world_readable_env_mode(tmp_path: Path):
    env = tmp_path / ".env"
    env.write_text("CLOCK_STYLE=basic\n")
    os.chmod(env, 0o644)

    EnvSettingsStore(env).update({"CLOCK_STYLE": "flip"})

    assert stat.S_IMODE(env.stat().st_mode) == 0o600


def test_update_preserves_env_file_mode(tmp_path: Path):
    env = tmp_path / ".env"
    env.write_text("CLOCK_STYLE=basic\n")
    os.chmod(env, 0o600)

    EnvSettingsStore(env).update({"CLOCK_STYLE": "flip"})

    assert stat.S_IMODE(env.stat().st_mode) == 0o600
    assert EnvSettingsStore(env).read()["CLOCK_STYLE"] == "flip"


def test_concurrent_updates_do_not_collide_on_temp_file(
    tmp_path: Path, monkeypatch
):
    env = tmp_path / ".env"
    env.write_text("")
    store = EnvSettingsStore(env)
    replaced = []
    original_replace = settings.os.replace

    def record_replace(src, dst):
        replaced.append(Path(src).name)
        return original_replace(src, dst)

    monkeypatch.setattr(settings.os, "replace", record_replace)

    keys = ["WIIM_HOST", "TIDBYT_DEVICE_ID", "POLL_SECONDS", "CLOCK_STYLE"]
    base = {key: f"base-{key}" for key in settings.KNOWN_KEYS if key not in settings.SECRET_KEYS}
    threads = [
        threading.Thread(
            target=store.update, args=({**base, key: f"value-{key}"},)
        )
        for key in keys
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=5)

    assert len(replaced) == len(keys)
    assert len(set(replaced)) == len(keys)
    final = store.read()
    for key in settings.KNOWN_KEYS:
        if key in settings.SECRET_KEYS:
            assert final[key] == ""
        elif key in keys:
            assert final[key] in {f"base-{key}", f"value-{key}"}
        else:
            assert final[key] == f"base-{key}"
