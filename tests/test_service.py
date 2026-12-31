import json
import pytest
from http.client import HTTPConnection
from pathlib import Path
from types import SimpleNamespace

from wiim_now_playing.config import Config
from wiim_now_playing.covers import CoverCache
from wiim_now_playing.listen import ListenConfig, ListenSession, ListenState, listening_track
from wiim_now_playing.service import Bridge, cover_for, cover_key
from wiim_now_playing.settings import EnvSettingsStore
from wiim_now_playing.tidbyt import TidbytError
from wiim_now_playing.vinyl import VinylOverride
from wiim_now_playing.web import VinylWebServer
from wiim_now_playing.wiim import Track, WiimError


class FakeWiim:
    def __init__(self, track):
        self.track = track

    def get_state(self):
        return self.track


class FakeTidbyt:
    def __init__(self):
        self.pushed = []
        self.pushes = []

    def push_image(self, image_data, background=True):
        self.pushed.append(image_data)
        self.pushes.append((image_data, background))

    def push_png(self, png, background=True):
        self.push_image(png, background=background)


def _track(title="A"):
    return Track(
        title=title,
        artist="B",
        album="C",
        art_url=None,
        source="Network",
        is_playing=True,
        is_live=True,
        position=0,
        duration=0,
        track_id=None,
    )


def _config():
    return SimpleNamespace(
        wiim_host="wiim.local",
        tidbyt_token="token",
        tidbyt_device_id="device",
        tidbyt_installation_id="wiimnowplaying",
        poll_seconds=2.0,
    )


def test_pushes_once_per_track():
    tid = FakeTidbyt()
    b = Bridge(FakeWiim(_track("A")), tid, None, renderer=lambda t, c: t.title.encode())
    t = 0
    assert b.tick(now=t) is True
    assert b.tick(now=t + 3) is False
    t = 4
    b._wiim.track = _track("B")
    assert b.tick(now=t) is False  # debounce after the change
    assert b.tick(now=t + 1.6) is True
    assert len(tid.pushed) == 2


def test_debounces_track_change_for_late_art():
    tid = FakeTidbyt()
    b = Bridge(FakeWiim(_track("A")), tid, None, renderer=lambda t, c: t.title.encode())
    b.tick(now=0)
    b._wiim.track = _track("B")
    assert b.tick(now=1.0) is False  # waiting for art
    assert b.tick(now=3.0) is True


def test_debounce_uses_track_change_not_last_push():
    tid = FakeTidbyt()
    b = Bridge(FakeWiim(_track("A")), tid, None, renderer=lambda t, c: t.title.encode())
    assert b.tick(now=0) is True
    b._wiim.track = _track("B")  # arrives a minute after the last push
    assert b.tick(now=60.0) is False  # still waits for late art
    assert b.tick(now=61.0) is False
    assert b.tick(now=61.6) is True
    assert len(tid.pushed) == 2


def test_retries_cover_after_miss(monkeypatch):
    state = {"cover": None}
    monkeypatch.setattr(
        "wiim_now_playing.service.cover_for", lambda track, covers: state["cover"]
    )
    tid = FakeTidbyt()
    b = Bridge(
        FakeWiim(_track("A")),
        tid,
        CoverCache(),
        renderer=lambda t, c: c or b"none",
    )
    assert b.tick(now=0) is True
    assert tid.pushed[-1] == b"none"
    state["cover"] = b"art"
    assert b.tick(now=5.0) is False  # retry not due yet
    assert b.tick(now=16.0) is True
    assert tid.pushed[-1] == b"art"


def test_idle_has_grace_period_then_clock():
    tid = FakeTidbyt()
    wiim = FakeWiim(_track("A"))
    b = Bridge(
        wiim,
        tid,
        None,
        renderer=lambda t, c: b"idle" if t is None else b"track",
    )
    assert b.tick(now=0) is True
    wiim.track = None
    assert b.tick(now=10.0) is False
    assert b.tick(now=40.0) is True
    assert tid.pushed[-1] == b"idle"

