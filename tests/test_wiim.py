import json
from pathlib import Path

from wiim_art.wiim import Track, parse_meta, parse_status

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
