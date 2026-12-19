from __future__ import annotations

import html
import json
import math
import threading
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, quote, urlparse

from .config import DEFAULT_INSTALLATION_ID
from .discogs import DiscogsClient, DiscogsError
from .settings import EnvSettingsStore, KNOWN_KEYS, SECRET_KEYS
from .vinyl import VinylOverride


INDEX_HTML = """<!doctype html>
<html lang="en">
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>WiiMart Vinyl</title>
<style>
  body { font-family: -apple-system, system-ui, sans-serif; margin: 16px; background:#111; color:#eee; }
  h1 { margin: 0 0 12px; font-size: 22px; }
  .row { display:flex; gap:8px; margin-bottom:12px; }
  input { flex:1; font-size:18px; padding:10px; border-radius:8px; border:1px solid #444; background:#1b1b1b; color:#eee; }
  button { font-size:16px; padding:10px 14px; border-radius:8px; border:0; background:#2bd9c3; color:#111; font-weight:600; }
  button.secondary { background:#444; color:#eee; }
  button.small { font-size:13px; padding:8px 10px; }
  .card { display:flex; gap:10px; align-items:center; padding:10px; background:#1b1b1b; border-radius:10px; margin-bottom:8px; }
  .meta { flex:1; min-width:0; }
  .title { font-weight:700; }
  .artist { color:#bbb; font-size:14px; }
  .actions { display:flex; flex-direction:column; gap:6px; }
  img { width:56px; height:56px; object-fit:cover; border-radius:6px; background:#333; }
  #status { margin-bottom:12px; color:#bbb; }
  #toast { margin: 0 0 12px; color:#8fe3a2; min-height:1.2em; font-size:13px; }
  .small { color:#888; font-size:12px; margin-top:16px; word-break:break-all; }
  .toplink { float:right; font-size:14px; color:#8fd7ff; }
</style>
<a class="toplink" href="/settings">Settings</a>
<h1>Now Spinning</h1>
<div id="status">Loading...</div>
<div id="toast"></div>
<div class="row">
  <input id="q" placeholder="Search your Discogs collection" autocomplete="off">
  <button id="search">Search</button>
</div>
<div class="row">
  <button id="clear" class="secondary">Clear / Back to WiiM</button>
  <button id="copy-clear" class="secondary">Copy Clear URL</button>
</div>
<div id="results"></div>
<div class="small">Tip: Play URL format: <code>/play?release_id=&lt;id&gt;&amp;t=&lt;token&gt;</code> &nbsp; Clear: <code>/clear?t=&lt;token&gt;</code></div>
<script>
const token = new URLSearchParams(location.search).get('t') || '';
function withToken(path) {
  if (!token) return path;
  const u = new URL(path, location.origin);
  u.searchParams.set('t', token);
  return u.pathname + u.search;
}
function absoluteUrl(path) {
  return new URL(path, location.origin).toString();
}
function nfcPlayUrl(releaseId) {
  const u = new URL('/play', location.origin);
  u.searchParams.set('release_id', String(releaseId));
  if (token) u.searchParams.set('t', token);
  return u.toString();
}
function nfcClearUrl() {
  const u = new URL('/clear', location.origin);
  if (token) u.searchParams.set('t', token);
  return u.toString();
}
function showToast(msg) {
  const el = document.getElementById('toast');
  el.textContent = msg;
  setTimeout(() => { if (el.textContent === msg) el.textContent = ''; }, 1800);
}
async function copyText(text, label) {
  try {
    await navigator.clipboard.writeText(text);
    showToast(label + ' copied');
  } catch (e) {
    window.prompt('Copy ' + label + ':', text);
  }
}
async function refreshStatus() {
  const r = await fetch(withToken('/api/status'));
  const s = await r.json();
  document.getElementById('status').textContent = s.active
    ? `On TidByt: ${s.artist} — ${s.title} (${s.release_id || ''})`
    : 'No vinyl selected. Showing WiiM/clock.';
}
async function search() {
  const q = document.getElementById('q').value.trim();
  const r = await fetch(withToken('/api/search?q=' + encodeURIComponent(q)));
  const data = await r.json();
  const root = document.getElementById('results');
  root.innerHTML = '';
  for (const item of (data.results || [])) {
    const el = document.createElement('div');
    el.className = 'card';
    el.innerHTML = `
      <img src="${item.thumb || ''}" alt="">
      <div class="meta">
        <div class="title"></div>
        <div class="artist"></div>
      </div>
      <div class="actions">
        <button class="show">Show</button>
        <button class="copy secondary small">Copy Play URL</button>
      </div>`;
    el.querySelector('.title').textContent = item.title || '';
    el.querySelector('.artist').textContent = `${item.artist || ''} ${item.year || ''}`.trim();
    el.querySelector('.show').onclick = async () => {
      await fetch(withToken('/api/play'), {method:'POST', headers:{'Content-Type':'application/json','X-Vinyl-Token':token}, body: JSON.stringify({release_id: item.release_id})});
      refreshStatus();
    };
    el.querySelector('.copy').onclick = async () => {
      await copyText(nfcPlayUrl(item.release_id), 'Play URL');
    };
    root.appendChild(el);
  }
}
document.getElementById('search').onclick = search;
document.getElementById('q').addEventListener('keydown', (e) => { if (e.key === 'Enter') search(); });
document.getElementById('clear').onclick = async () => { await fetch(withToken('/api/clear'), {method:'POST', headers:{'X-Vinyl-Token':token}}); refreshStatus(); };
document.getElementById('copy-clear').onclick = async () => { await copyText(nfcClearUrl(), 'Clear URL'); };
refreshStatus();
</script>
"""