def test_vinyl_override_pushes_and_skips_wiim():
    tid = FakeTidbyt()
    wiim = FakeWiim(_track("WiiM"))
    vinyl = VinylOverride()
    vinyl.set(Track("Nevermind", "Nirvana", "Nevermind", None, "Vinyl", True, True, 0, 0, "discogs:1"))
    b = Bridge(
        wiim,
        tid,
        None,
        renderer=lambda t, c: f"{t.source}:{t.title}".encode(),
        vinyl=vinyl,
    )
    assert b.tick(now=0) is True
    assert tid.pushed[-1] == b"Vinyl:Nevermind"
    # still shows vinyl, not WiiM
    assert b.tick(now=2) is False


class FakeListen:
    def __init__(self, state: ListenState):
        self.state = state

    def snapshot(self) -> ListenState:
        return self.state


def _detected_track(title="Detected"):
    return Track(title, "Artist", "Album", None, "Detected", True, True, 0, 0, "mbid:1")


def test_armed_listening_shows_placeholder_ahead_of_vinyl_and_wiiM():
    tid = FakeTidbyt()
    vinyl = VinylOverride()
    vinyl.set(_track("Vinyl"))
    listen = FakeListen(ListenState(enabled=True, status="listening"))
    bridge = Bridge(
        FakeWiim(_track("WiiM")),
        tid,
        None,
        renderer=lambda track, cover: (
            b"idle" if track is None else str(track.title).encode()
        ),
        vinyl=vinyl,
        listen=listen,
    )

    assert bridge.tick(now=0) is True
    assert tid.pushed[-1] == "Listening…".encode()


def test_detected_track_shows_instead_of_placeholder():
    tid = FakeTidbyt()
    listen = FakeListen(
        ListenState(enabled=True, status="matched", detected_track=_detected_track())
    )
    bridge = Bridge(
        FakeWiim(_track("WiiM")),
        tid,
        None,
        renderer=lambda track, cover: (
            b"idle" if track is None else str(track.title).encode()
        ),
        listen=listen,
    )

    assert bridge.tick(now=0) is True
    assert tid.pushed[-1] == b"Detected"


def test_disarmed_listening_preserves_vinyl_priority():
    tid = FakeTidbyt()
    vinyl = VinylOverride()
    vinyl.set(_track("Vinyl"))
    listen = FakeListen(ListenState(enabled=False))
    bridge = Bridge(
        FakeWiim(_track("WiiM")),
        tid,
        None,
        renderer=lambda track, cover: (
            b"idle" if track is None else str(track.title).encode()
        ),
        vinyl=vinyl,
        listen=listen,
    )

    assert bridge.tick(now=0) is True
    assert tid.pushed[-1] == b"Vinyl"


def test_disabling_listening_returns_to_idle_clock_immediately():
    tid = FakeTidbyt()
    listen = FakeListen(
        ListenState(enabled=True, status="matched", detected_track=_detected_track())
    )
    bridge = Bridge(
        FakeWiim(None),
        tid,
        None,
        renderer=lambda track, cover: (
            b"idle" if track is None else str(track.title).encode()
        ),
        listen=listen,
    )
    assert bridge.tick(now=0) is True
    assert tid.pushed[-1] == b"Detected"

    listen.state = ListenState(enabled=False)
    assert bridge.tick(now=10) is True
    assert tid.pushed[-1] == b"idle"


def test_cleared_vinyl_override_falls_back_to_idle_clock():
    tid = FakeTidbyt()
    wiim = FakeWiim(None)
    vinyl = VinylOverride()
    vinyl.set(Track("Nevermind", "Nirvana", "Nevermind", None, "Vinyl", True, True, 0, 0, "discogs:1"))
    b = Bridge(
        wiim,
        tid,
        None,
        renderer=lambda t, c: b"idle" if t is None else b"vinyl",
        vinyl=vinyl,
    )
    assert b.tick(now=0) is True
    assert tid.pushed[-1] == b"vinyl"
    vinyl.clear()
    # explicit clear should return immediately (no idle grace wait)
    assert b.tick(now=10.0) is True
    assert tid.pushed[-1] == b"idle"



def test_skips_identical_frames_on_change():
    tid = FakeTidbyt()
    b = Bridge(FakeWiim(_track("A")), tid, None, renderer=lambda t, c: b"same")
    assert b.tick(now=0) is True
    b._wiim.track = _track("B")
    assert b.tick(now=60.0) is False  # debounce window
    assert b.tick(now=61.6) is False  # rendered frame is identical
    assert len(tid.pushed) == 1


