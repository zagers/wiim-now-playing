import json
import subprocess
import threading
from pathlib import Path
from types import SimpleNamespace

import pytest
import requests

from wiim_art.listen import (
    ListenConfig,
    ListenError,
    ListenSession,
    ListenState,
    RecognitionResult,
    listening_track,
    parse_audd,
    recognize_once,
)


def _track(title="A", artist="Artist", album="Album", track_id=None):
    from wiim_art.wiim import Track

    return Track(
        title=title,
        artist=artist,
        album=album,
        art_url=None,
        source="Detected",
        is_playing=True,
        is_live=True,
        position=0,
        duration=0,
        track_id=track_id,
    )


def test_listening_track_uses_lightweight_placeholder():
    track = listening_track()
    assert track.title == "Listening…"
    assert track.source == "Listening"
    assert track.is_playing is True
    assert track.art_url is None


def test_listen_state_defaults_to_idle():
    state = ListenState()
    assert state.enabled is False
    assert state.status == "idle"
    assert state.detected_track is None
    assert state.last_error is None


def test_listen_session_enable_and_disable_update_snapshot():
    session = ListenSession(ListenConfig(api_key="key"), recognizer=lambda config: None)
    session._state = ListenState(enabled=True, status="matched", detected_track=_track())

    assert session.disable() is True
    state = session.snapshot()
    assert state.enabled is False
    assert state.status == "idle"
    assert state.detected_track is None

    assert session.enable() is True
    state = session.snapshot()
    assert state.enabled is True
    assert state.status == "listening"
    assert state.detected_track is None
    assert state is not session._state

    session.disable()


def test_listen_session_rapid_enable_disable_cycles():
    active_runs = []

    def mock_recognizer(config, should_stop=None):
        active_runs.append(1)
        return _track()

    session = ListenSession(ListenConfig(api_key="key", interval_seconds=1), recognizer=mock_recognizer)
    for _ in range(10):
        assert session.enable() is True
        assert session.disable() is True

    # Final enable should reliably have a running worker thread
    assert session.enable() is True
    assert session.snapshot().enabled is True
    session.disable()


def test_listen_session_logs_sanitized_warning_on_failure(caplog):
    import logging

    def failing_recognizer(config, should_stop=None):
        raise ListenError("AudD error 900: unauthorized")

    session = ListenSession(ListenConfig(api_key="secret-abc"), recognizer=failing_recognizer)
    session.enable()
    with caplog.at_level(logging.WARNING, logger="wiim_art"):
        session.listen_once()

    session.disable()
    assert any("Listen recognition error" in r.message for r in caplog.records)





def test_parse_audd_accepts_valid_result_with_spotify_art():
    payload = {
        "status": "success",
        "result": {
            "title": "Over the Hills and Far Away",
            "artist": "Led Zeppelin",
            "album": "Houses of the Holy",
            "spotify": {
                "album": {
                    "images": [{"url": "https://i.scdn.co/image/art640"}]
                }
            },
        },
    }
    assert parse_audd(payload) == RecognitionResult(
        title="Over the Hills and Far Away",
        artist="Led Zeppelin",
        album="Houses of the Holy",
        art_url="https://i.scdn.co/image/art640",
    )


def test_parse_audd_extracts_apple_music_artwork_when_spotify_missing():
    payload = {
        "status": "success",
        "result": {
            "title": "Song",
            "artist": "Artist",
            "album": "Album",
            "apple_music": {
                "artwork": {
                    "url": "https://is1-ssl.mzstatic.com/image/{w}x{h}bb.jpg"
                }
            },
        },
    }
    assert parse_audd(payload) == RecognitionResult(
        title="Song",
        artist="Artist",
        album="Album",
        art_url="https://is1-ssl.mzstatic.com/image/600x600bb.jpg",
    )


def test_parse_audd_returns_none_for_no_match():
    assert parse_audd({"status": "success", "result": None}) is None
    assert parse_audd({}) is None
    assert parse_audd(None) is None
    assert parse_audd({"status": "success", "result": {"title": ""}}) is None