def _page(title: str, body: str, accent: str = "#2bd9c3") -> str:
    return """<!doctype html>
<html lang="en">
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title}</title>
<style>
  body {{ font-family:-apple-system,system-ui,sans-serif; margin:0; background:#111; color:#eee; }}
  .wrap {{ max-width:560px; margin:0 auto; padding:24px 18px; }}
  .badge {{ display:inline-block; padding:6px 10px; border-radius:999px; background:{accent}; color:#111; font-weight:700; font-size:13px; margin-bottom:14px; }}
  h1 {{ margin:0 0 8px; font-size:28px; line-height:1.15; }}
  p {{ margin:0 0 10px; color:#bbb; font-size:16px; line-height:1.4; }}
  .card {{ background:#1b1b1b; border-radius:14px; padding:16px; margin-top:14px; }}
  .label {{ color:#888; font-size:12px; text-transform:uppercase; letter-spacing:.06em; margin-bottom:4px; }}
  .value {{ font-size:18px; color:#eee; word-break:break-word; }}
  .row {{ margin-top:10px; }}
  a {{ color:#8fd7ff; }}
</style>
<div class="wrap">
  <div class="badge">WiiMart Vinyl</div>
  {body}
</div>
""".format(title=html.escape(title), accent=accent, body=body)


