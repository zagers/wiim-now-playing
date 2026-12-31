from __future__ import annotations

import argparse
import logging
import threading
import time
from datetime import datetime
from logging.handlers import RotatingFileHandler
from pathlib import Path

from .config import CLOCK_STYLES, ROOT
from .covers import CoverCache, fetch_cover, lookup_cover
from .listen import ListenConfig, ListenSession, listening_track
from .render import render
from .tidbyt import TidbytClient
from .wiim import Track, WiimClient, WiimError

LOG = logging.getLogger("wiim_now_playing")
DEBOUNCE_SECONDS = 1.5
COVER_RETRY_SECONDS = 15.0
COVER_RETRY_LIMIT = 4
IDLE_GRACE_SECONDS = 30.0
PAUSED_TIMEOUT_SECONDS = 60.0
BACKOFF_SECONDS = (5.0, 10.0, 30.0)
LOG_MAX_BYTES = 1_000_000
LOG_BACKUP_COUNT = 3


def cover_key(track: Track) -> tuple[str, ...]:
    return (*track.identity, track.art_url or "")


def fetchable_url(track: Track) -> str | None:
    url = track.art_url
    if not url or not url.startswith(("http://", "https://")):
        return None
    return url


def cover_for(track: Track, covers: CoverCache | None) -> bytes | None:
    """Return cover bytes for a track, using the cache and fallback lookup."""
    if covers is None or (track.source == "Listening" and not track.artist):
        return None
    key = cover_key(track)

    cached = covers.get(key)
    if cached is not None:
        return cached
    url = fetchable_url(track)
    data = fetch_cover(url) if url else None
    if data is None and url is None and track.title:
        data = lookup_cover(track.title, track.artist)
    if data is not None:
        covers.put(key, data)
    return data


