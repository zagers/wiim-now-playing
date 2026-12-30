import json
import subprocess
import threading
from pathlib import Path
from types import SimpleNamespace

import pytest

from wiim_art.listen import (
    ListenConfig,
    ListenError,
    ListenSession,
    ListenState,
    RecognitionResult,
    listening_track,
    parse_acoustid,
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


def test_parse_acoustid_accepts_confident_recording():
    payload = {
        "results": [
            {
                "score": 0.91,
                "recordings": [
                    {
                        "id": "mbid-1",
                        "title": "Song",
                        "artists": [{"name": "Artist"}],
                        "releasegroups": [{"title": "Album"}],
                    }
                ],
            }
        ]
    }
    assert parse_acoustid(payload) == RecognitionResult(
        title="Song", artist="Artist", album="Album", recording_id="mbid-1"
    )


def test_parse_acoustid_ignores_low_scores_and_malformed_results():
    low_score = {
        "results": [
            {
                "score": 0.2,
                "recordings": [
                    {"id": "mbid-low", "title": "Song", "artists": [{"name": "Artist"}]}
                ],
            }
        ]
    }
    assert parse_acoustid(low_score) is None
    assert parse_acoustid({"results": []}) is None
    assert parse_acoustid({"results": [{"score": 0.9}]}) is None
    assert parse_acoustid({"results": [{"score": 0.9, "recordings": [{"title": "No artist"}]}]}) is None
    assert parse_acoustid(None) is None


def _acoustid_payload(score=0.91):
    return {
        "status": "ok",
        "results": [
            {
                "score": score,
                "recordings": [
                    {
                        "id": "mbid-1",
                        "title": "Song",
                        "artists": [{"name": "Artist"}],
                        "releasegroups": [{"title": "Album"}],
                    }
                ],
            }
        ],
    }


def test_recognize_once_builds_detected_track_and_deletes_audio(monkeypatch):
    calls = []
    paths = []

    def fake_run(args, **kwargs):
        calls.append(list(args))
        if args[0] == "arecord":
            path = Path(args[-1])
            path.write_bytes(b"RIFF")
            paths.append(path)
            return SimpleNamespace(returncode=0, stdout="", stderr="")
        if args[0] == "fpcalc":
            return SimpleNamespace(
                returncode=0,
                stdout=json.dumps({"fingerprint": "fingerprint-value", "duration": 10}),
                stderr="",
            )
        raise AssertionError(f"unexpected command: {args}")

    request_calls = []

    def fake_get(url, params=None, timeout=None, headers=None):
        request_calls.append((url, dict(params or {}), timeout))
        return SimpleNamespace(
            raise_for_status=lambda: None,
            json=lambda: _acoustid_payload(),
        )

    monkeypatch.setattr("wiim_art.listen.subprocess.run", fake_run)
    monkeypatch.setattr("wiim_art.listen.requests.get", fake_get)

    track = recognize_once(
        ListenConfig(api_key="key", device="plughw:1,0", seconds=8)
    )

    assert track.title == "Song"
    assert track.artist == "Artist"
    assert track.album == "Album"
    assert track.source == "Detected"
    assert track.is_playing is True
    assert track.track_id == "mbid:mbid-1"
    assert calls[0][:5] == ["arecord", "-q", "-D", "plughw:1,0", "-d"]
    assert calls[0][-3:] == ["-t", "wav", str(paths[0])]
    assert calls[1][:3] == ["fpcalc", "-json", str(paths[0])]
    assert request_calls[0][0] == "https://api.acoustid.org/v2/lookup"
    assert request_calls[0][1] == {
        "client": "key",
        "fingerprint": "fingerprint-value",
        "duration": 10,
        "meta": "recordings+releasegroups",
        "format": "json",
    }
    assert not paths[0].exists()


def test_recognize_once_handles_fpcalc_eof_exit_code_3(monkeypatch, tmp_path):
    monkeypatch.setattr(
        "wiim_art.listen.tempfile.gettempdir", lambda: str(tmp_path)
    )

    def fake_run(args, **kwargs):
        if args[0] == "arecord":
            path = Path(args[-1])
            path.write_bytes(b"RIFF")
            return SimpleNamespace(returncode=0, stdout="", stderr="")
        if args[0] == "fpcalc":
            if kwargs.get("check"):
                raise subprocess.CalledProcessError(3, args)
            return SimpleNamespace(
                returncode=3,
                stdout=json.dumps({"fingerprint": "fingerprint-value", "duration": 10}),
                stderr="ERROR: Error decoding audio frame (End of file)",
            )
        raise AssertionError(f"unexpected command: {args}")

    monkeypatch.setattr("wiim_art.listen.subprocess.run", fake_run)
    monkeypatch.setattr(
        "wiim_art.listen.requests.get",
        lambda url, params=None, timeout=None, headers=None: SimpleNamespace(
            raise_for_status=lambda: None,
            json=lambda: _acoustid_payload(),
        ),
    )

    track = recognize_once(
        ListenConfig(api_key="key", device="plughw:1,0", seconds=8)
    )
    assert track is not None
    assert track.title == "Song"
    assert track.artist == "Artist"



def test_recognize_once_returns_none_for_low_confidence_match(monkeypatch):
    def fake_run(args, **kwargs):
        if args[0] == "arecord":
            Path(args[-1]).write_bytes(b"RIFF")
        return SimpleNamespace(
            returncode=0,
            stdout=json.dumps({"fingerprint": "fp"}),
            stderr="",
        )

    monkeypatch.setattr("wiim_art.listen.subprocess.run", fake_run)
    monkeypatch.setattr(
        "wiim_art.listen.requests.get",
        lambda *a, **k: SimpleNamespace(
            raise_for_status=lambda: None, json=lambda: _acoustid_payload(score=0.1)
        ),
    )
    assert recognize_once(ListenConfig(api_key="key")) is None


def test_recognize_once_sends_user_key_when_configured(monkeypatch):
    captured = {}

    def fake_run(args, **kwargs):
        if args[0] == "fpcalc":
            return SimpleNamespace(
                returncode=0,
                stdout=json.dumps({"fingerprint": "fp", "duration": 10}),
                stderr="",
            )
        return SimpleNamespace(returncode=0, stdout="", stderr="")

    def fake_get(url, params=None, timeout=None, headers=None):
        captured.update(params or {})
        return SimpleNamespace(
            raise_for_status=lambda: None, json=lambda: _acoustid_payload()
        )

    monkeypatch.setattr("wiim_art.listen.subprocess.run", fake_run)
    monkeypatch.setattr("wiim_art.listen.requests.get", fake_get)

    recognize_once(ListenConfig(api_key="key", user_key="user-key"))
    assert captured["user"] == "user-key"


def test_recognize_once_requires_api_key():
    with pytest.raises(ListenError, match="ACOUSTID_API_KEY"):
        recognize_once(ListenConfig(api_key=None))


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
