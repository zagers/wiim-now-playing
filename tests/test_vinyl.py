from wiim_now_playing.vinyl import VinylOverride
from wiim_now_playing.wiim import Track


def _track(title="Nevermind"):
    return Track(
        title=title,
        artist="Nirvana",
        album=title,
        art_url=None,
        source="Vinyl",
        is_playing=True,
        is_live=True,
        position=0,
        duration=0,
        track_id="discogs:1",
    )


def test_override_set_get_clear():
    v = VinylOverride()
    assert v.get() is None
    track = _track()
    v.set(track)
    assert v.get() == track
    v.clear()
    assert v.get() is None
