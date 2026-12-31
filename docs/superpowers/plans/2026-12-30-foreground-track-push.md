# Foreground Track Push Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make new-song pushes appear immediately on the TidByt while keeping idle clock updates in the background.

**Architecture:** `Bridge._push()` gains a `background` flag forwarded to `TidbytClient.push_image()`. Track changes push with `background=False` (TidByt shows the frame immediately), idle clock pushes keep `background=True` (rotation/night mode undisturbed).

**Tech Stack:** Python 3.11+, `requests`, pytest, stdlib.

**Spec:** `docs/superpowers/specs/2026-12-30-foreground-track-push-design.md`

## Global Constraints
- Stdlib + existing `requests` only; no new dependencies.
- No secrets, personal paths, device names, or hostnames in code, tests, or docs.
- Full `.venv/bin/python -m pytest -q` passes locally before Pi deployment.
- No new environment settings or restart requirements.

## Review Focus
- **Idle clock push at night:** must stay `background=True` so night mode is not interrupted every minute — pinned by `test_idle_clock_push_stays_in_background`.
- **Listen-mode detected track change:** must push `background=False` so the new song appears immediately — pinned by `test_detected_track_push_is_foreground`.
- **WiiM/vinyl track change:** must also push `background=False` — pinned by `test_track_change_push_is_foreground`.
- **Failed foreground push:** must still set backoff and leave `_pending_key` for retry — pinned by existing backoff/error tests plus `_tick_track` unchanged error path.
- **TidbytClient default:** `push_image()` default stays `background=True` so any other caller remains non-interruptive — pinned by existing `tests/test_tidbyt.py::test_push_encodes_base64_and_installation`.

---

### Task 1: Foreground push on track changes

**Files:**
- Modify: `src/wiim_now_playing/service.py:153-161` (`_push`), `src/wiim_now_playing/service.py:235` (`_tick_track`)
- Modify: `tests/test_service.py` (`FakeTidbyt` and new tests)
- Modify: `README.md:186-191`
- Create: `docs/superpowers/specs/2026-12-30-foreground-track-push-design.md` (already written; commit with this task)

**Interfaces:**
- Consumes: `TidbytClient.push_image(image_data: bytes, background: bool = True) -> None`
- Produces: `Bridge._push(image: bytes, now: float, background: bool = True) -> bool`

- [ ] **Step 1: Write the failing tests**

Extend `FakeTidbyt` in `tests/test_service.py` to record `(image_data, background)` tuples (e.g. `self.pushes = []`, append in `push_image`), while keeping `self.pushed` (list of image bytes) for existing tests. Add:

```python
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
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `.venv/bin/python -m pytest -q tests/test_service.py -k "foreground or background"`
Expected: FAIL (`False` pushed or `tid.pushes` missing).

- [ ] **Step 3: Implement the change**

In `src/wiim_now_playing/service.py`, change `_push` signature to `def _push(self, image: bytes, now: float, background: bool = True) -> bool:` and pass `background=background` to `self._tidbyt.push_image(...)`. In `_tick_track`, call `self._push(image, now, background=False)`. Leave `_tick_idle` calling `self._push(image, now)`.

Update `README.md` "Pin the display" to say track changes push immediately (foreground), while clock/idle updates stay in the background so night mode and other apps are not disturbed.

- [ ] **Step 4: Run full test suite**

Run: `.venv/bin/python -m pytest -q`
Expected: PASS (all tests, including the three new ones).

- [ ] **Step 5: Commit**

```bash
git add src/wiim_now_playing/service.py tests/test_service.py README.md docs/superpowers/specs/2026-12-30-foreground-track-push-design.md docs/superpowers/plans/2026-12-30-foreground-track-push.md
git commit -m "feat: push track changes in foreground for immediate TidByt updates"
```
