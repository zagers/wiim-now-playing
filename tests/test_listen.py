import os
import subprocess
import sys
import threading
import types
from pathlib import Path

import pytest

from wiim_now_playing import listen as listen_module
from wiim_now_playing.listen import (
    ListenConfig,
    ListenError,
    ListenSession,
    ListenState,
    listening_track,
    recognize_once,
)


def _track(title="A", artist="Artist", album="Album", track_id=None):
    from wiim_now_playing.wiim import Track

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
    session = ListenSession(ListenConfig(), recognizer=lambda config: None)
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


def test_listen_session_stale_generation_aborts_and_does_not_mutate_state():
    in_flight_barrier = threading.Event()
    worker_can_finish = threading.Event()
    gen1_uploaded = []

    def mock_recognizer(config, should_stop=None):
        if not in_flight_barrier.is_set():
            in_flight_barrier.set()
            worker_can_finish.wait(timeout=2.0)
            if should_stop and should_stop():
                return None
            gen1_uploaded.append(True)
            return _track("Old Song")
        return _track("New Song")

    session = ListenSession(ListenConfig(interval_seconds=1), recognizer=mock_recognizer)
    assert session.enable() is True
    # Wait until worker starts recognition
    assert in_flight_barrier.wait(timeout=2.0) is True

    # User disables and immediately re-enables (new generation)
    assert session.disable() is True
    assert session.enable() is True
    assert session.snapshot().detected_track is None

    # Unblock old worker
    worker_can_finish.set()
    import time
    time.sleep(0.1)

    # State must NOT be overwritten by the old worker
    state = session.snapshot()
    assert state.detected_track != _track("Old Song")
    assert gen1_uploaded == []
    session.disable()



def test_listen_session_logs_sanitized_warning_on_failure(caplog):
    import logging

    def failing_recognizer(config, should_stop=None):
        raise ListenError("listen recognition failed: HTTPError")

    session = ListenSession(ListenConfig(), recognizer=failing_recognizer)
    session.enable()
    with caplog.at_level(logging.WARNING, logger="wiim_now_playing"):
        session.listen_once()

    session.disable()
    assert any("Listen recognition error: listen recognition failed: HTTPError" in r.message for r in caplog.records)





class _FakeShazamMatch:
    def __init__(
        self,
        title="Song",
        artist="Artist",
        coverart="https://example.com/cover.jpg",
        album=None,
    ):
        self.title = title
        self.artist = artist
        self.coverart = coverart
        self.album = album


class _FakeShazam:
    def __init__(self, match=None, exc=None):
        self._match = match
        self._exc = exc
        self.calls = []

    def recognize(self, path):
        self.calls.append(str(path))
        if self._exc:
            raise self._exc
        return self._match


class _FakeProc:
    def __init__(self, args, exit_code=0):
        self.args = list(args)
        self.returncode = exit_code

    def poll(self):
        return self.returncode

    def wait(self, timeout=None):
        return self.returncode

    def terminate(self):
        pass

    def kill(self):
        pass


def test_recognize_once_populates_album_metadata(monkeypatch, tmp_path):
    monkeypatch.setattr("wiim_now_playing.listen.tempfile.gettempdir", lambda: str(tmp_path))

    def fake_popen(args, **kwargs):
        Path(args[-1]).write_bytes(b"RIFF")
        return _FakeProc(args, 0)

    monkeypatch.setattr("wiim_now_playing.listen.subprocess.Popen", fake_popen)
    fake_match = _FakeShazamMatch(
        title="River Man",
        artist="Nick Drake",
        album=types.SimpleNamespace(title="Five Leaves Left", name="Five Leaves Left"),
    )
    fake_shazam = _FakeShazam(match=fake_match)

    track = recognize_once(ListenConfig(device="plughw:1,0", seconds=8), client=fake_shazam)
    assert track is not None
    assert track.title == "River Man"
    assert track.artist == "Nick Drake"
    assert track.album == "Five Leaves Left"


