# Env Settings UI Design

## Intent
Let the user adjust all `wiim-now-playing` `.env` settings from the existing phone-friendly local web UI, without editing files over SSH. Clock style must apply immediately; other settings are saved to `.env` and require a normal service restart.

## Goals
- Add a token-protected `/settings` page linked from the vinyl “Now Spinning” page.
- Edit all settings defined in `.env.example`: `WIIM_HOST`, `TIDBYT_DEVICE_ID`, `TIDBYT_API_TOKEN`, `TIDBYT_INSTALLATION_ID`, `POLL_SECONDS`, `CLOCK_STYLE`, `DISCOGS_TOKEN`, `DISCOGS_USERNAME`, `VINYL_BIND`, `VINYL_PORT`, `VINYL_TOKEN`.
- Preserve unknown lines/comments in `.env` where possible and write safely.
- Mask secret fields by default; allow reveal and blank-to-keep semantics.
- Validate values before saving.
- Immediately update running `CLOCK_STYLE` and wake the bridge for a refresh.
- For non-clock changes, display “Saved to .env — restart wiim-now-playing to apply.”

## Non-goals
- No restart button and no live apply for non-clock settings.
- No new dependencies.
- No remote/public exposure; continue binding only when configured and require `VINYL_TOKEN` for all pages/APIs when set.
- Do not print or log secret values.

## Constraints
- `Config.load()` reads `.env` only at process startup.
- The web server currently starts only when `VINYL_PORT` and `DISCOGS_TOKEN` are set; this feature changes it to start whenever `VINYL_PORT` is set so settings can repair missing Discogs config.
- Vinyl play/search remain disabled when Discogs is not configured.

## Approaches
1. **Extend existing vinyl web UI (chosen).** Add `/settings` and `/api/settings` to `VinylWebServer`, reuse existing token auth and mobile styling. Lowest footprint, no second service, consistent with current LAN workflow. Trade-off: settings UI is only reachable when the vinyl web server is enabled (`VINYL_PORT` set).
2. **Separate settings server on another port.** Cleaner separation from vinyl UI, but doubles server setup/auth and duplicates pages. Rejected as unnecessary for this small home-LAN tool.
3. **Settings + restart button.** More convenient but requires process/systemd permissions and behavior that varies between local runs and Pi. Rejected; user will restart manually.

## Design
- Add an `EnvSettingsStore` responsible only for reading/writing `.env` text:
  - Known keys are updated in place when present; missing keys are appended.
  - Unknown keys, blank lines, and comment lines are preserved.
  - Secret fields tolerate blank input as “keep current value”.
- Add settings API to the web server:
  - `GET /settings` returns mobile-friendly HTML form.
  - `GET /api/settings` returns current non-secret values and secret presence flags (never raw secrets).
  - `POST /api/settings` saves submitted fields and returns per-field status plus target path.
- Validation:
  - Required: `TIDBYT_DEVICE_ID`, `TIDBYT_API_TOKEN`.
  - Numeric: `POLL_SECONDS` (min 2.0), `VINYL_PORT` (blank disables; otherwise 1–65535).
  - Enum: `CLOCK_STYLE` in `basic|flip|nixie`.
  - Installation ID kept pinned/defaulted to `wiim-now-playing`; warn if changed rather than silently accepting weird IDs.
- Runtime behavior:
  - If `CLOCK_STYLE` changed, call a callback into `Bridge` to set `bridge.clock_style` and wake the loop; optionally force a render of current display so the new clock style appears promptly.
  - For all other changes, return a restart notice.
- UI style:
  - Reuse dark mobile layout from existing pages.
  - Form fields grouped: WiiM/TidByt, Clock, Discogs/Vinyl.
  - Secrets rendered as password inputs with a “show/hide” toggle and helper text “leave blank to keep current value”.

## Builder latitude
- Choose exact helper names and HTML template structure.
- Decide whether to write `.env` atomically via temp file + `os.replace`; recommended.
- Add focused tests for env update semantics, settings endpoints/auth, validation, and immediate clock style application.
