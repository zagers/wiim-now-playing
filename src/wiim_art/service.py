from __future__ import annotations

import argparse
import logging
import time
from datetime import datetime
from pathlib import Path

from .covers import CoverCache, fetch_cover, lookup_cover
from .render import render
from .tidbyt import TidbytClient
from .wiim import Track, WiimClient

LOG = logging.getLogger("wiim_art")
DEBOUNCE_SECONDS = 1.5
PROGRESS_REFRESH_SECONDS = 30.0
BACKOFF_SECONDS = (5.0, 10.0, 30.0)


def cover_for(track: Track, covers: CoverCache | None) -> bytes | None:
    """Return cover bytes for a track, using the cache and fallback lookup."""
    if covers is None:
        return None
    cached = covers.get(track.identity)
    if cached is not None:
        return cached
    data = fetch_cover(track.art_url) if track.art_url else None
    if data is None and track.title:
        data = lookup_cover(track.title, track.artist)
    if data is not None:
        covers.put(track.identity, data)
    return data


class Bridge:
    def __init__(
        self,
        wiim,
        tidbyt,
        covers,
        renderer=render,
        clock=time.monotonic,
    ) -> None:
        self._wiim = wiim
        self._tidbyt = tidbyt
        self._covers = covers
        self._renderer = renderer
        self._clock = clock
        self.poll_seconds = 2.0

        self._last_key: tuple | None = None
        self._last_image: bytes | None = None
        self._last_push_at: float | None = None
        self._pending_key: tuple | None = None
        self._last_idle_minute: str | None = None
        self._failure_count = 0
        self._backoff_until = 0.0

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

    def _push(self, image: bytes, now: float) -> bool:
        try:
            self._tidbyt.push_png(image, background=True)
        except Exception as exc:  # noqa: BLE001 - keep the bridge alive
            self._note_failure(now, exc)
            return False
        self._note_success()
        LOG.info("Pushed %d-byte frame", len(image))
        return True

    def _tick_idle(self, now: float) -> bool:
        minute = datetime.now().strftime("%Y-%m-%dT%H:%M")
        if self._last_idle_minute == minute and self._last_image is not None:
            return False
        image = self._renderer(None, None)
        if not self._push(image, now):
            return False
        self._last_idle_minute = minute
        self._last_key = None
        self._last_image = image
        self._last_push_at = now
        return True

    def _tick_track(self, track: Track, now: float) -> bool:
        key = self._state_key(track)
        pending = self._pending_key == key
        changed = key != self._last_key
        if not changed and not pending:
            progress_due = (
                track.is_playing
                and track.duration > 0
                and self._last_push_at is not None
                and now - self._last_push_at >= PROGRESS_REFRESH_SECONDS
            )
            if not progress_due:
                return False

        elapsed = (
            now - self._last_push_at if self._last_push_at is not None else None
        )
        cover = cover_for(track, self._covers)

        if self._last_image is not None and elapsed is not None:
            if cover is None and elapsed < DEBOUNCE_SECONDS:
                self._pending_key = key
                return False

        image = self._renderer(track, cover)
        if not changed and not pending and image == self._last_image:
            return False
        if not self._push(image, now):
            self._pending_key = key
            return False

        self._last_key = key
        self._pending_key = None
        self._last_image = image
        self._last_push_at = now
        self._last_idle_minute = None
        return True

    def tick(self, now: float | None = None) -> bool:
        now = self._clock() if now is None else now
        if now < self._backoff_until:
            return False
        try:
            track = self._wiim.get_state()
        except Exception as exc:  # noqa: BLE001 - keep the bridge alive
            self._note_failure(now, exc)
            return False
        if track is None:
            return self._tick_idle(now)
        return self._tick_track(track, now)

    def run_forever(self) -> None:
        LOG.info("Watching WiiM; polling every %.1fs", self.poll_seconds)
        while True:
            self.tick()
            time.sleep(self.poll_seconds)


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="WiiM album art on a TidByt")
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
    parser.add_argument("--verbose", action="store_true")
    return parser


def main(argv: list[str] | None = None) -> int:
    from .config import Config

    args = _build_parser().parse_args(argv)
    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
    )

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

    if args.dry_run:
        track = wiim.get_state()
        cover = cover_for(track, covers) if track is not None else None
        png = render(track, cover)
        args.preview.write_bytes(png)
        LOG.info("Wrote preview to %s", args.preview)
        return 0

    bridge = Bridge(wiim, tidbyt, covers)
    bridge.poll_seconds = config.poll_seconds
    if args.once:
        bridge.tick()
        return 0
    try:
        bridge.run_forever()
    except KeyboardInterrupt:
        LOG.info("Stopped")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