def test_recognize_once_handles_whitespace_in_coverart_url(monkeypatch, tmp_path):
    monkeypatch.setattr("wiim_now_playing.listen.tempfile.gettempdir", lambda: str(tmp_path))

    def fake_popen(args, **kwargs):
        Path(args[-1]).write_bytes(b"RIFF")
        return _FakeProc(args, 0)

    monkeypatch.setattr("wiim_now_playing.listen.subprocess.Popen", fake_popen)
    fake_match = _FakeShazamMatch(
        title="Song",
        artist="Artist",
        coverart="  https://example.com/cover_with_spaces.jpg \n",
    )
    fake_shazam = _FakeShazam(match=fake_match)

    track = recognize_once(ListenConfig(device="plughw:1,0", seconds=8), client=fake_shazam)
    assert track is not None
    assert track.art_url == "https://example.com/cover_with_spaces.jpg"


def test_recognize_once_builds_detected_track_and_deletes_audio(monkeypatch, tmp_path):
    monkeypatch.setattr(
        "wiim_now_playing.listen.tempfile.gettempdir", lambda: str(tmp_path)
    )
    calls = []
    paths = []

    def fake_popen(args, **kwargs):
        calls.append(list(args))
        if args[0] == "arecord":
            path = Path(args[-1])
            path.write_bytes(b"RIFF" + b"\x00" * 100)
            paths.append(path)
            return _FakeProc(args, 0)
        raise AssertionError(f"unexpected command: {args}")

    monkeypatch.setattr("wiim_now_playing.listen.subprocess.Popen", fake_popen)
    fake_shazam = _FakeShazam(match=_FakeShazamMatch("Gallows Pole", "Led Zeppelin", "https://is1-ssl.mzstatic.com/cover.jpg"))

    track = recognize_once(
        ListenConfig(device="plughw:1,0", seconds=8),
        client=fake_shazam,
    )

    assert track is not None
    assert track.title == "Gallows Pole"
    assert track.artist == "Led Zeppelin"
    assert track.art_url == "https://is1-ssl.mzstatic.com/cover.jpg"
    assert track.source == "Detected"
    assert track.is_playing is True
    assert calls[0][:5] == ["arecord", "-q", "-D", "plughw:1,0", "-d"]
    assert calls[0][-3:] == ["-t", "wav", str(paths[0])]
    assert fake_shazam.calls == [str(paths[0])]
    assert not paths[0].exists()


def test_recognize_once_cleans_up_file_on_request_error(monkeypatch, tmp_path):
    monkeypatch.setattr(
        "wiim_now_playing.listen.tempfile.gettempdir", lambda: str(tmp_path)
    )
    paths = []

    def fake_popen(args, **kwargs):
        if args[0] == "arecord":
            path = Path(args[-1])
            path.write_bytes(b"RIFF")
            paths.append(path)
            return _FakeProc(args, 0)
        raise AssertionError(f"unexpected command: {args}")

    fake_shazam = _FakeShazam(exc=RuntimeError("network error"))
    monkeypatch.setattr("wiim_now_playing.listen.subprocess.Popen", fake_popen)

    with pytest.raises(ListenError, match="network error|RuntimeError"):
        recognize_once(ListenConfig(device="plughw:1,0", seconds=8), client=fake_shazam)

    assert len(paths) == 1
    assert not paths[0].exists()


