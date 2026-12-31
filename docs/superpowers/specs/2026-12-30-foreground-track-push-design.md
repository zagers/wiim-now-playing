# Foreground push on track changes — design

## Intent
When listen mode detects a new song (or WiiM/vinyl track changes), `Pushed x-byte frame` appears in the log but the TidByt screen lags before showing it. Make new-song frames appear immediately.

## Root cause
`Bridge._push()` in `src/wiim_now_playing/service.py` always calls `push_image(image, background=True)`. TidByt's API treats `background=True` as "update the installation in the rotation without interrupting"; the image becomes visible only on that installation's next rotation slot. With `background=False` (TidByt's default), the push is immediately shown and resets the rotation cycle.

## Goals
- New detected / changed tracks appear on the TidByt immediately after the push succeeds.
- Idle clock updates stay in the background so night mode and other apps are not disturbed every minute.

## Non-goals
- Changing Shazam capture/recognition latency (~30s per cycle).
- Adding new environment settings or restart requirements.

## Approaches
1. **Foreground on track changes only (chosen)** — `_push()` takes a `background` flag; `_tick_track()` pushes with `background=False`, `_tick_idle()` keeps `background=True`. Immediate song updates without night-mode interruption on clock ticks.
2. Foreground for every push — one-line change, but every clock minute interrupts/resets night mode and rotation.
3. Configurable `TIDBYT_BACKGROUND` env toggle — extra config surface for no gain here.

## Design
- `Bridge._push(image, now, background=True)` forwards `background` to `self._tidbyt.push_image(image, background=background)`; logging, failure backoff, and return value unchanged.
- `_tick_track()` calls `self._push(image, now, background=False)`.
- `_tick_idle()` continues calling `self._push(image, now)` (background).
- Update `README.md` ("Pin the display") to describe foreground pushes on track changes and background clock updates.
- Tests: assert `_tick_track` sends `background=False` and `_tick_idle` sends `background=True`; keep `tests/test_tidbyt.py` default `background=True` intact.

## Constraints
- No secrets, device names, or hostnames in docs or tests.
- Full `.venv/bin/python -m pytest -q` passes locally before Pi deployment.