def test_returning_to_pending_track_still_debounces():
    tid = FakeTidbyt()
    b = Bridge(FakeWiim(_track("A")), tid, None, renderer=lambda t, c: t.title.encode())
    assert b.tick(now=0) is True
    b._wiim.track = _track("B")
    assert b.tick(now=1.0) is False
    b._wiim.track = _track("A")
    assert b.tick(now=2.0) is False
    b._wiim.track = _track("B")
    assert b.tick(now=3.0) is False  # pending window restarts here
    assert b.tick(now=4.6) is True


def test_progress_plateau_does_not_refetch_cover(monkeypatch):
    calls = []

    def fake_cover(track, covers):
        calls.append(1)
        covers.put(cover_key(track), b"cover")
        return b"cover"

    monkeypatch.setattr("wiim_now_playing.service.cover_for", fake_cover)
    track = Track(
        title="A",
        artist="B",
        album="C",
        art_url=None,
        source="Spotify",
        is_playing=True,
        is_live=False,
        position=0,
        duration=200,
        track_id=None,
    )
    b = Bridge(
        FakeWiim(track),
        FakeTidbyt(),
        CoverCache(),
        renderer=lambda t, c: b"frame",  # ignores position, so frames repeat
    )
    assert b.tick(now=0) is True
    b._wiim.track = Track(**{**track.__dict__, "position": 200})
    for t in range(2, 92, 2):
        b.tick(now=t)
    assert len(calls) == 1


def test_track_position_change_does_not_repush(monkeypatch):
    monkeypatch.setattr("wiim_now_playing.service.cover_for", lambda track, covers: b"cover")
    tid = FakeTidbyt()
    track = Track(
        title="A",
        artist="B",
        album="C",
        art_url=None,
        source="Spotify",
        is_playing=True,
        is_live=False,
        position=0,
        duration=200,
        track_id=None,
    )
    b = Bridge(
        FakeWiim(track),
        tid,
        CoverCache(),
        renderer=lambda t, c: f"{t.title}".encode(),
    )
    assert b.tick(now=0) is True
    assert len(tid.pushed) == 1
    # Position updates over time, but track metadata is unchanged
    b._wiim.track = Track(**{**track.__dict__, "position": 40})
    assert b.tick(now=35) is False
    assert len(tid.pushed) == 1


def test_cover_for_prefers_art_url_over_cached_lookup(monkeypatch):
    cache = CoverCache()
    track = _track("A")
    cache.put(track.identity + ("",), b"lookup")
    monkeypatch.setattr("wiim_now_playing.service.fetch_cover", lambda url, timeout=8.0: b"url")
    art_track = Track(**{**track.__dict__, "art_url": "https://example/cover.jpg"})
    assert cover_for(art_track, cache) == b"url"
    assert cover_for(art_track, cache) == b"url"


def test_cover_for_skips_lookup_when_url_fetch_fails(monkeypatch):
    called = []
    monkeypatch.setattr("wiim_now_playing.service.fetch_cover", lambda url, timeout=8.0: None)
    monkeypatch.setattr(
        "wiim_now_playing.service.lookup_cover", lambda *a, **k: called.append(a)
    )
    track = _track("A")
    art_track = Track(**{**track.__dict__, "art_url": "https://example/cover.jpg"})
    assert cover_for(art_track, CoverCache()) is None
    assert called == []


def test_cover_for_treats_non_http_url_as_missing(monkeypatch):
    called = []
    monkeypatch.setattr(
        "wiim_now_playing.service.lookup_cover", lambda *a, **k: called.append(a) or b"lookup"
    )
    track = _track("A")
    art_track = Track(**{**track.__dict__, "art_url": "file:///cover.jpg"})
    assert cover_for(art_track, CoverCache()) == b"lookup"
    assert called


def test_cover_for_skips_lookup_for_listening_placeholder(monkeypatch):
    called = []
    monkeypatch.setattr(
        "wiim_now_playing.service.lookup_cover", lambda *a, **k: called.append(a) or b"lookup"
    )
    from wiim_now_playing.listen import listening_track
    track = listening_track()
    assert cover_for(track, CoverCache()) is None
    assert called == []


