from __future__ import annotations

import inspect
import logging
import subprocess
import tempfile
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, replace
from pathlib import Path

import requests

from .covers import USER_AGENT
from .wiim import Track

AUDD_URL = "https://api.audd.io/"
AUDD_TIMEOUT = 15.0
LOG = logging.getLogger("wiim_art")


class ListenError(RuntimeError):
    """Raised when a listening sample cannot be captured or identified."""


@dataclass(frozen=True)
class ListenConfig:
    api_key: str = "test"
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
    art_url: str | None = None


def _extract_art_url(result: dict) -> str | None:
    spotify = result.get("spotify")
    if isinstance(spotify, dict):
        album = spotify.get("album")
        if isinstance(album, dict):
            images = album.get("images")
            if isinstance(images, list) and images:
                first = images[0]
                if isinstance(first, dict):
                    url = first.get("url")
                    if isinstance(url, str) and url.startswith(("http://", "https://")):
                        return url

    apple = result.get("apple_music")
    if isinstance(apple, dict):
        artwork = apple.get("artwork")
        if isinstance(artwork, dict):
            url = artwork.get("url")
            if isinstance(url, str) and url.startswith(("http://", "https://")):
                return url.replace("{w}x{h}", "600x600")

    return None


def _sanitize_error_message(msg: str, api_key: str | None = None) -> str:
    clean = " ".join(msg.split())
    if api_key and api_key in clean:
        clean = clean.replace(api_key, "[REDACTED]")
    if len(clean) > 120:
        clean = clean[:117] + "..."
    return clean


def parse_audd(payload: object, api_key: str | None = None) -> RecognitionResult | None:
    """Parse song metadata and artwork from an AudD recognition response."""

    if not isinstance(payload, dict):
        return None
    if payload.get("status") == "error":
        err = payload.get("error")
        code = err.get("error_code") if isinstance(err, dict) else "unknown"
        msg = err.get("error_message") if isinstance(err, dict) else "AudD API error"
        sanitized = _sanitize_error_message(str(msg), api_key=api_key)
        raise ListenError(f"AudD error {code}: {sanitized}")
    if payload.get("status") != "success":
        return None
    result = payload.get("result")
    if not isinstance(result, dict):
        return None
    title = str(result.get("title") or "").strip()
    artist = str(result.get("artist") or "").strip()
    album = str(result.get("album") or "").strip()
    if not title or not artist:
        return None

    art_url = _extract_art_url(result)
    return RecognitionResult(
        title=title,
        artist=artist,
        album=album,
        art_url=art_url,
    )


def _capture(
    device: str,
    seconds: int,
    path: Path,
    should_stop: Callable[[], bool] | None = None,
) -> None:
    proc = subprocess.Popen(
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
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
    )
    deadline = time.monotonic() + seconds + 10
    while time.monotonic() < deadline:
        if proc.poll() is not None:
            break
        if should_stop is not None and should_stop():
            proc.terminate()
            try:
                proc.wait(timeout=2)
            except (subprocess.TimeoutExpired, OSError):
                proc.kill()
            return
        time.sleep(0.05)
    if proc.poll() is None:
        proc.terminate()
        try:
            proc.wait(timeout=2)
        except (subprocess.TimeoutExpired, OSError):
            proc.kill()
    if proc.returncode not in (0, None):
        raise subprocess.CalledProcessError(proc.returncode, proc.args)