def test_parse_audd_raises_listen_error_on_api_error():
    payload = {
        "status": "error",
        "error": {"error_code": 900, "error_message": "User with the API key does not exist"},
    }
    with pytest.raises(ListenError, match="AudD error 900: User with the API key does not exist"):
        parse_audd(payload)



def _audd_payload():
    return {
        "status": "success",
        "result": {
            "title": "Song",
            "artist": "Artist",
            "album": "Album",
            "spotify": {
                "album": {
                    "images": [{"url": "https://i.scdn.co/image/art640"}]
                }
            },
        },
    }


def test_recognize_once_builds_detected_track_and_deletes_audio(monkeypatch, tmp_path):
    monkeypatch.setattr(
        "wiim_art.listen.tempfile.gettempdir", lambda: str(tmp_path)
    )
    calls = []
    paths = []

    def fake_run(args, **kwargs):
        calls.append(list(args))
        if args[0] == "arecord":
            path = Path(args[-1])
            path.write_bytes(b"RIFF" + b"\x00" * 100)
            paths.append(path)
            return SimpleNamespace(returncode=0, stdout="", stderr="")
        raise AssertionError(f"unexpected command: {args}")

    request_calls = []

    def fake_post(url, data=None, files=None, timeout=None, headers=None):
        request_calls.append((url, dict(data or {}), timeout))
        return SimpleNamespace(
            raise_for_status=lambda: None,
            json=lambda: _audd_payload(),
        )

    monkeypatch.setattr("wiim_art.listen.subprocess.run", fake_run)
    monkeypatch.setattr("wiim_art.listen.requests.post", fake_post)

    track = recognize_once(
        ListenConfig(api_key="my-key", device="plughw:1,0", seconds=8)
    )

    assert track is not None
    assert track.title == "Song"
    assert track.artist == "Artist"
    assert track.album == "Album"
    assert track.art_url == "https://i.scdn.co/image/art640"
    assert track.source == "Detected"
    assert track.is_playing is True
    assert calls[0][:5] == ["arecord", "-q", "-D", "plughw:1,0", "-d"]
    assert calls[0][-3:] == ["-t", "wav", str(paths[0])]
    assert request_calls[0][0] == "https://api.audd.io/"
    assert request_calls[0][1]["api_token"] == "my-key"
    assert "apple_music" in request_calls[0][1]["return"]
    assert not paths[0].exists()


def test_recognize_once_cleans_up_file_on_request_error(monkeypatch, tmp_path):
    monkeypatch.setattr(
        "wiim_art.listen.tempfile.gettempdir", lambda: str(tmp_path)
    )
    paths = []

    def fake_run(args, **kwargs):
        if args[0] == "arecord":
            path = Path(args[-1])
            path.write_bytes(b"RIFF")
            paths.append(path)
            return SimpleNamespace(returncode=0, stdout="", stderr="")
        raise AssertionError(f"unexpected command: {args}")

    def fake_post(*a, **k):
        raise requests.RequestException("network down")

    monkeypatch.setattr("wiim_art.listen.subprocess.run", fake_run)
    monkeypatch.setattr("wiim_art.listen.requests.post", fake_post)

    with pytest.raises(ListenError, match="network down|RequestException"):
        recognize_once(ListenConfig(api_key="key", device="plughw:1,0", seconds=8))

    assert len(paths) == 1
    assert not paths[0].exists()


def test_recognize_once_returns_none_for_no_match(monkeypatch):
    def fake_run(args, **kwargs):
        if args[0] == "arecord":
            Path(args[-1]).write_bytes(b"RIFF")
        return SimpleNamespace(returncode=0, stdout="", stderr="")

    monkeypatch.setattr("wiim_art.listen.subprocess.run", fake_run)
    monkeypatch.setattr(
        "wiim_art.listen.requests.post",
        lambda *a, **k: SimpleNamespace(
            raise_for_status=lambda: None,
            json=lambda: {"status": "success", "result": None},
        ),
    )
    assert recognize_once(ListenConfig(api_key="key")) is None