def test_listening_placeholder_does_not_mark_cover_missing_or_debounce():
    from wiim_now_playing.listen import ListenConfig, ListenSession
    session = ListenSession(ListenConfig(), recognizer=lambda c: None)
    session.enable()
    try:
        tidbyt = FakeTidbyt()
        b = Bridge(
            FakeWiim(None),
            tidbyt,
            CoverCache(),
            renderer=lambda t, c, **k: b"frame",
            listen=session,
        )
        # Set a previous image so debounce would take effect if cover was considered missing
        b._last_image = b"previous_clock"
        assert b.tick(now=10.0) is True
        assert b._cover_missing is False
        assert tidbyt.pushed == [b"frame"]
    finally:
        session.disable()




def test_dry_run_reports_unreachable_wiim(monkeypatch, tmp_path):
    monkeypatch.setattr(Config, "load", staticmethod(_config))
    monkeypatch.setattr(
        "wiim_now_playing.wiim.WiimClient.get_state",
        lambda self: (_ for _ in ()).throw(WiimError("offline")),
    )
    preview = tmp_path / "preview.png"
    from wiim_now_playing.service import main

    assert main(["--dry-run", "--preview", str(preview)]) == 1
    assert not preview.exists()


def test_once_returns_nonzero_when_unreachable(monkeypatch):
    monkeypatch.setattr(Config, "load", staticmethod(_config))
    monkeypatch.setattr(
        "wiim_now_playing.wiim.WiimClient.get_state",
        lambda self: (_ for _ in ()).throw(WiimError("offline")),
    )
    from wiim_now_playing.service import main

    assert main(["--once"]) == 1


def test_paused_track_transitions_to_clock_after_timeout():
    tid = FakeTidbyt()
    track_playing = Track("A", "B", "C", None, "Spotify", True, False, 0, 200, None)
    track_paused = Track("A", "B", "C", None, "Spotify", False, False, 0, 200, None)
    wiim = FakeWiim(track_playing)
    b = Bridge(
        wiim,
        tid,
        CoverCache(),
        renderer=lambda t, c: b"clock" if t is None else (b"paused" if not t.is_playing else b"play"),
    )
    # Starts playing at t=0
    assert b.tick(now=0) is True
    assert tid.pushed[-1] == b"play"

    # User pauses at t=10
    wiim.track = track_paused
    assert b.tick(now=10) is False  # debounce window
    assert b.tick(now=12) is True
    assert tid.pushed[-1] == b"paused"

    # Still paused at t=40 (within 1 min of pause)
    assert b.tick(now=40) is False

    # Paused for > 60s (t=75, which is 65s after pause at t=10)
    assert b.tick(now=75) is True
    assert tid.pushed[-1] == b"clock"

    # When music resumes at t=90, immediately returns to track
    wiim.track = track_playing
    assert b.tick(now=90) is False  # debounce
    assert b.tick(now=92) is True
    assert tid.pushed[-1] == b"play"

import logging
from pathlib import Path

from wiim_now_playing.service import configure_logging


def test_configure_logging_rotates_file(tmp_path: Path, monkeypatch):
    import wiim_now_playing.service as service

    monkeypatch.setattr(service, "LOG_MAX_BYTES", 1024)
    monkeypatch.setattr(service, "LOG_BACKUP_COUNT", 2)
    log = tmp_path / "wiim-now-playing.log"
    service.configure_logging(verbose=False, log_file=log)
    logger = logging.getLogger("wiim_now_playing")

    for i in range(200):
        logger.info("line-%04d %s", i, "x" * 80)

    for handler in logging.getLogger().handlers:
        handler.flush()

    assert log.exists()
    assert log.stat().st_size <= 1500
    assert (tmp_path / "wiim-now-playing.log.1").exists()
    # backup count 2 means at most .1 and .2
    assert not (tmp_path / "wiim-now-playing.log.3").exists()


def test_set_clock_style_applies_immediately():
    tid = FakeTidbyt()
    seen = []

    def renderer(track, cover, clock_style="basic"):
        seen.append(clock_style)
        return clock_style.encode()

    b = Bridge(FakeWiim(None), tid, None, renderer=renderer)
    b._idle_since = 0.0  # bypass grace so the first frame is pushed
    assert b.tick(now=100) is True
    assert tid.pushed[-1] == b"basic"

    b.set_clock_style("flip")
    assert b.clock_style == "flip"
    assert b._wake.is_set()
    assert b._last_image is None
    assert b.tick(now=101) is True
    assert tid.pushed[-1] == b"flip"
    assert seen == ["basic", "flip"]


