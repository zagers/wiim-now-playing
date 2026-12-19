from __future__ import annotations

import threading

from .wiim import Track


class VinylOverride:
    """Thread-safe holder for a manually selected "now spinning" vinyl track."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._track: Track | None = None

    def set(self, track: Track) -> None:
        with self._lock:
            self._track = track

    def clear(self) -> None:
        with self._lock:
            self._track = None

    def get(self) -> Track | None:
        with self._lock:
            return self._track