def test_recognize_once_aborts_upload_when_stopped(monkeypatch, tmp_path):
    monkeypatch.setattr(
        "wiim_art.listen.tempfile.gettempdir", lambda: str(tmp_path)
    )
    paths = []
    post_called = []

    def fake_run(args, **kwargs):
        if args[0] == "arecord":
            path = Path(args[-1])
            path.write_bytes(b"RIFF")
            paths.append(path)
            return SimpleNamespace(returncode=0, stdout="", stderr="")
        raise AssertionError(f"unexpected command: {args}")

    def fake_post(*a, **k):
        post_called.append(True)
        return SimpleNamespace(raise_for_status=lambda: None, json=lambda: _audd_payload())

    monkeypatch.setattr("wiim_art.listen.subprocess.run", fake_run)
    monkeypatch.setattr("wiim_art.listen.requests.post", fake_post)

    track = recognize_once(
        ListenConfig(api_key="key", device="plughw:1,0", seconds=8),
        should_stop=lambda: True,
    )

    assert track is None
    assert post_called == []
    assert not paths[0].exists()


def test_recognize_once_requires_api_key():
    with pytest.raises(ListenError, match="AUDD_API_KEY"):
        recognize_once(ListenConfig(api_key=""))




class _FakeRecognizer:
    def __init__(self, *results):
        self.results = list(results)

    def __call__(self, config):
        result = self.results.pop(0) if len(self.results) > 1 else self.results[0]
        if isinstance(result, Exception):
            raise result
        return result


def _armed_session(recognizer, on_change=None):
    session = ListenSession(
        ListenConfig(api_key="key"), recognizer=recognizer, on_change=on_change
    )
    session._state = ListenState(enabled=True, status="listening")
    return session


def test_listen_once_changes_track_only_for_new_identity():
    first = _track("Song", track_id="mbid:1")
    same_song = _track("Song", track_id="mbid:2")
    next_song = _track("Next", track_id="mbid:3")
    changes = []
    session = _armed_session(
        _FakeRecognizer(first, same_song, next_song),
        on_change=lambda: changes.append(True),
    )

    session.listen_once()
    assert session.snapshot().detected_track.track_id == "mbid:1"
    assert session.snapshot().status == "matched"
    assert len(changes) == 1

    session.listen_once()
    assert session.snapshot().detected_track.track_id == "mbid:1"
    assert len(changes) == 1

    session.listen_once()
    assert session.snapshot().detected_track.title == "Next"
    assert len(changes) == 2


def test_listen_once_keeps_detected_track_on_no_match_and_error():
    detected = _track("Song", track_id="mbid:1")
    session = _armed_session(_FakeRecognizer(None, RuntimeError("boom")))
    session._state = ListenState(enabled=True, status="matched", detected_track=detected)

    session.listen_once()
    state = session.snapshot()
    assert state.detected_track is detected
    assert state.status == "matched"
    assert state.last_error is None

    session.listen_once()
    state = session.snapshot()
    assert state.detected_track is detected
    assert state.status == "error"
    assert state.last_error == "boom"


def test_enable_twice_preserves_detected_track():
    gate = threading.Event()
    session = ListenSession(
        ListenConfig(api_key="key"), recognizer=lambda config: gate.wait(0.1)
    )
    detected = _track("Song", track_id="mbid:1")
    session._state = ListenState(enabled=True, status="matched", detected_track=detected)

    assert session.enable() is False
    state = session.snapshot()
    assert state.status == "matched"
    assert state.detected_track is detected

    session.disable()
    gate.set()


def test_disable_during_recognition_keeps_session_disabled():
    entered = threading.Event()
    release = threading.Event()

    def recognizer(config):
        entered.set()
        release.wait(timeout=1)
        return _track("Song", track_id="mbid:1")

    session = ListenSession(ListenConfig(api_key="key"), recognizer=recognizer)
    assert session.enable() is True
    assert entered.wait(timeout=1)
    assert session.disable() is True
    release.set()
    session._thread.join(timeout=1)

    state = session.snapshot()
    assert state.enabled is False
    assert state.status == "idle"
    assert state.detected_track is None


def test_worker_stops_when_disabled():
    started = threading.Event()

    def recognizer(config):
        started.set()
        return None

    session = ListenSession(ListenConfig(api_key="key"), recognizer=recognizer)
    assert session.enable() is True
    assert started.wait(timeout=1)
    assert session.disable() is True
    session._thread.join(timeout=1)
    assert session._thread.is_alive() is False