class Bridge:
    def __init__(
        self,
        wiim,
        tidbyt,
        covers,
        renderer=render,
        clock=time.monotonic,
        clock_style: str = "basic",
        vinyl=None,
        listen=None,
    ) -> None:
        self._wiim = wiim
        self._tidbyt = tidbyt
        self._covers = covers
        self._renderer = renderer
        self._clock = clock
        self.clock_style = clock_style
        self._vinyl = vinyl
        self._listen = listen
        self._wake = threading.Event()
        self._was_vinyl_override = False
        self._was_listening = False
        self.poll_seconds = 2.0

        self._last_key: tuple | None = None
        self._last_image: bytes | None = None
        self._last_push_at: float | None = None
        self._pending_key: tuple | None = None
        self._pending_since: float | None = None
        self._last_idle_minute: str | None = None
        self._idle_since: float | None = None
        self._paused_since: float | None = None
        self._cover_key: tuple | None = None
        self._cover_tries = 0
        self._last_cover_try: float | None = None
        self._cover_missing = False
        self._failure_count = 0
        self._backoff_until = 0.0

    def request_wake(self) -> None:
        self._wake.set()

    def set_clock_style(self, style: str) -> bool:
        """Apply a new clock style to the running bridge and refresh now."""
        normalized = str(style or "").strip().lower()
        if normalized not in CLOCK_STYLES or normalized == self.clock_style:
            return False
        self.clock_style = normalized
        self._last_key = None
        self._last_image = None
        self._last_idle_minute = None
        self._idle_since = 0.0  # bypass idle grace for an immediate refresh
        self._paused_since = None
        self._pending_key = None
        self._pending_since = None
        self.request_wake()
        return True

    def _state_key(self, track: Track) -> tuple:
        return (
            track.identity,
            track.is_playing,
            track.is_live,
            track.art_url,
        )

    def _note_failure(self, now: float, exc: Exception) -> None:
        delay = BACKOFF_SECONDS[min(self._failure_count, len(BACKOFF_SECONDS) - 1)]
        self._failure_count += 1
        self._backoff_until = now + delay
        LOG.warning("Bridge error (%s); retrying in %.0fs", type(exc).__name__, delay)

    def _note_success(self) -> None:
        self._failure_count = 0
        self._backoff_until = 0.0

    def _force_refresh(self) -> None:
        """Bypass grace/debounce so an explicit override change renders now."""

        self._pending_key = None
        self._pending_since = None
        self._last_key = None
        self._idle_since = 0.0
        self._last_idle_minute = None
        self._last_image = None

    def _render(self, track: Track | None, cover: bytes | None) -> bytes:
        try:
            return self._renderer(track, cover, clock_style=self.clock_style)
        except TypeError as exc:
            if "clock_style" not in str(exc):
                raise
            return self._renderer(track, cover)

    def _push(self, image: bytes, now: float, background: bool = True) -> bool:
        try:
            self._tidbyt.push_image(image, background=background)
        except Exception as exc:  # noqa: BLE001 - keep the bridge alive
            self._note_failure(now, exc)
            return False
        self._note_success()
        LOG.info("Pushed %d-byte frame", len(image))
        return True

    def _tick_idle(self, now: float) -> bool:
        if self._idle_since is None:
            self._idle_since = now
        if (
            self._last_image is not None
            and now - self._idle_since < IDLE_GRACE_SECONDS
        ):
            return False
        minute = datetime.now().strftime("%Y-%m-%dT%H:%M")
        if self._last_idle_minute == minute and self._last_image is not None:
            return False
        image = self._render(None, None)
        if not self._push(image, now):
            return False
        self._last_idle_minute = minute
        self._last_key = None
        self._pending_key = None
        self._last_image = image
        self._last_push_at = now
        return True

    def _tick_track(self, track: Track, now: float) -> bool:
        key = self._state_key(track)
        changed = key != self._last_key
        if changed:
            if self._pending_key != key:
                self._pending_since = now
            if self._cover_key != key:
                self._cover_tries = 0
                self._last_cover_try = None
                self._cover_key = key
            self._pending_key = key

        pending = self._pending_key == key
        if not changed and not pending and self._pending_key is not None:
            self._pending_key = None  # back on the displayed track
        cover_due = (
            self._cover_missing
            and self._cover_tries < COVER_RETRY_LIMIT
            and (
                self._last_cover_try is None
                or now - self._last_cover_try >= COVER_RETRY_SECONDS
            )
        )
        if not changed and not pending and not cover_due:
            return False

        if changed or cover_due:
            self._last_cover_try = now
            self._cover_tries += 1

        if changed or pending or cover_due:
            cover = cover_for(track, self._covers)
        else:
            cover = self._covers.get(cover_key(track)) if self._covers else None

        is_listening_placeholder = track.source == "Listening" and not track.artist
        if cover is None:
            self._cover_missing = not is_listening_placeholder
            if pending and self._last_image is not None and not is_listening_placeholder:
                since = self._pending_since if self._pending_since is not None else now
                if now - since < DEBOUNCE_SECONDS:
                    return False
        else:
            self._cover_missing = False

        image = self._render(track, cover)
        if image == self._last_image:
            self._last_key = key
            self._pending_key = None
            self._idle_since = None
            return False
        if not self._push(image, now, background=False):
            self._pending_key = key
            return False

        self._last_key = key
        self._pending_key = None
        self._last_image = image
        self._last_push_at = now
        self._last_idle_minute = None
        self._idle_since = None
        return True

    def tick(self, now: float | None = None) -> bool:
        now = self._clock() if now is None else now
        if now < self._backoff_until:
            return False
        listen_state = self._listen.snapshot() if self._listen is not None else None
        if listen_state is not None and listen_state.enabled:
            self._was_listening = True
            self._was_vinyl_override = False
            self._paused_since = None
            return self._tick_track(
                listen_state.detected_track or listening_track(), now
            )
        if self._was_listening:
            self._was_listening = False
            self._paused_since = None
            self._force_refresh()
        override = self._vinyl.get() if self._vinyl is not None else None
        if override is not None:
            self._was_vinyl_override = True
            self._paused_since = None
            return self._tick_track(override, now)
        if self._was_vinyl_override:
            # Vinyl was cleared; force immediate refresh back to WiiM/clock.
            self._was_vinyl_override = False
            self._force_refresh()
        try:
            track = self._wiim.get_state()
        except Exception as exc:  # noqa: BLE001 - keep the bridge alive
            self._note_failure(now, exc)
            return False
        if track is None:
            self._paused_since = None
            return self._tick_idle(now)

        if not track.is_playing:
            if self._paused_since is None:
                self._paused_since = now
            # If paused for longer than PAUSED_TIMEOUT_SECONDS, switch to clock immediately
            if now - self._paused_since >= PAUSED_TIMEOUT_SECONDS:
                self._idle_since = 0.0  # bypass idle grace since we already waited PAUSED_TIMEOUT_SECONDS
                return self._tick_idle(now)
        else:
            self._paused_since = None

        return self._tick_track(track, now)

    def run_forever(self) -> None:
        LOG.info("Watching WiiM; polling every %.1fs", self.poll_seconds)
        while True:
            self.tick()
            self._wake.wait(timeout=self.poll_seconds)
            self._wake.clear()