SETTINGS_HTML = """<!doctype html>
<html lang="en">
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>WiiMart Settings</title>
<style>
  body { font-family:-apple-system,system-ui,sans-serif; margin:0; background:#111; color:#eee; }
  .wrap { max-width:720px; margin:0 auto; padding:20px 16px 40px; }
  h1 { font-size:24px; margin:0 0 8px; }
  p { color:#bbb; line-height:1.4; }
  a { color:#8fd7ff; }
  .group { background:#1b1b1b; border-radius:14px; padding:14px; margin:14px 0; }
  h2 { font-size:16px; margin:0 0 10px; color:#2bd9c3; }
  label { display:block; margin:10px 0 4px; font-size:13px; color:#bbb; }
  label.reveal { display:flex; align-items:center; gap:8px; margin-top:14px; }
  label.reveal input { width:auto; }
  input, select { width:100%; box-sizing:border-box; font-size:16px; padding:10px; border-radius:8px; border:1px solid #444; background:#111; color:#eee; }
  button { font-size:16px; padding:10px 16px; border-radius:8px; border:0; background:#2bd9c3; color:#111; font-weight:700; margin-top:12px; }
  .hint { color:#888; font-size:12px; margin-top:4px; }
  #msg { margin:10px 0; color:#8fe3a2; white-space:pre-wrap; }
  #msg.error { color:#ff9b9b; }
</style>
<div class="wrap">
  <h1>Settings</h1>
  <p><a href="/">← Back to Now Spinning</a></p>
  <div id="msg"></div>
  <form id="settings">
    <label class="reveal"><input type="checkbox" id="reveal"> Reveal secrets</label>
    <div class="group">
      <h2>WiiM / TidByt</h2>
      <label>WIIM_HOST</label><input name="WIIM_HOST">
      <label>TIDBYT_DEVICE_ID</label><input name="TIDBYT_DEVICE_ID">
      <label>TIDBYT_API_TOKEN</label><input name="TIDBYT_API_TOKEN" type="password" data-secret="1" autocomplete="new-password"><div class="hint">Leave blank to keep current value.</div>
      <label>TIDBYT_INSTALLATION_ID</label><input name="TIDBYT_INSTALLATION_ID">
      <label>POLL_SECONDS</label><input name="POLL_SECONDS" inputmode="decimal">
    </div>
    <div class="group">
      <h2>Clock</h2>
      <label>CLOCK_STYLE</label>
      <select name="CLOCK_STYLE"><option value="basic">basic</option><option value="flip">flip</option><option value="nixie">nixie</option></select>
      <div class="hint">Clock style applies immediately. Other changes need a wiimart restart.</div>
    </div>
    <div class="group">
      <h2>Discogs / Vinyl</h2>
      <label>DISCOGS_TOKEN</label><input name="DISCOGS_TOKEN" type="password" data-secret="1" autocomplete="new-password"><div class="hint">Leave blank to keep current value.</div>
      <label>DISCOGS_USERNAME</label><input name="DISCOGS_USERNAME">
      <label>VINYL_BIND</label><input name="VINYL_BIND">
      <label>VINYL_PORT</label><input name="VINYL_PORT" inputmode="numeric">
      <label>VINYL_TOKEN</label><input name="VINYL_TOKEN" type="password" data-secret="1" autocomplete="new-password"><div class="hint">Leave blank to keep current value.</div>
    </div>
    <button type="submit">Save Settings</button>
  </form>
</div>
<script>
const token = new URLSearchParams(location.search).get('t') || '';
const form = document.getElementById('settings');
const msg = document.getElementById('msg');
function api(path) {
  const u = new URL(path, location.origin);
  if (token) u.searchParams.set('t', token);
  return u.pathname + u.search;
}
function setMessage(text, isError) {
  msg.textContent = text;
  msg.className = isError ? 'error' : '';
}
const reveal = document.getElementById('reveal');
reveal.addEventListener('change', () => {
  for (const input of form.querySelectorAll('[data-secret]')) {
    input.type = reveal.checked ? 'text' : 'password';
  }
});
async function load() {
  const r = await fetch(api('/api/settings'));
  if (!r.ok) { setMessage('Could not load settings: HTTP ' + r.status, true); return; }
  const data = await r.json();
  for (const name of Object.keys(data)) {
    const input = form.elements[name];
    if (input) input.value = data[name] == null ? '' : String(data[name]);
  }
}
form.addEventListener('submit', async (e) => {
  e.preventDefault();
  const values = {};
  for (const name of ['WIIM_HOST','TIDBYT_DEVICE_ID','TIDBYT_API_TOKEN','TIDBYT_INSTALLATION_ID','POLL_SECONDS','CLOCK_STYLE','DISCOGS_TOKEN','DISCOGS_USERNAME','VINYL_BIND','VINYL_PORT','VINYL_TOKEN']) {
    values[name] = form.elements[name].value.trim();
  }
  const r = await fetch(api('/api/settings'), {method:'POST', headers:{'Content-Type':'application/json','X-Vinyl-Token':token}, body:JSON.stringify(values)});
  const data = await r.json().catch(() => ({}));
  if (!r.ok) { setMessage(data.error || ('Save failed: HTTP ' + r.status), true); return; }
  const lines = [data.message || 'Saved to .env.'];
  for (const warning of (data.warnings || [])) lines.push('Warning: ' + warning);
  setMessage(lines.join('\\n'), false);
});
load();
</script>
"""

def _token_href(path: str, token: str | None) -> str:
    if not token:
        return path
    return f"{path}?t={html.escape(quote(token, safe=''), quote=True)}"


