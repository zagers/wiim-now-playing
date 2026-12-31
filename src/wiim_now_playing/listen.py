from __future__ import annotations

import array
import inspect
import logging
import math
import subprocess
import sys
import wave
import tempfile
import textwrap
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, replace
from pathlib import Path

from shazamlite import NoMatch, Shazam
import shazamlite.signature as _shazamlite_signature

from .wiim import Track

LOG = logging.getLogger("wiim_now_playing")

# shazamlite 0.1.0 has an impossible condition for the 3500-5500 Hz band:
# `elif 5500 < frequency_hz <= 5500:`. Quiet acoustic passages lose most of
# their high-frequency peaks without it, so repair the method on import.
_SHAZAMLITE_BAND_BUG = "elif 5500 < frequency_hz <= 5500:"
_SHAZAMLITE_BAND_FIX = "elif 3500 < frequency_hz <= 5500:"


def _patch_shazamlite_high_band() -> None:
    """Restore shazamlite's discarded 3500-5500 Hz peak band."""

    sig_gen = getattr(_shazamlite_signature, "SignatureGenerator", None)
    if sig_gen is None:
        return
    method = getattr(sig_gen, "do_peak_recognition", None)
    if method is None:
        return
    try:
        source = inspect.getsource(method)
    except (OSError, TypeError):
        return
    if _SHAZAMLITE_BAND_BUG not in source:
        return
    fixed_source = textwrap.dedent(source).replace(
        _SHAZAMLITE_BAND_BUG, _SHAZAMLITE_BAND_FIX, 1
    )
    local_ns: dict[str, object] = {}
    exec(  # noqa: S102 - rewriting vendored library source to fix an upstream typo
        compile(fixed_source, "<shazamlite-patched:do_peak_recognition>", "exec"),
        _shazamlite_signature.__dict__,
        local_ns,
    )
    if "do_peak_recognition" in local_ns:
        sig_gen.do_peak_recognition = local_ns["do_peak_recognition"]


_patch_shazamlite_high_band()


class ListenError(RuntimeError):
    """Raised when a listening sample cannot be captured or identified."""


@dataclass(frozen=True)
class ListenConfig:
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


def _sample_levels(path: Path) -> tuple[float, float]:
    """Return approximate peak (%) and RMS of a WAV sample for diagnostics."""

    try:
        with wave.open(str(path), "rb") as wav:
            pcm = array.array("h")
            pcm.frombytes(wav.readframes(wav.getnframes()))
        if sys.byteorder != "little":
            pcm.byteswap()
        values = pcm[::4]
        if not values:
            return 0.0, 0.0
        peak = max(abs(v) for v in values) / 32767.0 * 100.0
        rms = math.sqrt(sum(v * v for v in values) / len(values))
        return peak, rms
    except (EOFError, OSError, ValueError, wave.Error):
        return 0.0, 0.0


def recognize_once(
    config: ListenConfig,
    should_stop: Callable[[], bool] | None = None,
    client: object = None,
) -> Track | None:
    """Capture one sample, identify it with Shazam, and return a detected track."""

    started = time.monotonic()
    try:
        with tempfile.TemporaryDirectory(prefix="wiim-now-playing-listen-") as temp_dir:
            wav_path = Path(temp_dir) / "sample.wav"
            _capture(config.device, config.seconds, wav_path, should_stop=should_stop)
            if should_stop is not None and should_stop():
                LOG.info("Listen: capture cancelled before recognition")
                return None
            peak, rms = _sample_levels(wav_path)
            LOG.info(
                "Listen: captured %.0fs (peak=%.1f%%, rms=%.1f) in %.1fs",
                config.seconds,
                peak,
                rms,
                time.monotonic() - started,
            )
            shazam = client or Shazam(
                endpoint="discovery", max_time_seconds=12.0, scan_windows=1
            )
            t0 = time.monotonic()
            try:
                match = shazam.recognize(str(wav_path))
            except NoMatch:
                LOG.info("Listen: no match in %.1fs", time.monotonic() - t0)
                return None
            if not match:
                LOG.info("Listen: empty recognition response in %.1fs", time.monotonic() - t0)
                return None
            title = str(getattr(match, "title", "") or "").strip()
            artist = str(getattr(match, "artist", "") or "").strip()
            if not title or not artist:
                LOG.info("Listen: incomplete recognition response in %.1fs", time.monotonic() - t0)
                return None
            cover = getattr(match, "coverart", None)
            raw_cover = str(cover or "").strip()
            art_url = (
                raw_cover
                if raw_cover.startswith(("http://", "https://"))
                else None
            )
            album_obj = getattr(match, "album", None)
            album = (
                str(getattr(album_obj, "title", None) or getattr(album_obj, "name", None) or "")
                if album_obj is not None
                else ""
            ).strip()
            LOG.info("Listen matched: %s - %s (%.1fs)", title, artist, time.monotonic() - t0)
            return Track(
                title=title,
                artist=artist,
                album=album,
                art_url=art_url,
                source="Detected",
                is_playing=True,
                is_live=True,
                position=0,
                duration=0,
                track_id=None,
            )
    except subprocess.CalledProcessError as exc:
        raise ListenError(f"arecord failed with exit code {exc.returncode}") from exc
    except Exception as exc:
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
        LOG.info(
            "Listen armed (device=%s, seconds=%d, interval=%ds)",
            self._config.device,
            self._config.seconds,
            self._config.interval_seconds,
        )
        return True

    def disable(self) -> bool:
        with self._lock:
            changed = self._state.enabled
            self._generation += 1
            self._state = ListenState()
            self._stop.set()
            self._thread = None
        if changed:
            LOG.info("Listen disarmed")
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