def configure_logging(verbose: bool, log_file: Path | None = None) -> None:
    level = logging.DEBUG if verbose else logging.INFO
    fmt = "%(asctime)s %(levelname)s %(message)s"
    handlers: list[logging.Handler] | None = None
    if log_file is not None:
        log_file.parent.mkdir(parents=True, exist_ok=True)
        handlers = [
            RotatingFileHandler(
                log_file,
                maxBytes=LOG_MAX_BYTES,
                backupCount=LOG_BACKUP_COUNT,
                encoding="utf-8",
            )
        ]
    logging.basicConfig(level=level, format=fmt, handlers=handlers, force=True)


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="WiiM now playing on a TidByt")
    parser.add_argument("--once", action="store_true", help="render and push one frame")
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="render one frame to a preview file without pushing",
    )
    parser.add_argument(
        "--preview",
        type=Path,
        default=Path("preview.png"),
        help="preview output path for --dry-run",
    )
    parser.add_argument("--host", help="WiiM host or IP (overrides .env)")
    parser.add_argument(
        "--log-file",
        type=Path,
        help=(
            "write logs to a rotating file (1 MB, 3 backups) instead of stderr; "
            "useful for launchd/background runs"
        ),
    )
    parser.add_argument("--verbose", action="store_true")
    return parser


def main(argv: list[str] | None = None) -> int:
    from .config import Config
    from .discogs import DiscogsClient
    from .vinyl import VinylOverride
    from .web import VinylWebServer

    args = _build_parser().parse_args(argv)
    configure_logging(args.verbose, args.log_file)

    config = Config.load()
    wiim = WiimClient(args.host or config.wiim_host)
    covers = CoverCache()
    tidbyt = TidbytClient(
        config.tidbyt_token,
        config.tidbyt_device_id,
        config.tidbyt_installation_id,
    )
    LOG.info(
        "WiiM %s -> TidByt %s (%s)",
        wiim.host,
        config.tidbyt_device_id,
        config.tidbyt_installation_id,
    )

    vinyl = VinylOverride()

    if args.dry_run:
        try:
            track = wiim.get_state()
        except WiimError as exc:
            LOG.error("WiiM unreachable: %s", exc)
            return 1
        cover = cover_for(track, covers) if track is not None else None
        png = render(track, cover, clock_style=getattr(config, "clock_style", "basic"))
        args.preview.write_bytes(png)
        LOG.info("Saved preview to %s", args.preview)
        return 0

    listen_config = ListenConfig(
        device=getattr(config, "listen_device", "default"),
        seconds=getattr(config, "listen_seconds", 10),
        interval_seconds=getattr(config, "listen_interval_seconds", 20),
    )
    bridge: Bridge | None = None

    def wake_bridge() -> None:
        if bridge is not None:
            bridge.request_wake()

    listen_session = ListenSession(listen_config, on_change=wake_bridge)
    bridge = Bridge(
        wiim,
        tidbyt,
        covers,
        clock_style=getattr(config, "clock_style", "basic"),
        vinyl=vinyl,
        listen=listen_session,
    )
    bridge.poll_seconds = config.poll_seconds

    vinyl_port = getattr(config, "vinyl_port", None)
    if vinyl_port:
        from .settings import EnvSettingsStore

        env_path = Path(".env")
        if not env_path.exists():
            env_path = ROOT / ".env"
        discogs_token = getattr(config, "discogs_token", None)
        discogs = None
        if discogs_token:
            discogs = DiscogsClient(discogs_token, username=getattr(config, "discogs_username", None))
        else:
            LOG.warning("DISCOGS_TOKEN is missing; vinyl search/play disabled, settings still available")
        web = VinylWebServer(
            vinyl,
            discogs,
            bind=getattr(config, "vinyl_bind", "127.0.0.1"),
            port=vinyl_port,
            token=getattr(config, "vinyl_token", None),
            on_change=bridge.request_wake,
            settings_store=EnvSettingsStore(env_path),
            on_clock_style=bridge.set_clock_style,
            listen=listen_session,
            listen_enabled=getattr(config, "listen_enabled", False),
        )
        web.start()
        LOG.info("Web control: http://%s:%s", getattr(config, "vinyl_bind", "127.0.0.1"), vinyl_port)

    if args.once:
        return 0 if bridge.tick() else 1
    try:
        bridge.run_forever()
    except KeyboardInterrupt:
        LOG.info("Stopped")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
