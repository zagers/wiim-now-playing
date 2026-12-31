import json
from pathlib import Path

from wiim_now_playing.wiim import Track, parse_meta, parse_status

FIX = Path(__file__).parent / "fixtures"


def test_parse_meta_handles_trailing_space_key():
    meta = json.loads((FIX / "get_meta_info.json").read_text())
    track = parse_meta(
        meta,
        status={"status": "play", "mode": "10", "curpos": "35030", "totlen": "0"},
    )
    assert track is not None
    assert (track.title, track.artist, track.album) == (
        "Looking Back",
        "Lord Huron",
        "Another Glory",
    )
    assert track.art_url == "http://img.radioparadise.com/covers/l/22505.jpg"
    assert track.is_playing is True
    assert track.is_live is True


def test_parse_meta_returns_none_when_empty():
    assert parse_meta({"metaData": {}}, status={"status": "stop"}) is None


def test_parse_status_detects_pause_and_progress():
    track = parse_status(
        {"status": "pause", "mode": "31", "curpos": "30", "totlen": "200"}, {}
    )
    assert track.is_playing is False
    assert track.is_live is False
    assert track.position == 30 and track.duration == 200
    assert track.source == "Spotify"


def test_parse_status_decodes_hex_metadata_fields():
    status = {
        "status": "play",
        "mode": "10",
        "curpos": "1234",
        "totlen": "0",
        "Title": "506C75732074C3B474",  # Plus tôt
        "Artist": "416C6578616E64726120537472C3A96C69736B69",  # Alexandra Stréliski
        "Album": "416E6F7468657220476C6F7279",  # Another Glory
    }
    track = parse_status(status, {})
    assert track.title == "Plus tôt"
    assert track.artist == "Alexandra Stréliski"
    assert track.album == "Another Glory"


def test_parse_meta_uses_status_hex_metadata_when_meta_empty():
    status = {
        "status": "play",
        "mode": "10",
        "curpos": "1234",
        "totlen": "0",
        "Title": "506C75732074C3B474",
        "Artist": "416C6578616E64726120537472C3A96C69736B69",
        "Album": "416E6F7468657220476C6F7279",
    }
    track = parse_meta({"metaData": {}}, status=status)
    assert track is not None
    assert track.title == "Plus tôt"
    assert track.artist == "Alexandra Stréliski"
    assert track.album == "Another Glory"
    assert track.is_playing is True
    assert track.is_live is True


def test_parse_status_ignores_non_hex_metadata_fields():
    status = {
        "status": "play",
        "mode": "10",
        "curpos": "0",
        "totlen": "0",
        "Title": "un_known",
        "Artist": "not-hex!",
    }
    track = parse_status(status, {})
    assert track.title == ""
    assert track.artist == ""