def _index_html(token: str | None, discogs_configured: bool = True) -> str:
    page = INDEX_HTML.replace('href="/settings"', f'href="{_token_href("/settings", token)}"')
    if not discogs_configured:
        page = page.replace(
            '<button id="search">Search</button>',
            '<button id="search" disabled>Search</button>',
        ).replace(
            '<div id="status">Loading...</div>',
            '<div id="status">Discogs not configured — open Settings to add a token.</div>',
        )
    return page


def _settings_html(token: str | None) -> str:
    return SETTINGS_HTML.replace('href="/"', f'href="{_token_href("/", token)}"')


class VinylWebServer:
    def __init__(
        self,
        vinyl: VinylOverride,
        discogs: DiscogsClient | None,
        bind: str = "127.0.0.1",
        port: int = 0,
        token: str | None = None,
        on_change=None,
        settings_store: EnvSettingsStore | None = None,
        on_clock_style=None,
    ) -> None:
        self.vinyl = vinyl
        self.discogs = discogs
        self.bind = bind
        self._token = token or None
        self._on_change = on_change
        self.settings_store = settings_store
        self._on_clock_style = on_clock_style
        self._server = ThreadingHTTPServer((bind, port), self._make_handler())
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)

    @property
    def port(self) -> int:
        return int(self._server.server_address[1])

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        self._server.shutdown()
        self._server.server_close()
        self._thread.join(timeout=2)

    def _authorized(self, handler: BaseHTTPRequestHandler, query: dict[str, list[str]]) -> bool:
        if not self._token:
            return True
        header = handler.headers.get("X-Vinyl-Token")
        if header == self._token:
            return True
        supplied = (query.get("t") or [None])[0]
        return supplied == self._token

    def _make_handler(self):
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, format: str, *args) -> None:  # noqa: A003
                return

            def _send_json(self, status: int, payload: dict) -> None:
                data = json.dumps(payload).encode("utf-8")
                self.send_response(status)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def _send_html(self, status: int, html: str) -> None:
                data = html.encode("utf-8")
                self.send_response(status)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def _read_json(self) -> dict:
                length = int(self.headers.get("Content-Length") or "0")
                if length <= 0:
                    return {}
                raw = self.rfile.read(length)
                try:
                    payload = json.loads(raw.decode("utf-8"))
                except (UnicodeDecodeError, json.JSONDecodeError):
                    return {}
                return payload if isinstance(payload, dict) else {}

            def _release_id(self, query: dict[str, list[str]], body: dict) -> int | None:
                value = body.get("release_id")
                if value is None:
                    value = (query.get("release_id") or [None])[0]
                try:
                    return int(value)
                except (TypeError, ValueError):
                    return None

            def _handle_play(self, query: dict[str, list[str]], body: dict) -> None:
                if not outer._authorized(self, query):
                    self._send_json(HTTPStatus.FORBIDDEN, {"error": "forbidden"})
                    return
                release_id = self._release_id(query, body)
                if release_id is None:
                    self._send_json(HTTPStatus.BAD_REQUEST, {"error": "release_id required"})
                    return
                if outer.discogs is None:
                    self._send_json(HTTPStatus.SERVICE_UNAVAILABLE, {"error": "discogs not configured"})
                    return
                try:
                    track = outer.discogs.get_release(release_id)
                except DiscogsError as exc:
                    self._send_json(HTTPStatus.BAD_GATEWAY, {"error": str(exc)})
                    return
                outer.vinyl.set(track)
                if outer._on_change:
                    try:
                        outer._on_change()
                    except Exception:
                        pass
                payload = {"ok": True, "release_id": release_id, "title": track.title, "artist": track.artist, "album": track.album}
                if self.command == "GET":
                    body = f"""
  <h1>Now Playing</h1>
  <p>This record was sent to the TidByt.</p>
  <div class=\"card\">
    <div class=\"row\"><div class=\"label\">Artist</div><div class=\"value\">{html.escape(track.artist or '')}</div></div>
    <div class=\"row\"><div class=\"label\">Album</div><div class=\"value\">{html.escape(track.album or track.title or '')}</div></div>
    <div class=\"row\"><div class=\"label\">Discogs Release ID</div><div class=\"value\">{html.escape(str(release_id))}</div></div>
  </div>
"""
                    self._send_html(HTTPStatus.OK, _page("Now Playing", body))
                    return
                self._send_json(HTTPStatus.OK, payload)

            def _settings_payload(self) -> dict:
                current = outer.settings_store.read()
                payload: dict[str, object] = {}
                for key in KNOWN_KEYS:
                    if key in SECRET_KEYS:
                        payload[key] = ""
                        payload[f"{key}_set"] = bool(current.get(key))
                    else:
                        payload[key] = current.get(key, "")
                return payload

            def _validate_settings(self, body: dict) -> tuple[dict[str, str] | None, str | None, bool]:
                values = {key: str(body.get(key, "") or "").strip() for key in KNOWN_KEYS}
                current = outer.settings_store.read()
                for key in SECRET_KEYS:
                    if not values[key]:
                        values[key] = current.get(key, "")
                if not values["TIDBYT_DEVICE_ID"]:
                    return None, "TIDBYT_DEVICE_ID is required", False
                if not values["TIDBYT_API_TOKEN"]:
                    return None, "TIDBYT_API_TOKEN is required", False
                try:
                    poll = float(values["POLL_SECONDS"] or "2")
                except ValueError:
                    return None, "POLL_SECONDS must be a number", False
                if not math.isfinite(poll) or not 2.0 <= poll <= 86400.0:
                    return None, "POLL_SECONDS must be between 2 and 86400", False
                if values["CLOCK_STYLE"] not in {"basic", "flip", "nixie"}:
                    return None, "CLOCK_STYLE must be basic, flip, or nixie", False
                raw_port = values["VINYL_PORT"]
                if raw_port:
                    try:
                        port = int(raw_port)
                    except ValueError:
                        return None, "VINYL_PORT must be a number", False
                    if not 1 <= port <= 65535:
                        return None, "VINYL_PORT must be between 1 and 65535", False
                return values, None, values["CLOCK_STYLE"] != current.get("CLOCK_STYLE", "")

            def _handle_settings_get(self, query: dict[str, list[str]]) -> None:
                if not outer._authorized(self, query):
                    self._send_json(HTTPStatus.FORBIDDEN, {"error": "forbidden"})
                    return
                if outer.settings_store is None:
                    self._send_json(HTTPStatus.SERVICE_UNAVAILABLE, {"error": "settings not configured"})
                    return
                self._send_html(
                    HTTPStatus.OK, _settings_html((query.get("t") or [None])[0])
                )

            def _handle_settings_api_get(self, query: dict[str, list[str]]) -> None:
                if not outer._authorized(self, query):
                    self._send_json(HTTPStatus.FORBIDDEN, {"error": "forbidden"})
                    return
                if outer.settings_store is None:
                    self._send_json(HTTPStatus.SERVICE_UNAVAILABLE, {"error": "settings not configured"})
                    return
                self._send_json(HTTPStatus.OK, self._settings_payload())

            def _handle_settings_api_post(self, query: dict[str, list[str]], body: dict) -> None:
                if not outer._authorized(self, query):
                    self._send_json(HTTPStatus.FORBIDDEN, {"error": "forbidden"})
                    return
                if outer.settings_store is None:
                    self._send_json(HTTPStatus.SERVICE_UNAVAILABLE, {"error": "settings not configured"})
                    return
                values, error, clock_changed = self._validate_settings(body)
                if error or values is None:
                    self._send_json(HTTPStatus.BAD_REQUEST, {"error": error or "invalid settings"})
                    return

                current = outer.settings_store.read()
                warnings: list[str] = []
                changes: dict[str, object] = {}
                for key in KNOWN_KEYS:
                    if values[key] == current.get(key, ""):
                        continue
                    if key in SECRET_KEYS:
                        changes[key] = {"changed": True}
                    else:
                        changes[key] = {"from": current.get(key, ""), "to": values[key]}
                if (
                    values["TIDBYT_INSTALLATION_ID"]
                    != (current.get("TIDBYT_INSTALLATION_ID") or DEFAULT_INSTALLATION_ID)
                ):
                    warnings.append(
                        "TIDBYT_INSTALLATION_ID changed; keep wiimart unless the new ID is valid."
                    )

                outer.settings_store.update(values)
                clock_applied = False
                if clock_changed:
                    if outer._on_clock_style:
                        try:
                            applied = outer._on_clock_style(values["CLOCK_STYLE"])
                            clock_applied = True if applied is None else bool(applied)
                        except Exception as exc:
                            warnings.append(
                                "CLOCK_STYLE saved but could not be applied live: "
                                + type(exc).__name__
                            )
                    else:
                        warnings.append("CLOCK_STYLE saved but live refresh is unavailable")

                non_clock_changed = any(key != "CLOCK_STYLE" for key in changes)
                if clock_changed and clock_applied and not non_clock_changed:
                    message = "Clock style applied immediately."
                else:
                    message = "Saved to .env — restart wiimart to apply."
                restart_required = bool(non_clock_changed or (clock_changed and not clock_applied))
                self._send_json(
                    HTTPStatus.OK,
                    {
                        "ok": True,
                        "restart_required": restart_required,
                        "clock_applied": clock_applied,
                        "message": message,
                        "warnings": warnings,
                        "path": str(outer.settings_store.path),
                        "changes": changes,
                    },
                )

            def _handle_clear(self, query: dict[str, list[str]]) -> None:
                if not outer._authorized(self, query):
                    self._send_json(HTTPStatus.FORBIDDEN, {"error": "forbidden"})
                    return
                outer.vinyl.clear()
                if outer._on_change:
                    try:
                        outer._on_change()
                    except Exception:
                        pass
                if self.command == "GET":
                    body = """
  <h1>Cleared</h1>
  <p>Vinyl selection cleared. The TidByt will return to normal WiiM/clock behavior.</p>
"""
                    self._send_html(HTTPStatus.OK, _page("Cleared", body, accent="#8fd7ff"))
                    return
                self._send_json(HTTPStatus.OK, {"ok": True})

            def do_GET(self) -> None:  # noqa: N802
                parsed = urlparse(self.path)
                query = parse_qs(parsed.query)
                if parsed.path == "/":
                    if not outer._authorized(self, query):
                        self._send_json(HTTPStatus.FORBIDDEN, {"error": "forbidden"})
                        return
                    self._send_html(
                        HTTPStatus.OK,
                        _index_html(
                            (query.get("t") or [None])[0],
                            discogs_configured=outer.discogs is not None,
                        ),
                    )
                    return
                if parsed.path == "/settings":
                    self._handle_settings_get(query)
                    return
                if parsed.path == "/api/settings":
                    self._handle_settings_api_get(query)
                    return
                if parsed.path == "/api/status":
                    if not outer._authorized(self, query):
                        self._send_json(HTTPStatus.FORBIDDEN, {"error": "forbidden"})
                        return
                    track = outer.vinyl.get()
                    self._send_json(
                        HTTPStatus.OK,
                        {
                            "active": track is not None,
                            "title": track.title if track else None,
                            "artist": track.artist if track else None,
                            "album": track.album if track else None,
                            "release_id": track.track_id if track else None,
                        },
                    )
                    return
                if parsed.path == "/api/search":
                    if not outer._authorized(self, query):
                        self._send_json(HTTPStatus.FORBIDDEN, {"error": "forbidden"})
                        return
                    if outer.discogs is None:
                        self._send_json(HTTPStatus.SERVICE_UNAVAILABLE, {"error": "discogs not configured"})
                        return
                    q = (query.get("q") or [""])[0]
                    try:
                        results = outer.discogs.search_collection(q)
                    except DiscogsError as exc:
                        self._send_json(HTTPStatus.BAD_GATEWAY, {"error": str(exc)})
                        return
                    self._send_json(HTTPStatus.OK, {"results": results})
                    return
                if parsed.path == "/play":
                    self._handle_play(query, {})
                    return
                if parsed.path == "/clear":
                    self._handle_clear(query)
                    return
                self._send_json(HTTPStatus.NOT_FOUND, {"error": "not found"})

            def do_POST(self) -> None:  # noqa: N802
                parsed = urlparse(self.path)
                query = parse_qs(parsed.query)
                body = self._read_json()
                if parsed.path == "/api/settings":
                    self._handle_settings_api_post(query, body)
                    return
                if parsed.path == "/api/play":
                    self._handle_play(query, body)
                    return
                if parsed.path == "/api/clear":
                    self._handle_clear(query)
                    return
                self._send_json(HTTPStatus.NOT_FOUND, {"error": "not found"})

        return Handler
