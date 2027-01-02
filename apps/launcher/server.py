#!/usr/bin/env python3
"""Homelab App Launcher served at https://keycloak.prestonhager.com/ (LAN/VPN only).

Shows each signed-in user only the apps whose Keycloak groups they belong to.
Admins (group `admin`) also get a link to Keycloak Admin (/admin/) and
Member Onboarding. All other Keycloak paths (/realms/*, /admin/*, /resources/*)
continue to go directly to Keycloak.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import html
import json
import os
import pathlib
import secrets
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from http import HTTPStatus
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

LISTEN_HOST = os.environ.get("LAUNCHER_HOST", "127.0.0.1")
LISTEN_PORT = int(os.environ.get("LAUNCHER_PORT", "8097"))
PUBLIC_URL = os.environ.get("LAUNCHER_PUBLIC_URL", "https://keycloak.prestonhager.com").rstrip("/")
KC_URL = os.environ.get("KEYCLOAK_URL", "https://keycloak.prestonhager.com").rstrip("/")
KC_REALM = os.environ.get("KEYCLOAK_REALM", "homelab")
OIDC_ENV = os.environ.get("LAUNCHER_OIDC_ENV", "/var/lib/homelab-launcher/oidc.env")
OIDC_CLIENT_ID = os.environ.get("LAUNCHER_CLIENT_ID", "launcher")
HOMEPAGE_ASSETS_DIR = pathlib.Path(os.environ.get("HOMEPAGE_ASSETS_DIR", ""))

COOKIE_NAME = "homelab_launcher_session"
SESSION_TTL = 8 * 3600
PENDING_TTL = 600

# (id, name, description, url, category, groups_any, admin_groups)
# If groups_any is None, every signed-in user sees the app.
APPS = [
    {
        "id": "nextcloud",
        "name": "Nextcloud",
        "description": "Files, calendar, contacts, and shared storage.",
        "url": "https://cloud.prestonhager.com",
        "category": "apps",
        "groupsAny": ["nextcloud_admin"],
        "adminGroups": ["nextcloud_admin"],
    },
    {
        "id": "jellyfin",
        "name": "Jellyfin",
        "description": "Movies, TV shows, and media streaming.",
        "url": "https://jellyfin.prestonhager.com",
        "category": "apps",
        "groupsAny": ["jellyfin_user", "jellyfin_admin"],
        "adminGroups": ["jellyfin_admin"],
    },
    {
        "id": "matrix",
        "name": "Matrix",
        "description": "Private chat server (Synapse).",
        "url": "https://matrix.prestonhager.com",
        "category": "apps",
        "groupsAny": ["matrix_admin"],
        "adminGroups": ["matrix_admin"],
    },
    {
        "id": "coolify",
        "name": "Coolify",
        "description": "Build and deploy web apps on mars.",
        "url": "https://coolify.prestonhager.com",
        "category": "apps",
        "groupsAny": ["coolify_admin", "coolify_member"],
        "adminGroups": ["coolify_admin"],
    },
    {
        "id": "pterodactyl",
        "name": "Game Panel",
        "description": "Manage game servers (Hydrodactyl).",
        "url": "https://panel.prestonhager.com",
        "category": "apps",
        "groupsAny": ["pterodactyl_admin"],
        "adminGroups": ["pterodactyl_admin"],
    },
    {
        "id": "wg-portal",
        "name": "WireGuard VPN",
        "description": "Create and manage VPN configs for your devices.",
        "url": "https://wg.prestonhager.com",
        "category": "account",
        "groupsAny": None,
        "adminGroups": ["wg-admin"],
    },
    {
        "id": "account",
        "name": "My Account",
        "description": "Password, authenticator app (TOTP), and profile.",
        "url": f"{KC_URL}/realms/{KC_REALM}/account/",
        "category": "account",
        "groupsAny": None,
        "adminGroups": [],
    },
    {
        "id": "grafana",
        "name": "Grafana",
        "description": "Metrics, uptime probes, logs, and alerts.",
        "url": "https://grafana.prestonhager.com",
        "category": "admin",
        "groupsAny": ["grafana_admin"],
        "adminGroups": ["grafana_admin"],
    },
    {
        "id": "dashboard",
        "name": "Homelab Dashboard",
        "description": "Cluster status and assistant overview.",
        "url": "https://dash.prestonhager.com",
        "category": "admin",
        "groupsAny": ["dashboard_admin"],
        "adminGroups": ["dashboard_admin"],
    },
    {
        "id": "technitium",
        "name": "Technitium DNS",
        "description": "Authoritative LAN DNS, zones, and DoH/DoT.",
        "url": "https://dns.prestonhager.com",
        "category": "admin",
        "groupsAny": ["technitium_admin"],
        "adminGroups": ["technitium_admin"],
    },
    {
        "id": "homebridge",
        "name": "Homebridge",
        "description": "HomeKit bridge and smart-home accessories.",
        "url": "https://homebridge.prestonhager.com",
        "category": "admin",
        "groupsAny": ["homebridge_admin"],
        "adminGroups": ["homebridge_admin"],
    },
    {
        "id": "onboard",
        "name": "Member Onboarding",
        "description": "Add users, assign groups, send encrypted VPN configs.",
        "url": "https://onboard.prestonhager.com",
        "category": "admin",
        "groupsAny": ["admin"],
        "adminGroups": ["admin"],
    },
    {
        "id": "keycloak-admin",
        "name": "Keycloak Admin",
        "description": "Manage users, groups, clients, and realm settings.",
        "url": f"{KC_URL}/admin/",
        "category": "admin",
        "groupsAny": ["admin"],
        "adminGroups": ["admin"],
    },
]

_pending: dict[str, dict] = {}
_pending_lock = threading.Lock()


def read_env_key(path: str, key: str) -> str:
    with open(path, "r", encoding="utf-8") as fh:
        for line in fh:
            if line.startswith(f"{key}="):
                val = line.split("=", 1)[1].strip()
                if val:
                    return val
    raise RuntimeError(f"Key {key} missing in {path}")


def b64url(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def b64url_decode(s: str) -> bytes:
    pad = "=" * ((4 - len(s) % 4) % 4)
    return base64.urlsafe_b64decode(s + pad)


def sign_session(payload: dict, secret: str) -> str:
    body = b64url(json.dumps(payload, separators=(",", ":")).encode("utf-8"))
    sig = hmac.new(secret.encode("utf-8"), body.encode("ascii"), hashlib.sha256).digest()
    return f"{body}.{b64url(sig)}"


def verify_session(token: str, secret: str) -> dict | None:
    if not token or "." not in token:
        return None
    body, sig = token.split(".", 1)
    expected = b64url(hmac.new(secret.encode("utf-8"), body.encode("ascii"), hashlib.sha256).digest())
    if not hmac.compare_digest(sig, expected):
        return None
    try:
        data = json.loads(b64url_decode(body))
    except Exception:
        return None
    if not isinstance(data, dict) or data.get("exp", 0) < time.time():
        return None
    return data


def http_json(url: str, method: str = "GET", headers: dict | None = None, body: bytes | None = None) -> dict:
    req = urllib.request.Request(url, data=body, method=method, headers=headers or {})
    with urllib.request.urlopen(req, timeout=15) as resp:
        return json.loads(resp.read().decode("utf-8"))


CSS = """
:root {
  --bg: #0b1020;
  --surface: #121a2f;
  --surface-2: #18223d;
  --border: #253356;
  --text: #e8eefc;
  --muted: #98a6c7;
  --accent: #5da3ff;
  --ok: #34d399;
  --warn: #fbbf24;
  --radius: 14px;
}
* { box-sizing: border-box; }
html, body {
  margin: 0;
  padding: 0;
  background: radial-gradient(circle at top right, #162447 0%, var(--bg) 52%);
  min-height: 100vh;
  color: var(--text);
  font: 14px/1.5 system-ui, -apple-system, "Segoe UI", Roboto, sans-serif;
}
a { color: inherit; text-decoration: none; }
.wrap { max-width: 1080px; margin: 0 auto; padding: 0 22px; }
.topbar {
  border-bottom: 1px solid var(--border);
  background: rgba(11, 16, 32, 0.85);
  backdrop-filter: blur(8px);
}
.topbar-inner {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  height: 62px;
}
.brand { display: flex; align-items: center; gap: 10px; font-weight: 650; font-size: 16px; }
.brand img { width: 28px; height: 28px; display: block; }
.muted { color: var(--muted); }
.right { display: flex; align-items: center; gap: 12px; }
.btn {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 6px 12px;
  border-radius: 8px;
  border: 1px solid var(--border);
  background: var(--surface-2);
  color: var(--text);
  font: inherit;
  font-size: 13px;
  font-weight: 600;
  cursor: pointer;
}
.btn:hover { border-color: var(--accent); color: var(--accent); }
.hero { padding: 34px 0 10px; }
.hero h1 { margin: 0 0 6px; font-size: 28px; letter-spacing: -0.02em; }
.hero p { margin: 0; color: var(--muted); font-size: 15px; }
.group { margin-top: 28px; }
.group-title {
  font-size: 11px;
  text-transform: uppercase;
  letter-spacing: 0.09em;
  color: var(--accent);
  font-weight: 700;
  margin: 0 0 12px;
}
.grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(245px, 1fr));
  gap: 14px;
}
.card {
  display: flex;
  flex-direction: column;
  gap: 8px;
  min-width: 0;
  padding: 18px;
  border-radius: var(--radius);
  border: 1px solid var(--border);
  background: var(--surface);
  transition: transform 0.12s ease, border-color 0.12s ease, background 0.12s ease;
}
.card:hover {
  transform: translateY(-2px);
  border-color: var(--accent);
  background: var(--surface-2);
}
.card-head { display: flex; align-items: center; justify-content: space-between; gap: 8px; }
.card-title { font-size: 16px; font-weight: 650; }
.badge {
  font-size: 10px;
  font-weight: 700;
  text-transform: uppercase;
  letter-spacing: 0.06em;
  padding: 2px 7px;
  border-radius: 999px;
  border: 1px solid rgba(251, 191, 36, 0.45);
  color: var(--warn);
  background: rgba(251, 191, 36, 0.1);
}
.card-desc { color: var(--muted); font-size: 13px; flex: 1; }
.card-host {
  color: var(--accent);
  font-size: 12px;
  font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
  overflow-wrap: anywhere;
  word-break: break-word;
}
.footer {
  margin-top: 48px;
  padding: 20px 0 36px;
  border-top: 1px solid var(--border);
  display: flex;
  flex-wrap: wrap;
  justify-content: space-between;
  gap: 12px;
  color: var(--muted);
  font-size: 13px;
}
.footer a { color: var(--accent); }
.footer a:hover { text-decoration: underline; }
.empty {
  padding: 22px;
  border: 1px dashed var(--border);
  border-radius: var(--radius);
  color: var(--muted);
}
"""


def render_page(sess: dict) -> bytes:
    user_groups = set(sess.get("groups") or [])
    display_name = html.escape(sess.get("name") or sess.get("sub") or "Member")
    username = html.escape(sess.get("sub") or "")

    buckets: dict[str, list[dict]] = {"apps": [], "admin": [], "account": []}
    for app in APPS:
        req = app["groupsAny"]
        if req is None or user_groups.intersection(req):
            is_admin_role = bool(user_groups.intersection(app["adminGroups"]))
            buckets[app["category"]].append({**app, "isAdminRole": is_admin_role})

    def render_section(title: str, items: list[dict]) -> str:
        if not items:
            return ""
        cards = []
        for a in items:
            parsed = urllib.parse.urlparse(a["url"])
            clean_path = parsed.path.rstrip("/")
            host_label = parsed.netloc + (clean_path if clean_path else "")
            badge = '<span class="badge">Admin</span>' if a["isAdminRole"] else ""
            cards.append(
                f'<a class="card" href="{html.escape(a["url"])}">'
                f'<div class="card-head"><span class="card-title">{html.escape(a["name"])}</span>{badge}</div>'
                f'<div class="card-desc">{html.escape(a["description"])}</div>'
                f'<div class="card-host">{html.escape(host_label)}</div>'
                f'</a>'
            )
        return (
            f'<section class="group">'
            f'<h2 class="group-title">{html.escape(title)}</h2>'
            f'<div class="grid">{"".join(cards)}</div>'
            f'</section>'
        )

    sections = (
        render_section("Your Applications", buckets["apps"])
        + render_section("Administration", buckets["admin"])
        + render_section("Account & VPN", buckets["account"])
    )

    page = f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Apps · Hager Homelab</title>
  <link rel="icon" href="/launcher/favicon.svg" type="image/svg+xml">
  <link rel="icon" href="/launcher/favicon-32.png" sizes="32x32" type="image/png">
  <link rel="apple-touch-icon" href="/launcher/apple-touch-icon.png">
  <link rel="stylesheet" href="/launcher/style.css">
</head>
<body>
  <header class="topbar">
    <div class="wrap topbar-inner">
      <div class="brand">
        <img src="/launcher/favicon.svg" alt="">
        <span>Hager <span class="muted">Homelab</span></span>
      </div>
      <div class="right">
        <span class="muted">{username}</span>
        <form method="post" action="/launcher/logout">
          <button type="submit" class="btn">Sign out</button>
        </form>
      </div>
    </div>
  </header>
  <main class="wrap">
    <div class="hero">
      <h1>Welcome, {display_name}</h1>
      <p>Choose an application you have access to on the lab.</p>
    </div>
    {sections}
    <footer class="footer">
      <div>
        <a href="https://homelab.prestonhager.com/guide">Member guide</a>
        &nbsp;·&nbsp;
        <a href="https://serverdocs.prestonhager.com">Server docs</a>
      </div>
      <div>Hager Homelab · LAN / VPN only</div>
    </footer>
  </main>
</body>
</html>"""
    return page.encode("utf-8")


class LauncherHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt: str, *args) -> None:
        return

    def _send(self, status: int, content_type: str, data: bytes, extra: list[tuple[str, str]] | None = None) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "strict-origin-when-cross-origin")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'none'; style-src 'self'; img-src 'self'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'",
        )
        for k, v in (extra or []):
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(data)

    def _redirect(self, location: str, extra: list[tuple[str, str]] | None = None) -> None:
        self.send_response(HTTPStatus.FOUND)
        self.send_header("Location", location)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", "0")
        for k, v in (extra or []):
            self.send_header(k, v)
        self.end_headers()

    def _session(self) -> dict | None:
        raw = self.headers.get("Cookie", "")
        if not raw:
            return None
        cookie = SimpleCookie()
        cookie.load(raw)
        if COOKIE_NAME not in cookie:
            return None
        secret = read_env_key(OIDC_ENV, "SESSION_SECRET")
        return verify_session(cookie[COOKIE_NAME].value, secret)

    def do_GET(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        qs = urllib.parse.parse_qs(parsed.query)

        if path == "/launcher/healthz":
            self._send(200, "application/json; charset=utf-8", b'{"ok":true}')
            return

        if path == "/launcher/style.css":
            self._send(200, "text/css; charset=utf-8", CSS.encode("utf-8"))
            return

        if path in ("/launcher/favicon.svg", "/launcher/favicon-32.png", "/launcher/apple-touch-icon.png"):
            asset = HOMEPAGE_ASSETS_DIR / pathlib.Path(path).name
            if asset.is_file():
                ctype = "image/svg+xml" if asset.suffix == ".svg" else "image/png"
                self._send(200, ctype, asset.read_bytes(), [("Cache-Control", "public, max-age=3600")])
                return
            self._send(404, "text/plain; charset=utf-8", b"Not found")
            return

        if path == "/launcher/login":
            state = b64url(secrets.token_bytes(24))
            nonce = b64url(secrets.token_bytes(24))
            verifier = b64url(secrets.token_bytes(32))
            challenge = b64url(hashlib.sha256(verifier.encode("ascii")).digest())
            now = time.time()
            with _pending_lock:
                for k in [k for k, v in _pending.items() if v["exp"] < now]:
                    _pending.pop(k, None)
                _pending[state] = {"verifier": verifier, "nonce": nonce, "exp": now + PENDING_TTL}
            params = urllib.parse.urlencode({
                "client_id": OIDC_CLIENT_ID,
                "redirect_uri": f"{PUBLIC_URL}/launcher/callback",
                "response_type": "code",
                "scope": "openid profile email groups",
                "state": state,
                "nonce": nonce,
                "code_challenge": challenge,
                "code_challenge_method": "S256",
            })
            self._redirect(f"{KC_URL}/realms/{KC_REALM}/protocol/openid-connect/auth?{params}")
            return

        if path == "/launcher/callback":
            state = (qs.get("state") or [""])[0]
            code = (qs.get("code") or [""])[0]
            with _pending_lock:
                pending = _pending.pop(state, None)
            if not pending or pending["exp"] < time.time() or not code:
                self._send(400, "text/plain; charset=utf-8", b"Invalid or expired login state")
                return
            try:
                client_secret = read_env_key(OIDC_ENV, "OIDC_CLIENT_SECRET")
                token_data = urllib.parse.urlencode({
                    "grant_type": "authorization_code",
                    "client_id": OIDC_CLIENT_ID,
                    "client_secret": client_secret,
                    "code": code,
                    "redirect_uri": f"{PUBLIC_URL}/launcher/callback",
                    "code_verifier": pending["verifier"],
                }).encode("utf-8")
                tok = http_json(
                    f"{KC_URL}/realms/{KC_REALM}/protocol/openid-connect/token",
                    method="POST",
                    headers={"Content-Type": "application/x-www-form-urlencoded"},
                    body=token_data,
                )
                ui = http_json(
                    f"{KC_URL}/realms/{KC_REALM}/protocol/openid-connect/userinfo",
                    headers={"Authorization": f"Bearer {tok['access_token']}"},
                )
            except Exception as exc:
                print(f"[launcher] OIDC callback error: {exc}", file=sys.stderr, flush=True)
                self._send(502, "text/plain; charset=utf-8", b"Login failed")
                return

            session_secret = read_env_key(OIDC_ENV, "SESSION_SECRET")
            sess = {
                "sub": ui.get("preferred_username", ""),
                "name": ui.get("name") or ui.get("preferred_username", ""),
                "email": ui.get("email", ""),
                "groups": sorted(set(ui.get("groups") or [])),
                "exp": int(time.time() + SESSION_TTL),
            }
            cookie_val = sign_session(sess, session_secret)
            cookie_hdr = f"{COOKIE_NAME}={cookie_val}; Path=/; HttpOnly; Secure; SameSite=Lax; Max-Age={SESSION_TTL}"
            self._redirect("/", [("Set-Cookie", cookie_hdr)])
            return

        if path == "/":
            sess = self._session()
            if not sess:
                self._redirect("/launcher/login")
                return
            self._send(200, "text/html; charset=utf-8", render_page(sess))
            return

        self._send(404, "text/plain; charset=utf-8", b"Not found")

    def do_POST(self) -> None:
        if self.path == "/launcher/logout":
            cookie_hdr = f"{COOKIE_NAME}=; Path=/; HttpOnly; Secure; SameSite=Lax; Max-Age=0"
            logout_url = (
                f"{KC_URL}/realms/{KC_REALM}/protocol/openid-connect/logout?"
                + urllib.parse.urlencode({"client_id": OIDC_CLIENT_ID, "post_logout_redirect_uri": f"{PUBLIC_URL}/"})
            )
            self._redirect(logout_url, [("Set-Cookie", cookie_hdr)])
            return
        self._send(404, "text/plain; charset=utf-8", b"Not found")


def main() -> None:
    httpd = ThreadingHTTPServer((LISTEN_HOST, LISTEN_PORT), LauncherHandler)
    print(f"[launcher] Listening on http://{LISTEN_HOST}:{LISTEN_PORT} ({PUBLIC_URL})", file=sys.stderr, flush=True)
    httpd.serve_forever()


if __name__ == "__main__":
    main()
