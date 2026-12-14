from wiim_art.service import Bridge
from wiim_art.wiim import Track


class FakeWiim:
    def __init__(self, track):
        self.track = track

    def get_state(self):
        return self.track


class FakeTidbyt:
    def __init__(self):
        self.pushed = []

    def push_png(self, png, background=True):
        self.pushed.append(png)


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


def test_pushes_once_per_track():
    tid = FakeTidbyt()
    b = Bridge(FakeWiim(_track("A")), tid, None, renderer=lambda t, c: b"png")
    t = 0
    assert b.tick(now=t) is True
    assert b.tick(now=t + 3) is False
    t = 4
    b._wiim.track = _track("B")
    assert b.tick(now=t) is True
    assert len(tid.pushed) == 2


def test_debounces_track_change_for_late_art():
    tid = FakeTidbyt()
    b = Bridge(FakeWiim(_track("A")), tid, None, renderer=lambda t, c: b"png")
    b.tick(now=0)
    b._wiim.track = _track("B")
    assert b.tick(now=1.0) is False  # waiting for art
    assert b.tick(now=3.0) is True


def test_refreshes_progress_bar_periodically():
    tid = FakeTidbyt()
    track = _track("A")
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
        None,
        renderer=lambda t, c: f"{t.position}".encode(),
    )
    assert b.tick(now=0) is True
    assert b.tick(now=10) is False
    b._wiim.track = Track(**{**track.__dict__, "position": 40})
    assert b.tick(now=29) is False
    assert b.tick(now=31) is True
    assert tid.pushed[-1] == b"40"