def test_set_clock_style_ignores_invalid():
    b = Bridge(FakeWiim(None), FakeTidbyt(), None, clock_style="basic")
    assert b.set_clock_style("bogus") is False
    assert b.set_clock_style("basic") is False
    assert b.clock_style == "basic"
    assert not b._wake.is_set()


@pytest.mark.parametrize("state", ["idle", "playing", "paused", "vinyl"])
def test_set_clock_style_refreshes_every_display_state(state):
    tid = FakeTidbyt()
    seen = []

    def renderer(track, cover, clock_style="basic"):
        seen.append(clock_style)
        return clock_style.encode()

    wiim = FakeWiim(None)
    vinyl = VinylOverride()
    if state == "playing":
        wiim.track = _track("A")
    elif state == "paused":
        wiim.track = Track("A", "B", "C", None, "Spotify", False, False, 0, 200, None)
    elif state == "vinyl":
        vinyl.set(Track("Record", "Artist", "Album", None, "Vinyl", True, False, 0, 0, "discogs:1"))

    b = Bridge(wiim, tid, None, renderer=renderer, vinyl=vinyl)
    if state == "idle":
        b._idle_since = 0.0  # bypass grace for the first clock frame

    assert b.tick(now=0) is True
    assert tid.pushed[-1] == b"basic"

    assert b.set_clock_style("flip") is True
    assert b.tick(now=1) is True
    assert tid.pushed[-1] == b"flip"
    assert seen[-1] == "flip"


class FakeDiscogsClient:
    def get_release(self, release_id):
        return None

    def search_collection(self, query, username=None, per_page=25):
        return []


def _post_settings(port: int, token: str, values: dict) -> int:
    conn = HTTPConnection("127.0.0.1", port, timeout=5)
    conn.request(
        "POST",
        f"/api/settings?t={token}",
        body=json.dumps(values),
        headers={"Content-Type": "application/json"},
    )
    resp = conn.getresponse()
    status = resp.status
    resp.read()
    conn.close()
    return status


def test_web_settings_applies_clock_to_bridge(tmp_path: Path):
    env = tmp_path / ".env"
    env.write_text("CLOCK_STYLE=basic\n")
    bridge = Bridge(FakeWiim(None), FakeTidbyt(), None)
    server = VinylWebServer(
        VinylOverride(),
        FakeDiscogsClient(),
        bind="127.0.0.1",
        port=0,
        token="token",
        settings_store=EnvSettingsStore(env),
        on_clock_style=bridge.set_clock_style,
    )
    server.start()
    try:
        values = {
            "WIIM_HOST": "wiim.local",
            "TIDBYT_DEVICE_ID": "device",
            "TIDBYT_API_TOKEN": "token",
            "TIDBYT_INSTALLATION_ID": "wiimnowplaying",
            "POLL_SECONDS": "2",
            "CLOCK_STYLE": "nixie",
            "DISCOGS_TOKEN": "",
            "DISCOGS_USERNAME": "",
            "VINYL_BIND": "127.0.0.1",
            "VINYL_PORT": "8787",
            "VINYL_TOKEN": "",
        }
        assert _post_settings(server.port, "token", values) == 200
        assert bridge.clock_style == "nixie"
        assert bridge._wake.is_set()
    finally:
        server.stop()


def test_main_starts_web_without_discogs_token(monkeypatch):
    class FakeWebServer:
        instances = []

        def __init__(self, vinyl, discogs, **kwargs):
            self.vinyl = vinyl
            self.discogs = discogs
            self.kwargs = kwargs
            self.started = False
            FakeWebServer.instances.append(self)

        def start(self):
            self.started = True

    cfg = SimpleNamespace(
        wiim_host="wiim.local",
        tidbyt_token="token",
        tidbyt_device_id="device",
        tidbyt_installation_id="wiimnowplaying",
        poll_seconds=2.0,
        clock_style="basic",
        vinyl_port=8787,
        vinyl_bind="127.0.0.1",
        vinyl_token="lan",
        discogs_token=None,
        discogs_username=None,
        listen_enabled=True,
        listen_device="plughw:1,0",
        listen_seconds=8,
        listen_interval_seconds=30,
    )
    bridges = []
    real_init = Bridge.__init__

    def recording_init(self, *args, **kwargs):
        real_init(self, *args, **kwargs)
        bridges.append(self)

    monkeypatch.setattr(Config, "load", staticmethod(lambda: cfg))
    monkeypatch.setattr("wiim_now_playing.web.VinylWebServer", FakeWebServer)
    monkeypatch.setattr(Bridge, "__init__", recording_init)
    monkeypatch.setattr(Bridge, "run_forever", lambda self: None)
    from wiim_now_playing.service import main

    assert main([]) == 0
    assert len(FakeWebServer.instances) == 1
    web = FakeWebServer.instances[0]
    assert web.started is True
    assert web.discogs is None
    assert isinstance(web.kwargs["settings_store"], EnvSettingsStore)
    assert callable(web.kwargs["on_clock_style"])
    assert web.kwargs["token"] == "lan"

    assert len(bridges) == 1
    listen_session = web.kwargs["listen"]
    assert isinstance(listen_session, ListenSession)
    assert web.kwargs["listen_enabled"] is True
    assert listen_session._config == ListenConfig(
        device="plughw:1,0",
        seconds=8,
        interval_seconds=30,
    )
    assert bridges[0]._listen is listen_session


