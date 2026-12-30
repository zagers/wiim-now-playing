from __future__ import annotations

import json
import subprocess
import tempfile
import threading
from dataclasses import dataclass, replace
from pathlib import Path

import requests

from .covers import USER_AGENT
from .wiim import Track

ACOUSTID_URL = "https://api.acoustid.org/v2/lookup"
ACOUSTID_TIMEOUT = 15.0
MIN_CONFIDENCE = 0.6


class ListenError(RuntimeError):
    """Raised when a listening sample cannot be captured or identified."""


@dataclass(frozen=True)
class ListenConfig:
    api_key: str | None
    user_key: str | None = None
    device: str = "default"
    seconds: int = 10
    interval_seconds: int = 20


@dataclass(frozen=True)
class ListenState:
    enabled: bool = False
    status: str = "idle"
    detected_track: Track | None = None
    last_error: str | None = None


def listening_track() -> Track:
    """Return the lightweight TidByt card shown while a session is armed."""

    return Track(
        title="Listening…",
        artist="",
        album="",
        art_url=None,
        source="Listening",
        is_playing=True,
        is_live=True,
        position=0,
        duration=0,
        track_id=None,
    )


@dataclass(frozen=True)
class RecognitionResult:
    title: str
    artist: str
    album: str
    recording_id: str


def _names(values: object) -> list[str]:
    if not isinstance(values, list):
        return []
    names: list[str] = []
    for item in values:
        if isinstance(item, dict):
            value = item.get("name") or item.get("title")
        else:
            value = item
        if isinstance(value, str) and value.strip():
            names.append(value.strip())
    return names


def parse_acoustid(payload: object, min_score: float = 0.6) -> RecognitionResult | None:
    """Return the first confident AcoustID recording from a lookup response."""

    if not isinstance(payload, dict):
        return None
    results = payload.get("results")
    if not isinstance(results, list):
        return None
    for result in results:
        if not isinstance(result, dict):
            continue
        try:
            score = float(result.get("score") or 0)
        except (TypeError, ValueError):
            continue
        if score < min_score:
            continue
        recordings = result.get("recordings")
        if not isinstance(recordings, list):
            continue
        for recording in recordings:
            if not isinstance(recording, dict):
                continue
            title = str(recording.get("title") or "").strip()
            artist = ", ".join(_names(recording.get("artists")))
            if not title or not artist:
                continue
            album = ", ".join(_names(recording.get("releasegroups")))
            recording_id = str(recording.get("id") or "").strip()
            return RecognitionResult(
                title=title, artist=artist, album=album, recording_id=recording_id
            )
    return None


def _capture(device: str, seconds: int, path: Path) -> None:
    subprocess.run(
        [
            "arecord",
            "-q",
            "-D",
            device,
            "-d",
            str(seconds),
            "-f",
            "cd",
            "-t",
            "wav",
            str(path),
        ],
        check=True,
        capture_output=True,
        timeout=seconds + 10,
    )


def _fingerprint(path: Path) -> tuple[str, int] | None:
    result = subprocess.run(
        ["fpcalc", "-json", str(path)],
        check=False,
        capture_output=True,
        text=True,
        timeout=30,
    )
    if result.returncode not in (0, 3) and not result.stdout:
        return None
    try:
        payload = json.loads(result.stdout)
    except (TypeError, ValueError):
        return None

    if not isinstance(payload, dict):
        return None
    value = payload.get("fingerprint")
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        duration = int(float(payload.get("duration") or 0))
    except (TypeError, ValueError):
        duration = 0
    return value.strip(), max(0, duration)


def recognize_once(config: ListenConfig) -> Track | None:
    """Capture one sample, identify it, and return a detected track."""

    if not config.api_key:
        raise ListenError("ACOUSTID_API_KEY is required for listen mode")
    try:
        with tempfile.TemporaryDirectory(prefix="wiimart-listen-") as temp_dir:
            wav_path = Path(temp_dir) / "sample.wav"
            _capture(config.device, config.seconds, wav_path)
            fingerprint = _fingerprint(wav_path)
            if fingerprint is None:
                return None
            value, duration = fingerprint
            params = {
                "client": config.api_key,
                "fingerprint": value,
                "duration": duration or config.seconds,
                "meta": "recordings+releasegroups",
                "format": "json",
            }
            if config.user_key:
                params["user"] = config.user_key
            response = requests.get(
                ACOUSTID_URL,
                params=params,
                timeout=ACOUSTID_TIMEOUT,
                headers={"User-Agent": USER_AGENT},
            )
            response.raise_for_status()
            result = parse_acoustid(response.json(), MIN_CONFIDENCE)
            if result is None:
                return None
            return Track(
                title=result.title,
                artist=result.artist,
                album=result.album,
                art_url=None,
                source="Detected",
                is_playing=True,
                is_live=True,
                position=0,
                duration=0,
                track_id=(
                    f"mbid:{result.recording_id}" if result.recording_id else None
                ),
            )
    except (OSError, subprocess.SubprocessError, requests.RequestException) as exc:
        raise ListenError(f"listen recognition failed: {type(exc).__name__}") from exc


class ListenSession:
    def __init__(
        self,
        config: ListenConfig,
        recognizer=None,
        sleep=None,
        on_change=None,
    ) -> None:
        self._config = config
        self._recognizer = recognizer or recognize_once
        self._sleep = sleep
        self._on_change = on_change
        self._lock = threading.RLock()
        self._state = ListenState()
        self._stop = threading.Event()
        self._stop.set()
        self._thread: threading.Thread | None = None

    def snapshot(self) -> ListenState:
        with self._lock:
            return replace(self._state)

    def enable(self) -> bool:
        with self._lock:
            if self._state.enabled:
                return False
            self._state = ListenState(enabled=True, status="listening")
            self._stop.clear()
            start_thread = self._thread is None or not self._thread.is_alive()
        if start_thread:
            self._thread = threading.Thread(target=self._run, daemon=True)
            self._thread.start()
        return True

    def disable(self) -> bool:
        with self._lock:
            changed = self._state.enabled
            self._state = ListenState()
            self._stop.set()
        return changed

    def _run(self) -> None:
        while not self._stop.is_set():
            self.listen_once()
            if self._stop.is_set():
                break
            self._wait()

    def _wait(self) -> None:
        if self._sleep is not None:
            self._sleep(self._config.interval_seconds)
        else:
            self._stop.wait(self._config.interval_seconds)

    def listen_once(self) -> None:
        current = self.snapshot()
        if not current.enabled:
            return
        try:
            track = self._recognizer(self._config)
        except Exception as exc:  # noqa: BLE001 - keep the bridge alive
            with self._lock:
                if not self._state.enabled:
                    return
                self._state = ListenState(
                    enabled=True,
                    status="error",
                    detected_track=self._state.detected_track,
                    last_error=str(exc),
                )
            return

        if track is None:
            with self._lock:
                if not self._state.enabled:
                    return
                self._state = ListenState(
                    enabled=True,
                    status="matched" if self._state.detected_track else "listening",
                    detected_track=self._state.detected_track,
                )
            return

        with self._lock:
            if not self._state.enabled:
                return
            changed = (
                self._state.detected_track is None
                or track.identity != self._state.detected_track.identity
            )
            self._state = ListenState(
                enabled=True,
                status="matched",
                detected_track=track if changed else self._state.detected_track,
            )
        if changed and self._on_change is not None and self.snapshot().enabled:
            try:
                self._on_change()
            except Exception:  # noqa: BLE001 - bridge wake must not break listening
                pass