def recognize_once(
    config: ListenConfig,
    should_stop: Callable[[], bool] | None = None,
) -> Track | None:
    """Capture one sample, identify it, and return a detected track."""

    if not config.api_key:
        raise ListenError("AUDD_API_KEY is required for listen mode")
    try:
        with tempfile.TemporaryDirectory(prefix="wiimart-listen-") as temp_dir:
            wav_path = Path(temp_dir) / "sample.wav"
            _capture(config.device, config.seconds, wav_path, should_stop=should_stop)
            if should_stop is not None and should_stop():
                return None
            with open(wav_path, "rb") as audio_file:
                response = requests.post(
                    AUDD_URL,
                    data={"api_token": config.api_key, "return": "apple_music,spotify"},
                    files={"file": audio_file},
                    timeout=AUDD_TIMEOUT,
                    headers={"User-Agent": USER_AGENT},
                )
            response.raise_for_status()
            result = parse_audd(response.json(), api_key=config.api_key)
            if result is None:
                return None
            return Track(
                title=result.title,
                artist=result.artist,
                album=result.album,
                art_url=result.art_url,
                source="Detected",
                is_playing=True,
                is_live=True,
                position=0,
                duration=0,
                track_id=None,
            )
    except subprocess.CalledProcessError as exc:
        raise ListenError(f"arecord failed with exit code {exc.returncode}") from exc
    except requests.HTTPError as exc:
        code = exc.response.status_code if exc.response is not None else "error"
        raise ListenError(f"AudD HTTP {code}") from exc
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
        self._generation = 0
        self._recognizer_takes_stop = False
        if callable(self._recognizer):
            try:
                sig = inspect.signature(self._recognizer)
                self._recognizer_takes_stop = "should_stop" in sig.parameters
            except (ValueError, TypeError):
                pass

    def snapshot(self) -> ListenState:
        with self._lock:
            return replace(self._state)

    def _is_stopped(self, gen: int | None = None) -> bool:
        with self._lock:
            if gen is not None and self._generation != gen:
                return True
            return self._stop.is_set() or not self._state.enabled

    def enable(self) -> bool:
        with self._lock:
            if self._state.enabled:
                return False
            self._generation += 1
            gen = self._generation
            self._state = ListenState(enabled=True, status="listening")
            self._stop.clear()
            self._thread = threading.Thread(target=self._run, args=(gen,), daemon=True)
            self._thread.start()
        return True

    def disable(self) -> bool:
        with self._lock:
            changed = self._state.enabled
            self._generation += 1
            self._state = ListenState()
            self._stop.set()
            self._thread = None
        return changed

    def _run(self, gen: int) -> None:
        try:
            while not self._is_stopped(gen):
                self.listen_once(gen)
                if self._is_stopped(gen):
                    break
                self._wait(gen)
        finally:
            with self._lock:
                if self._generation == gen:
                    self._thread = None

    def _wait(self, gen: int | None = None) -> None:
        if self._sleep is not None:
            self._sleep(self._config.interval_seconds)
        else:
            deadline = time.monotonic() + self._config.interval_seconds
            while time.monotonic() < deadline and not self._is_stopped(gen):
                time.sleep(0.05)

    def listen_once(self, gen: int | None = None) -> None:
        if self._is_stopped(gen):
            return
        stop_check = (lambda: self._is_stopped(gen)) if gen is not None else self._stop.is_set
        try:
            if self._recognizer_takes_stop:
                track = self._recognizer(self._config, should_stop=stop_check)
            else:
                track = self._recognizer(self._config)
        except Exception as exc:  # noqa: BLE001 - keep the bridge alive
            if self._is_stopped(gen):
                return
            error_msg = str(exc).strip() or type(exc).__name__
            LOG.warning("Listen recognition error: %s", error_msg)
            with self._lock:
                if self._is_stopped(gen):
                    return
                self._state = ListenState(
                    enabled=True,
                    status="error",
                    detected_track=self._state.detected_track,
                    last_error=error_msg,
                )
            return

        if self._is_stopped(gen):
            return

        if track is None:
            with self._lock:
                if self._is_stopped(gen):
                    return
                self._state = ListenState(
                    enabled=True,
                    status="matched" if self._state.detected_track else "listening",
                    detected_track=self._state.detected_track,
                )
            return

        with self._lock:
            if self._is_stopped(gen):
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
        if changed and self._on_change is not None and not self._is_stopped(gen):
            try:
                self._on_change()
            except Exception:  # noqa: BLE001 - bridge wake must not break listening
                pass