def test_track_change_push_is_foreground():
    tid = FakeTidbyt()
    b = Bridge(FakeWiim(_track("A")), tid, None, renderer=lambda t, c: t.title.encode())
    assert b.tick(now=0) is True
    assert tid.pushes == [(b"A", False)]


def test_idle_clock_push_stays_in_background():
    tid = FakeTidbyt()
    wiim = FakeWiim(_track("A"))
    b = Bridge(
        wiim,
        tid,
        None,
        renderer=lambda t, c: b"idle" if t is None else b"track",
    )
    b.tick(now=0)
    wiim.track = None
    assert b.tick(now=10.0) is False  # idle grace starts here
    assert b.tick(now=40.0) is True
    assert tid.pushes[-1] == (b"idle", True)


def test_detected_track_push_is_foreground():
    tid = FakeTidbyt()
    listen = FakeListen(
        ListenState(enabled=True, status="matched", detected_track=_detected_track())
    )
    bridge = Bridge(
        FakeWiim(None),
        tid,
        None,
        renderer=lambda track, cover: (
            b"idle" if track is None else str(track.title).encode()
        ),
        listen=listen,
    )
    assert bridge.tick(now=0) is True
    assert tid.pushes == [(b"Detected", False)]


def test_failed_foreground_push_retries_in_foreground():
    tid = FakeTidbyt()
    fail_next = {"yes": True}
    original_push_image = tid.push_image

    def flaky_push_image(image_data, background=True):
        if fail_next["yes"]:
            fail_next["yes"] = False
            raise TidbytError("TidByt push failed: HTTP 500")
        original_push_image(image_data, background=background)

    tid.push_image = flaky_push_image
    b = Bridge(FakeWiim(_track("A")), tid, None, renderer=lambda t, c: t.title.encode())
    assert b.tick(now=100.0) is False
    assert b._backoff_until == 105.0
    assert b._pending_key == b._state_key(_track("A"))
    assert tid.pushes == []
    assert b.tick(now=104.0) is False
    assert b.tick(now=105.0) is True
    assert tid.pushes == [(b"A", False)]


def test_failed_foreground_cover_retry_keeps_track_pending(monkeypatch):
    state = {"cover": None}
    monkeypatch.setattr("wiim_now_playing.service.cover_for", lambda track, covers: state["cover"])
    tid = FakeTidbyt()
    attempts = {"count": 0}
    original_push_image = tid.push_image

    def flaky_push_image(image_data, background=True):
        if attempts["count"] == 1:  # fail the cover-retry push
            attempts["count"] += 1
            raise TidbytError("TidByt push failed: HTTP 500")
        attempts["count"] += 1
        original_push_image(image_data, background=background)

    tid.push_image = flaky_push_image
    b = Bridge(
        FakeWiim(_track("A")),
        tid,
        CoverCache(),
        renderer=lambda t, c: c or b"none",
    )
    assert b.tick(now=0) is True
    assert tid.pushes == [(b"none", False)]

    state["cover"] = b"art"
    assert b.tick(now=16.0) is False  # cover retry push fails
    assert b._backoff_until == 21.0
    assert b._pending_key == b._state_key(_track("A"))
    assert b.tick(now=20.0) is False  # still in backoff
    assert b.tick(now=21.0) is True
    assert tid.pushes[-1] == (b"art", False)