def _sample_wav_bytes() -> bytes:
    import io
    import math
    import struct
    import wave

    buf = io.BytesIO()
    with wave.open(buf, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(16000)
        samples = [int(10000 * math.sin(i / 20)) for i in range(1600)]
        wav.writeframes(struct.pack(f"<{len(samples)}h", *samples))
    return buf.getvalue()


def test_recognize_once_logs_capture_levels_and_match(monkeypatch, tmp_path, caplog):
    monkeypatch.setattr("wiim_now_playing.listen.tempfile.gettempdir", lambda: str(tmp_path))
    wav_bytes = _sample_wav_bytes()

    def fake_popen(args, **kwargs):
        Path(args[-1]).write_bytes(wav_bytes)
        return _FakeProc(args, 0)

    monkeypatch.setattr("wiim_now_playing.listen.subprocess.Popen", fake_popen)
    fake_shazam = _FakeShazam(match=_FakeShazamMatch("Heartbreaker", "Led Zeppelin"))

    with caplog.at_level("INFO", logger="wiim_now_playing"):
        track = recognize_once(ListenConfig(device="plughw:1,0", seconds=8), client=fake_shazam)

    assert track is not None and track.title == "Heartbreaker"
    messages = [r.message for r in caplog.records]
    assert any("Listen: captured 8s (peak=" in m and "rms=" in m for m in messages)
    assert any("Listen matched: Heartbreaker - Led Zeppelin" in m for m in messages)
    assert not any("secret" in m.lower() for m in messages)


def test_recognize_once_logs_no_match(monkeypatch, tmp_path, caplog):
    from shazamlite import NoMatch

    monkeypatch.setattr("wiim_now_playing.listen.tempfile.gettempdir", lambda: str(tmp_path))

    def fake_popen(args, **kwargs):
        Path(args[-1]).write_bytes(_sample_wav_bytes())
        return _FakeProc(args, 0)

    monkeypatch.setattr("wiim_now_playing.listen.subprocess.Popen", fake_popen)
    fake_shazam = _FakeShazam(exc=NoMatch("no match"))

    with caplog.at_level("INFO", logger="wiim_now_playing"):
        assert recognize_once(ListenConfig(), client=fake_shazam) is None

    assert any("Listen: no match in" in r.message for r in caplog.records)


def test_listen_session_logs_arm_and_disarm(caplog):
    session = ListenSession(ListenConfig(), recognizer=lambda config: None)
    with caplog.at_level("INFO", logger="wiim_now_playing"):
        assert session.enable() is True
        assert session.disable() is True

    messages = [r.message for r in caplog.records]
    assert any("Listen armed (device=default, seconds=10, interval=20s)" in m for m in messages)
    assert any("Listen disarmed" in m for m in messages)


def test_shazamlite_high_band_patch_resilience_and_metadata(monkeypatch):
    class DummySignature:
        def do_peak_recognition(self):
            frequency_hz = 4000
            if frequency_hz < 100:
                return 0
            elif 5500 < frequency_hz <= 5500:
                return 1
            return 2

    generator_type = type("SignatureGenerator", (), {"do_peak_recognition": DummySignature.do_peak_recognition})
    fake_sig_module = type(
        "FakeModule",
        (),
        {
            "SignatureGenerator": generator_type,
            "__dict__": {"SOME_CONST": 42},
        },
    )()
    fake_sig_module.__dict__["SignatureGenerator"] = generator_type
    monkeypatch.setattr(listen_module, "_shazamlite_signature", fake_sig_module)
    listen_module._patch_shazamlite_high_band()
    patched = fake_sig_module.SignatureGenerator.do_peak_recognition
    assert patched.__code__.co_filename == "<shazamlite-patched:do_peak_recognition>"
    assert patched.__globals__ is fake_sig_module.__dict__
    assert patched(None) == 1


def test_shazamlite_high_band_patch_noops_when_attribute_missing(monkeypatch):
    fake_sig_module = type("FakeModule", (), {"SignatureGenerator": object()})()
    monkeypatch.setattr(listen_module, "_shazamlite_signature", fake_sig_module)
    # Must not raise AttributeError
    listen_module._patch_shazamlite_high_band()


def test_shazamlite_high_frequency_band_is_restored():
    """Regression test for shazamlite's impossible `5500 < hz <= 5500` band."""

    import numpy as np
    from shazamlite.audio import pcm_to_sig_input
    from shazamlite.signature import FrequencyBand, SignatureGenerator

    rng = np.random.default_rng(42)
    sample_rate = 16000
    noise = rng.normal(0, 0.25, sample_rate * 6).astype(np.float32)
    sig_input = pcm_to_sig_input(noise, sample_rate)

    generator = SignatureGenerator(sample_rate_hz=sample_rate)
    generator.feed_input(sig_input)
    signature = generator.get_next_signature()

    assert signature is not None
    assert len(signature.frequency_band_to_sound_peaks[FrequencyBand.hz_3500_5500]) > 0


def test_recognize_once_uses_app_style_twelve_second_signature(monkeypatch, tmp_path):
    monkeypatch.setattr("wiim_now_playing.listen.tempfile.gettempdir", lambda: str(tmp_path))

    def fake_popen(args, **kwargs):
        Path(args[-1]).write_bytes(b"RIFF")
        return _FakeProc(args, 0)

    monkeypatch.setattr("wiim_now_playing.listen.subprocess.Popen", fake_popen)

    created = []

    class _CapturingShazam(_FakeShazam):
        def __init__(self, **kwargs):
            super().__init__(match=_FakeShazamMatch("Heartbreaker", "Led Zeppelin"))
            created.append(kwargs)

    monkeypatch.setattr("wiim_now_playing.listen.Shazam", _CapturingShazam)

    track = recognize_once(ListenConfig(device="plughw:1,0", seconds=8))
    assert track is not None
    assert track.title == "Heartbreaker"
    assert created == [
        {"endpoint": "discovery", "max_time_seconds": 12.0, "scan_windows": 1}
    ]


def test_recognize_once_reports_subprocess_exit_code(monkeypatch, tmp_path):
    monkeypatch.setattr(
        "wiim_now_playing.listen.tempfile.gettempdir", lambda: str(tmp_path)
    )

    def fake_popen(args, **kwargs):
        return _FakeProc(args, 1)

    monkeypatch.setattr("wiim_now_playing.listen.subprocess.Popen", fake_popen)
    with pytest.raises(ListenError, match="exit code 1"):
        recognize_once(ListenConfig(device="plughw:1,0", seconds=8))


def test_recognize_once_returns_none_for_no_match(monkeypatch):
    from shazamlite import NoMatch

    def fake_popen(args, **kwargs):
        if args[0] == "arecord":
            Path(args[-1]).write_bytes(b"RIFF")
        return _FakeProc(args, 0)

    monkeypatch.setattr("wiim_now_playing.listen.subprocess.Popen", fake_popen)
    fake_shazam = _FakeShazam(exc=NoMatch("no match"))
    assert recognize_once(ListenConfig(device="plughw:1,0", seconds=8), client=fake_shazam) is None



def test_recognize_once_aborts_upload_when_stopped(monkeypatch, tmp_path):
    monkeypatch.setattr(
        "wiim_now_playing.listen.tempfile.gettempdir", lambda: str(tmp_path)
    )
    paths = []

    def fake_popen(args, **kwargs):
        if args[0] == "arecord":
            path = Path(args[-1])
            path.write_bytes(b"RIFF")
            paths.append(path)
            return _FakeProc(args, 0)
        raise AssertionError(f"unexpected command: {args}")

    fake_shazam = _FakeShazam(match=_FakeShazamMatch())
    monkeypatch.setattr("wiim_now_playing.listen.subprocess.Popen", fake_popen)

    track = recognize_once(
        ListenConfig(device="plughw:1,0", seconds=8),
        should_stop=lambda: True,
        client=fake_shazam,
    )

    assert track is None
    assert fake_shazam.calls == []
    assert not paths[0].exists()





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
        ListenConfig(), recognizer=recognizer, on_change=on_change
    )
    session._state = ListenState(enabled=True, status="listening")
    session._stop.clear()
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
        ListenConfig(), recognizer=lambda config: gate.wait(0.1)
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

    session = ListenSession(ListenConfig(), recognizer=recognizer)
    assert session.enable() is True
    assert entered.wait(timeout=1)
    thread = session._thread
    assert session.disable() is True
    release.set()
    thread.join(timeout=1)
    assert thread.is_alive() is False

    state = session.snapshot()
    assert state.enabled is False
    assert state.status == "idle"
    assert state.detected_track is None


def test_worker_stops_when_disabled():
    started = threading.Event()

    def recognizer(config):
        started.set()
        return None

    session = ListenSession(ListenConfig(), recognizer=recognizer)
    assert session.enable() is True
    assert started.wait(timeout=1)
    thread = session._thread
    assert session.disable() is True
    thread.join(timeout=1)
    assert thread.is_alive() is False
