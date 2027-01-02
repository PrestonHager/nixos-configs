#!/usr/bin/env python3
"""LAN/VPN-only one-step user onboarding GUI for Hager Homelab.

Runs on 127.0.0.1:8095 behind Caddy (caddyLib.lanOnly). Requires Keycloak OIDC
login (PKCE S256) as a member of the `admin` group. Provisions Keycloak users,
sends execute-actions invite emails (or one-time temporary passwords), assigns
groups, and immediately syncs Coolify user + project-scoped RBAC grants.

Stdlib only; no passwords or secrets are logged or persisted by this app.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import mimetypes
import os
import pathlib
import re
import secrets
import shutil
import smtplib
import ssl
import string
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from email.message import EmailMessage
from http import HTTPStatus
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import server_gen

APP_DIR = pathlib.Path(__file__).resolve().parent
LISTEN_HOST = os.environ.get("ONBOARD_HOST", "127.0.0.1")
LISTEN_PORT = int(os.environ.get("ONBOARD_PORT", "8095"))
PUBLIC_URL = os.environ.get("ONBOARD_PUBLIC_URL", "https://onboard.prestonhager.com").rstrip("/")
KC_URL = os.environ.get("KEYCLOAK_URL", "https://keycloak.prestonhager.com").rstrip("/")
KC_REALM = os.environ.get("KEYCLOAK_REALM", "homelab")
KC_CONFIG_ENV = os.environ.get("KEYCLOAK_CONFIG_ENV", "/run/secrets/keycloak-config-env")
OIDC_ENV = os.environ.get("ONBOARD_OIDC_ENV", "/var/lib/homelab-onboard/oidc.env")
OIDC_CLIENT_ID = os.environ.get("ONBOARD_CLIENT_ID", "onboard")
REQUIRED_GROUP = os.environ.get("ONBOARD_REQUIRED_GROUP", "admin")
DATA_DIR = pathlib.Path(os.environ.get("ONBOARD_DATA_DIR", "/var/lib/homelab-onboard"))
PRESETS_FILE = DATA_DIR / "presets.json"
PODMAN_BIN = os.environ.get("PODMAN_BIN", "podman")
WG_API_URL = os.environ.get("WG_PORTAL_URL", "https://wg.prestonhager.com").rstrip("/")
WG_CONFIG_PATH = os.environ.get("WG_PORTAL_CONFIG", "/run/wg-portal/config.yaml")
WG_INTERFACE = os.environ.get("WG_INTERFACE", "wg0")
SMTP_ENV_FILE = os.environ.get("SMTP_ENV_FILE", "/run/secrets/nextcloud-environment")
SMTP_HOST = os.environ.get("SMTP_HOST", "smtp.mail.me.com")
SMTP_PORT = int(os.environ.get("SMTP_PORT", "587"))
SMTP_USER = os.environ.get("SMTP_USER", "prestonhager@icloud.com")
SMTP_FROM = os.environ.get("SMTP_FROM", "WireGuard Portal <admin@prestonhager.com>")
HOMEPAGE_ASSETS_DIR = pathlib.Path(os.environ.get("HOMEPAGE_ASSETS_DIR", ""))
SEVENZIP_BIN = os.environ.get("SEVENZIP_BIN", "7zz")
GPG_BIN = os.environ.get("GPG_BIN", "gpg")
GUIDE_URL = os.environ.get("HOMELAB_GUIDE_URL", "https://homelab.prestonhager.com/guide")
ACCOUNT_URL = f"{KC_URL}/realms/{KC_REALM}/account"
WG_URL = os.environ.get("WG_PORTAL_URL", "https://wg.prestonhager.com")
COOLIFY_URL = os.environ.get("COOLIFY_URL", "https://coolify.prestonhager.com")

COOKIE_NAME = "onboard_session"
SESSION_TTL = 8 * 3600
PENDING_TTL = 600
USERNAME_RE = re.compile(r"^[a-z][a-z0-9-]{0,31}$")
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
UUID_RE = re.compile(r"^[A-Za-z0-9_-]{8,64}$")
VALID_COOLIFY_LEVELS = {"read", "read:sensitive", "deploy", "write", "delete", "root"}

RESERVED_USERNAMES = {
    "root", "admin", "phadmin", "administrator", "daemon", "bin", "sys",
    "nobody", "nogroup", "sshd", "nginx", "caddy", "apache", "www-data",
    "postgres", "postgresql", "redis", "valkey", "mariadb", "mysql",
    "docker", "podman", "wheel", "users", "sudo", "nixbld", "messagebus",
    "systemd", "grafana", "prometheus", "loki", "keycloak", "coolify",
    "nextcloud", "mediawiki", "jellyfin", "synapse", "matrix", "vaultwarden",
    "technitium", "wireguard", "wg-portal", "homebridge", "pterodactyl",
    "sso-regression", "tmp-admin", "git", "mail", "postmaster",
}

DEFAULT_PRESETS = [
    {
        "id": "software-dev",
        "name": "Software Dev",
        "description": "Coolify full access to Animal Search only.",
        "groups": [],
        "coolifyMode": "member",
        "coolifyProjectNames": ["Animal Search"],
        "coolifyLevel": "root",
    },
    {
        "id": "missions",
        "name": "Missions",
        "description": "Coolify full access to Missions only.",
        "groups": [],
        "coolifyMode": "member",
        "coolifyProjectNames": ["Missions"],
        "coolifyLevel": "root",
    },
    {
        "id": "standard-member",
        "name": "Standard Member",
        "description": "Jellyfin and Nextcloud access (no server or admin access).",
        "groups": ["jellyfin_user", "nextcloud_admin"],
        "coolifyMode": "none",
        "coolifyProjectNames": [],
        "coolifyLevel": "read",
    },
]

_pending_auth: dict[str, dict] = {}
_pending_lock = threading.Lock()


def read_env_key(path: str, key: str) -> str:
    with open(path, "r", encoding="utf-8") as fh:
        for line in fh:
            if line.startswith(f"{key}="):
                val = line.split("=", 1)[1].strip()
                if val:
                    return val
    raise RuntimeError(f"Key {key} missing in {path}")


def log_info(msg: str) -> None:
    print(f"[onboard] {msg}", file=sys.stderr, flush=True)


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


def generate_temp_password(length: int = 20) -> str:
    alphabet = string.ascii_letters + string.digits + "!@#$%^&*-_=+"
    while True:
        pw = "".join(secrets.choice(alphabet) for _ in range(length))
        if (
            any(c.islower() for c in pw)
            and any(c.isupper() for c in pw)
            and any(c.isdigit() for c in pw)
            and any(c in "!@#$%^&*-_=+" for c in pw)
        ):
            return pw


def http_json(url: str, method: str = "GET", headers: dict | None = None, body: bytes | None = None, timeout: int = 15):
    req = urllib.request.Request(url, data=body, method=method, headers=headers or {})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read()
            if not raw:
                return resp.status, None, dict(resp.headers)
            return resp.status, json.loads(raw.decode("utf-8")), dict(resp.headers)
    except urllib.error.HTTPError as exc:
        err_body = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"HTTP {exc.code} {method} {url.split('?')[0]}: {err_body[:300]}") from exc


def kc_service_token() -> str:
    secret = read_env_key(KC_CONFIG_ENV, "KEYCLOAK_CONFIG_CLIENT_SECRET")
    data = urllib.parse.urlencode({
        "grant_type": "client_credentials",
        "client_id": "homelab-config",
        "client_secret": secret,
    }).encode("utf-8")
    _, res, _ = http_json(
        f"{KC_URL}/realms/{KC_REALM}/protocol/openid-connect/token",
        method="POST",
        headers={"Content-Type": "application/x-www-form-urlencoded"},
        body=data,
    )
    if not res or "access_token" not in res:
        raise RuntimeError("Keycloak service token missing")
    return res["access_token"]


def kc_admin(method: str, path: str, payload=None):
    token = kc_service_token()
    headers = {"Authorization": f"Bearer {token}", "Accept": "application/json"}
    body = None
    if payload is not None:
        headers["Content-Type"] = "application/json"
        body = json.dumps(payload).encode("utf-8")
    return http_json(f"{KC_URL}/admin/realms/{KC_REALM}{path}", method=method, headers=headers, body=body)


def kc_list_groups() -> list[dict]:
    _, groups, _ = kc_admin("GET", "/groups?briefRepresentation=true&max=500")
    return sorted(groups or [], key=lambda g: g.get("name", ""))


def kc_list_users() -> list[dict]:
    _, users, _ = kc_admin("GET", "/users?max=500")
    out = []
    token = kc_service_token()
    headers = {"Authorization": f"Bearer {token}", "Accept": "application/json"}
    for u in sorted(users or [], key=lambda x: x.get("username", "")):
        uid = u.get("id", "")
        if not uid:
            continue
        _, gs, _ = http_json(f"{KC_URL}/admin/realms/{KC_REALM}/users/{uid}/groups?briefRepresentation=true", headers=headers)
        out.append({
            "id": uid,
            "username": u.get("username", ""),
            "firstName": u.get("firstName", ""),
            "lastName": u.get("lastName", ""),
            "email": u.get("email", ""),
            "emailVerified": bool(u.get("emailVerified")),
            "enabled": bool(u.get("enabled")),
            "requiredActions": u.get("requiredActions") or [],
            "groups": sorted(g.get("name", "") for g in (gs or [])),
        })
    return out


def kc_find_user_by_id(uid: str) -> dict:
    if not UUID_RE.match(uid):
        raise ValueError("Invalid user ID")
    _, u, _ = kc_admin("GET", f"/users/{uid}")
    if not u:
        raise ValueError("User not found")
    return u


def kc_set_user_groups(uid: str, desired_group_names: list[str]) -> tuple[list[str], list[str]]:
    all_groups = {g["name"]: g["id"] for g in kc_list_groups()}
    unknown = [name for name in desired_group_names if name not in all_groups]
    if unknown:
        raise ValueError(f"Unknown Keycloak group(s): {', '.join(unknown)}")
    _, current, _ = kc_admin("GET", f"/users/{uid}/groups?briefRepresentation=true")
    current_names = {g["name"] for g in (current or [])}
    desired_set = set(desired_group_names)
    added = []
    removed = []
    for name in sorted(desired_set - current_names):
        kc_admin("PUT", f"/users/{uid}/groups/{all_groups[name]}")
        added.append(name)
    for name in sorted(current_names - desired_set):
        kc_admin("DELETE", f"/users/{uid}/groups/{all_groups[name]}")
        removed.append(name)
    return added, removed


def coolify_db_json(sql: str):
    proc = subprocess.run(
        [PODMAN_BIN, "exec", "coolify-db", "psql", "-U", "coolify", "-d", "coolify", "-t", "-A", "-c", sql],
        capture_output=True,
        text=True,
        timeout=15,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"coolify-db query failed: {proc.stderr.strip()[:200]}")
    out = proc.stdout.strip()
    return json.loads(out) if out else []


def get_coolify_state() -> dict:
    teams = coolify_db_json("SELECT COALESCE(json_agg(t ORDER BY id), '[]'::json) FROM (SELECT id, name, personal_team FROM teams) t;")
    projects = coolify_db_json("SELECT COALESCE(json_agg(p ORDER BY id), '[]'::json) FROM (SELECT id, uuid, name, team_id FROM projects) p;")
    memberships = coolify_db_json("""
        SELECT COALESCE(json_agg(m ORDER BY team_id, email), '[]'::json)
        FROM (
          SELECT tu.team_id, u.id AS user_id, u.name, lower(u.email) AS email, tu.role, tu.access
          FROM team_user tu
          JOIN users u ON u.id = tu.user_id
        ) m;
    """)
    return {"teams": teams, "projects": projects, "memberships": memberships}


COOLIFY_SYNC_PHP = r'''
use App\Models\Project;
use App\Models\Team;
use App\Models\User;
use Illuminate\Support\Facades\DB;
use Illuminate\Support\Facades\Hash;
use Illuminate\Support\Str;

$raw = getenv('ONBOARD_COOLIFY_PAYLOAD');
if (! $raw) {
    throw new RuntimeException('Missing ONBOARD_COOLIFY_PAYLOAD');
}
$p = json_decode(base64_decode($raw, true), true, flags: JSON_THROW_ON_ERROR);
$email = strtolower(trim((string) ($p['email'] ?? '')));
$name = trim((string) ($p['name'] ?? '')) ?: $email;
$mode = (string) ($p['mode'] ?? 'none'); // none | admin | member
$projectUuids = array_values(array_unique(array_filter($p['projectUuids'] ?? [], 'is_string')));
$level = (string) ($p['level'] ?? 'read');
$validLevels = ['read', 'read:sensitive', 'deploy', 'write', 'delete', 'root'];
if (! filter_var($email, FILTER_VALIDATE_EMAIL)) {
    throw new RuntimeException('Invalid email');
}
if (! in_array($mode, ['none', 'admin', 'member'], true)) {
    throw new RuntimeException('Invalid mode');
}
if (! in_array($level, $validLevels, true)) {
    throw new RuntimeException('Invalid access level');
}

$team = Team::findOrFail(0);
$user = User::whereRaw('lower(email) = ?', [$email])->first();
if ($user && (int) $user->id === 0) {
    echo json_encode(['status' => 'skipped_owner', 'email' => $email]);
    return;
}

if ($mode === 'none') {
    if ($user) {
        $team->members()->detach($user->id);
        echo json_encode(['status' => 'removed', 'email' => $email]);
    } else {
        echo json_encode(['status' => 'none', 'email' => $email]);
    }
    return;
}

$validProjectUuids = Project::where('team_id', 0)->whereIn('uuid', $projectUuids)->pluck('uuid')->all();
$accessJson = null;
if ($mode === 'member') {
    $grants = [];
    foreach ($validProjectUuids as $pu) {
        $grants[] = ['scope' => 'project', 'uuid' => $pu, 'levels' => [$level]];
    }
    $accessJson = json_encode($grants);
}

DB::transaction(function () use ($team, &$user, $email, $name, $mode, $accessJson) {
    if (! $user) {
        $user = User::withoutEvents(fn () => User::create([
            'name' => $name,
            'email' => $email,
            'password' => Hash::make(Str::random(64)),
        ]));
        $team->members()->attach($user->id, ['role' => $mode, 'access' => $accessJson]);
    } else {
        $member = $team->members()->where('users.id', $user->id)->first();
        if (! $member) {
            $team->members()->attach($user->id, ['role' => $mode, 'access' => $accessJson]);
        } else {
            $team->members()->updateExistingPivot($user->id, ['role' => $mode, 'access' => $accessJson]);
        }
    }
});

echo json_encode([
    'status' => 'updated',
    'email' => $email,
    'role' => $mode,
    'projectUuids' => $mode === 'member' ? $validProjectUuids : [],
    'level' => $mode === 'member' ? $level : 'root',
]);
'''


def sync_coolify_user(email: str, name: str, mode: str, project_uuids: list[str], level: str) -> dict:
    if mode not in ("none", "admin", "member"):
        raise ValueError("Invalid Coolify access mode")
    if level not in VALID_COOLIFY_LEVELS:
        raise ValueError("Invalid Coolify access level")
    clean_uuids = [u for u in project_uuids if isinstance(u, str) and UUID_RE.match(u)]
    payload_b64 = base64.b64encode(json.dumps({
        "email": email.strip().lower(),
        "name": name.strip() or email.strip(),
        "mode": mode,
        "projectUuids": clean_uuids,
        "level": level,
    }).encode("utf-8")).decode("ascii")

    runner = f"""
require '/var/www/html/vendor/autoload.php';
$app = require '/var/www/html/bootstrap/app.php';
$app->make(Illuminate\\Contracts\\Console\\Kernel::class)->bootstrap();
try {{
{COOLIFY_SYNC_PHP}
}} catch (Throwable $e) {{
    fwrite(STDERR, $e->getMessage() . PHP_EOL);
    exit(1);
}}
"""
    proc = subprocess.run(
        [PODMAN_BIN, "exec", "-e", f"ONBOARD_COOLIFY_PAYLOAD={payload_b64}", "coolify", "php", "-r", runner],
        capture_output=True,
        text=True,
        timeout=30,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"Coolify sync failed: {proc.stderr.strip()[:300] or proc.stdout.strip()[:300]}")
    return json.loads(proc.stdout.strip().splitlines()[-1])


def load_presets() -> list[dict]:
    if not PRESETS_FILE.exists():
        return DEFAULT_PRESETS
    try:
        data = json.loads(PRESETS_FILE.read_text(encoding="utf-8"))
        if isinstance(data, list):
            return data
    except Exception as exc:
        log_info(f"failed to read presets.json: {exc}")
    return DEFAULT_PRESETS


def save_presets(presets: list[dict]) -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    tmp = PRESETS_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(presets, indent=2) + "\n", encoding="utf-8")
    os.chmod(tmp, 0o600)
    tmp.replace(PRESETS_FILE)


def sanitize_group_list(groups: list) -> list[str]:
    return sorted({str(g).strip() for g in groups if str(g).strip()})


# --- WireGuard Portal (LAN-only, wg.prestonhager.com) ---

def wg_b64url(s: str) -> str:
    """wg-portal's custom URL-safe base64 variant (+ -> ., / -> _, = -> -)."""
    return (
        base64.b64encode(s.encode("utf-8"))
        .decode("ascii")
        .replace("+", ".")
        .replace("/", "_")
        .replace("=", "-")
    )


def _wg_read_admin_creds() -> tuple[str, str]:
    txt = pathlib.Path(WG_CONFIG_PATH).read_text(encoding="utf-8")
    mu = re.search(r"^\s*admin_user:\s*(.+)$", txt, re.M)
    mp = re.search(r"^\s*admin_password:\s*(.+)$", txt, re.M)
    if not mu or not mp:
        raise RuntimeError(f"admin_user/admin_password missing in {WG_CONFIG_PATH}")
    return mu.group(1).strip().strip('"').strip("'"), mp.group(1).strip().strip('"').strip("'")


def _wg_login() -> str:
    user, pw = _wg_read_admin_creds()
    req = urllib.request.Request(
        f"{WG_API_URL}/api/v0/auth/login",
        data=json.dumps({"username": user, "password": pw}).encode("utf-8"),
        method="POST",
        headers={"Content-Type": "application/json", "Accept": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=15) as resp:
        set_cookie = resp.headers.get("Set-Cookie") or ""
        if "wgPortalSession=" not in set_cookie:
            raise RuntimeError("wg-portal login returned no session cookie")
        return set_cookie.split(";", 1)[0]


def _wg_api(cookie: str, method: str, path: str, payload=None):
    headers = {"Cookie": cookie, "Accept": "application/json"}
    body = None
    if payload is not None:
        headers["Content-Type"] = "application/json"
        body = json.dumps(payload).encode("utf-8")
    _, data, _ = http_json(f"{WG_API_URL}{path}", method=method, headers=headers, body=body)
    return data


def wg_user_peer_counts() -> dict[str, int]:
    try:
        cookie = _wg_login()
        users = _wg_api(cookie, "GET", "/api/v0/user/all") or []
        return {str(u.get("Identifier", "")): int(u.get("PeerCount") or 0) for u in users}
    except Exception as exc:
        log_info(f"wg-portal peer count lookup failed: {exc}")
        return {}


def wg_create_peer_and_config(username: str, email: str, first_name: str, last_name: str, peer_name: str, is_admin: bool) -> dict:
    cookie = _wg_login()
    users = _wg_api(cookie, "GET", "/api/v0/user/all") or []
    exists = any(u.get("Identifier") == username for u in users)
    if not exists:
        _wg_api(cookie, "POST", "/api/v0/user/new", {
            "Identifier": username,
            "Email": email,
            "Firstname": first_name,
            "Lastname": last_name,
            # wg-portal v2.4 NewDomainUser ignores AuthSources on /user/new and
            # requires a strong password; Keycloak SSO attaches `oauth` on first login.
            "Password": generate_temp_password(32),
            "IsAdmin": bool(is_admin),
            "Disabled": False,
        })

    iface_enc = wg_b64url(WG_INTERFACE)
    prepared = _wg_api(cookie, "GET", f"/api/v0/peer/iface/{iface_enc}/prepare")
    if not prepared or not prepared.get("Identifier"):
        raise RuntimeError("wg-portal prepare peer returned invalid payload")

    safe_peer_name = re.sub(r"[^A-Za-z0-9._-]+", "-", peer_name).strip("-")[:48] or f"{username}-laptop"
    prepared["DisplayName"] = safe_peer_name
    prepared["UserIdentifier"] = username
    prepared["Disabled"] = False
    prepared["Notes"] = "Provisioned via homelab-onboard"

    created = _wg_api(cookie, "POST", f"/api/v0/peer/iface/{iface_enc}/new", prepared)
    peer_id = (created or {}).get("Identifier") or prepared["Identifier"]
    addresses = (created or {}).get("Addresses") or prepared.get("Addresses") or []
    config_txt = _wg_api(cookie, "GET", f"/api/v0/peer/config/{wg_b64url(peer_id)}")
    if not isinstance(config_txt, str) or "[Interface]" not in config_txt:
        raise RuntimeError("wg-portal returned invalid WireGuard config")

    return {
        "peerId": peer_id,
        "peerName": safe_peer_name,
        "addresses": addresses,
        "config": config_txt,
        "userCreated": not exists,
    }


def _encrypt_aes256_zip(conf_name: str, conf_bytes: bytes) -> tuple[str, bytes, str]:
    """Create an AES-256 encrypted ZIP using 7zz with passphrase on stdin (never argv)."""
    passphrase = generate_temp_password(20)
    tmpdir = pathlib.Path(tempfile.mkdtemp(prefix="onboard-zip-"))
    try:
        os.chmod(tmpdir, 0o700)
        conf_path = tmpdir / conf_name
        zip_path = tmpdir / f"{conf_name}.zip"
        conf_path.write_bytes(conf_bytes)
        os.chmod(conf_path, 0o600)
        proc = subprocess.run(
            [SEVENZIP_BIN, "a", "-tzip", "-mem=AES256", "-p", "-y", str(zip_path), str(conf_path)],
            input=f"{passphrase}\n{passphrase}\n",
            capture_output=True,
            text=True,
            timeout=30,
        )
        if proc.returncode != 0 or not zip_path.is_file():
            raise RuntimeError(f"7zz encryption failed: {(proc.stderr or proc.stdout).strip()[:200]}")
        return f"{conf_name}.zip", zip_path.read_bytes(), passphrase
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)


def _encrypt_pgp(conf_name: str, conf_bytes: bytes, pubkey_armored: str) -> tuple[str, bytes]:
    """Encrypt WireGuard config to the recipient's PGP public key."""
    if "BEGIN PGP PUBLIC KEY BLOCK" not in pubkey_armored:
        raise ValueError("Invalid PGP public key (expected ASCII-armored public key block).")
    tmpdir = pathlib.Path(tempfile.mkdtemp(prefix="onboard-gpg-"))
    try:
        os.chmod(tmpdir, 0o700)
        env = dict(os.environ, GNUPGHOME=str(tmpdir))
        imp = subprocess.run(
            [GPG_BIN, "--batch", "--yes", "--import"],
            input=pubkey_armored.encode("utf-8"),
            capture_output=True,
            env=env,
            timeout=20,
        )
        if imp.returncode != 0:
            raise ValueError(f"Failed to import PGP public key: {imp.stderr.decode('utf-8', 'replace')[:200]}")
        fpr_proc = subprocess.run(
            [GPG_BIN, "--batch", "--with-colons", "--list-keys"],
            capture_output=True,
            text=True,
            env=env,
            timeout=15,
        )
        fpr = None
        for line in fpr_proc.stdout.splitlines():
            if line.startswith("fpr:"):
                fpr = line.split(":")[9]
                break
        if not fpr:
            raise ValueError("No PGP key fingerprint found in provided public key.")
        enc = subprocess.run(
            [GPG_BIN, "--batch", "--yes", "--trust-model", "always", "--armor", "--recipient", fpr, "--encrypt"],
            input=conf_bytes,
            capture_output=True,
            env=env,
            timeout=20,
        )
        if enc.returncode != 0 or not enc.stdout:
            raise RuntimeError(f"PGP encryption failed: {enc.stderr.decode('utf-8', 'replace')[:200]}")
        return f"{conf_name}.asc", enc.stdout
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)


def encrypt_and_email_vpn_config(
    to_email: str,
    first_name: str,
    username: str,
    peer_name: str,
    config_txt: str,
    addresses: list[str],
    enc_mode: str = "aes256_zip",
    pgp_pubkey: str = "",
) -> dict:
    safe_file = re.sub(r"[^A-Za-z0-9._-]+", "-", peer_name).strip("-")[:48] or f"{username}-laptop"
    conf_name = f"{safe_file}.conf"
    conf_bytes = config_txt.encode("utf-8")
    zip_passphrase = None

    if enc_mode == "pgp":
        att_name, att_bytes = _encrypt_pgp(conf_name, conf_bytes, pgp_pubkey)
        maintype, subtype = "application", "pgp-encrypted"
        encryption_note = (
            f"The attached file ({att_name}) is end-to-end encrypted with your PGP public key.\n"
            f"Decrypt it locally with:\n  gpg --decrypt {att_name} > {conf_name}"
        )
    elif enc_mode == "aes256_zip":
        att_name, att_bytes, zip_passphrase = _encrypt_aes256_zip(conf_name, conf_bytes)
        maintype, subtype = "application", "zip"
        encryption_note = (
            f"The attached file ({att_name}) is encrypted with AES-256.\n"
            "The decryption passphrase is NOT in this email — your admin will send it separately\n"
            "over a private channel (Signal, phone, or Vaultwarden Send).\n\n"
            "To extract the config:\n"
            "  - Windows: 7-Zip\n"
            "  - macOS: Keka or The Unarchiver\n"
            f"  - Linux: 7z x {att_name}"
        )
    else:
        raise ValueError("Invalid VPN encryption mode")

    greeting = f"Hi {first_name}," if first_name else "Hi,"
    addr_str = ", ".join(addresses) if addresses else "assigned in config"
    body = (
        f"{greeting}\n\n"
        "Here are your encrypted WireGuard VPN credentials for Hager Homelab.\n\n"
        f"Username: {username}\n"
        f"Device / peer: {peer_name}\n"
        f"Tunnel address: {addr_str}\n\n"
        f"{encryption_note}\n\n"
        "After extracting the .conf file, import it into the WireGuard app and activate the tunnel.\n"
        "Step-by-step guide: " + GUIDE_URL + "\n\n"
        "Once connected to the VPN, you can manage your own devices at:\n"
        f"  {WG_URL}\n\n"
        "Security reminder: never share this file, its private key, or its QR code. "
        "Each device needs its own config.\n"
    )

    msg = EmailMessage()
    msg["From"] = SMTP_FROM
    msg["To"] = to_email
    msg["Subject"] = f"Hager Homelab — Encrypted WireGuard VPN config ({peer_name})"
    msg.set_content(body)
    msg.add_attachment(att_bytes, maintype=maintype, subtype=subtype, filename=att_name)

    smtp_password = read_env_key(SMTP_ENV_FILE, "SMTP_PASSWORD")
    ctx = ssl.create_default_context()
    with smtplib.SMTP(SMTP_HOST, SMTP_PORT, timeout=30) as smtp:
        smtp.ehlo()
        smtp.starttls(context=ctx)
        smtp.ehlo()
        smtp.login(SMTP_USER, smtp_password)
        smtp.send_message(msg)

    return {
        "encMode": enc_mode,
        "attachment": att_name,
        "zipPassphrase": zip_passphrase,
    }


def build_handoff_text(
    username: str,
    first_name: str,
    server_groups: list[str],
    coolify_mode: str,
    coolify_projects: list[str],
    used_email: bool,
    used_temp_pw: bool,
    vpn_info: dict | None = None,
) -> str:
    greeting = f"Hi {first_name}," if first_name else "Hi,"
    lines = [
        greeting,
        "",
        "Your Hager Homelab account is ready!",
        "",
        f"Username: {username}",
        f"Account portal: {ACCOUNT_URL}",
        f"Member guide: {GUIDE_URL}",
        "",
        "First steps:",
    ]
    if used_email:
        lines.append("1. Open the invite email from Homelab to set your password and authenticator app (TOTP).")
    elif used_temp_pw:
        lines.append("1. Sign in at the account portal with the temporary password (sent separately) and set a new password + authenticator app (TOTP).")
    if used_email and used_temp_pw:
        lines.append("   (A temporary password was also created and will be sent separately.)")
    lines.extend([
        f"2. Note: Admin portals, Keycloak, Coolify, and the VPN portal ({WG_URL}) are only reachable from the home network or WireGuard VPN.",
    ])
    if vpn_info:
        if vpn_info.get("encMode") == "pgp":
            lines.append(f"   I emailed your PGP-encrypted WireGuard config ({vpn_info.get('peerName')}). Decrypt it with your PGP key and import it into WireGuard.")
        else:
            lines.append(f"   I emailed your AES-256 encrypted WireGuard config ({vpn_info.get('peerName')}). I'll send the decryption passphrase separately.")
    else:
        lines.append(f"   If you're outside the LAN, ask me for your first WireGuard config (suggested peer name: {username}-laptop).")
    if coolify_mode == "admin":
        lines.append(f"3. Coolify access: Admin on {COOLIFY_URL} (over VPN/LAN).")
    elif coolify_mode == "member" and coolify_projects:
        lines.append(f"3. Coolify access: {', '.join(coolify_projects)} on {COOLIFY_URL} (over VPN/LAN).")
    if server_groups:
        lines.extend([
            "",
            f"Server SSH groups: {', '.join(server_groups)}",
            "Once connected to VPN, run:",
            "  opkssh login",
            f"  ssh {username}@<server>",
        ])
    return "\n".join(lines)


class OnboardHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt: str, *args) -> None:
        # Suppress default access logs to avoid noisy polling or URL leakage.
        return

    def _send_headers(self, status: int, content_type: str, length: int, extra: list[tuple[str, str]] | None = None) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(length))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "strict-origin-when-cross-origin")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; "
            "img-src 'self' data:; base-uri 'none'; form-action 'self'; frame-ancestors 'none'",
        )
        for k, v in (extra or []):
            self.send_header(k, v)
        self.end_headers()

    def _send_json(self, status: int, obj, extra: list[tuple[str, str]] | None = None) -> None:
        raw = json.dumps(obj).encode("utf-8")
        self._send_headers(status, "application/json; charset=utf-8", len(raw), extra)
        self.wfile.write(raw)

    def _redirect(self, location: str, extra: list[tuple[str, str]] | None = None) -> None:
        self.send_response(HTTPStatus.FOUND)
        self.send_header("Location", location)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", "0")
        for k, v in (extra or []):
            self.send_header(k, v)
        self.end_headers()

    def _read_json(self) -> dict:
        length = int(self.headers.get("Content-Length") or "0")
        if length <= 0 or length > 262144:
            raise ValueError("Invalid request body size")
        raw = self.rfile.read(length)
        data = json.loads(raw.decode("utf-8"))
        if not isinstance(data, dict):
            raise ValueError("JSON object expected")
        return data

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

    def _require_auth(self, check_csrf: bool = False) -> dict | None:
        sess = self._session()
        if not sess:
            self._send_json(401, {"error": "Authentication required", "loginUrl": "/auth/login"})
            return None
        if check_csrf:
            sent = self.headers.get("X-CSRF-Token", "")
            if not sent or not hmac.compare_digest(sent, sess.get("csrf", "")):
                self._send_json(403, {"error": "Invalid CSRF token"})
                return None
        return sess

    def _serve_static(self, filename: str) -> None:
        path = APP_DIR / filename
        if not path.is_file():
            self._send_json(404, {"error": "Not found"})
            return
        data = path.read_bytes()
        ctype = mimetypes.guess_type(filename)[0] or "application/octet-stream"
        if ctype.startswith("text/") or ctype == "application/javascript":
            ctype += "; charset=utf-8"
        self._send_headers(200, ctype, len(data))
        self.wfile.write(data)

    def do_GET(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        qs = urllib.parse.parse_qs(parsed.query)

        if path == "/healthz":
            self._send_json(200, {"ok": True})
            return

        if path == "/auth/login":
            state = b64url(secrets.token_bytes(24))
            nonce = b64url(secrets.token_bytes(24))
            verifier = b64url(secrets.token_bytes(32))
            challenge = b64url(hashlib.sha256(verifier.encode("ascii")).digest())
            now = time.time()
            with _pending_lock:
                expired = [k for k, v in _pending_auth.items() if v["exp"] < now]
                for k in expired:
                    _pending_auth.pop(k, None)
                _pending_auth[state] = {"verifier": verifier, "nonce": nonce, "exp": now + PENDING_TTL}
            params = urllib.parse.urlencode({
                "client_id": OIDC_CLIENT_ID,
                "redirect_uri": f"{PUBLIC_URL}/auth/callback",
                "response_type": "code",
                "scope": "openid profile email groups",
                "state": state,
                "nonce": nonce,
                "code_challenge": challenge,
                "code_challenge_method": "S256",
            })
            self._redirect(f"{KC_URL}/realms/{KC_REALM}/protocol/openid-connect/auth?{params}")
            return

        if path == "/auth/callback":
            state = (qs.get("state") or [""])[0]
            code = (qs.get("code") or [""])[0]
            with _pending_lock:
                pending = _pending_auth.pop(state, None)
            if not pending or pending["exp"] < time.time() or not code:
                self._send_headers(400, "text/plain; charset=utf-8", len(b"Invalid or expired login state"))
                self.wfile.write(b"Invalid or expired login state")
                return
            try:
                client_secret = read_env_key(OIDC_ENV, "OIDC_CLIENT_SECRET")
                token_data = urllib.parse.urlencode({
                    "grant_type": "authorization_code",
                    "client_id": OIDC_CLIENT_ID,
                    "client_secret": client_secret,
                    "code": code,
                    "redirect_uri": f"{PUBLIC_URL}/auth/callback",
                    "code_verifier": pending["verifier"],
                }).encode("utf-8")
                _, tok, _ = http_json(
                    f"{KC_URL}/realms/{KC_REALM}/protocol/openid-connect/token",
                    method="POST",
                    headers={"Content-Type": "application/x-www-form-urlencoded"},
                    body=token_data,
                )
                access_token = tok["access_token"]
                _, ui, _ = http_json(
                    f"{KC_URL}/realms/{KC_REALM}/protocol/openid-connect/userinfo",
                    headers={"Authorization": f"Bearer {access_token}"},
                )
            except Exception as exc:
                log_info(f"OIDC callback error: {exc}")
                self._send_headers(502, "text/plain; charset=utf-8", len(b"OIDC login failed"))
                self.wfile.write(b"OIDC login failed")
                return

            groups = ui.get("groups") or []
            if REQUIRED_GROUP not in groups:
                log_info(f"Denied login for {ui.get('preferred_username', '?')}: missing {REQUIRED_GROUP}")
                body = f"Access denied: your account must be in the Keycloak '{REQUIRED_GROUP}' group.".encode("utf-8")
                self._send_headers(403, "text/plain; charset=utf-8", len(body))
                self.wfile.write(body)
                return

            session_secret = read_env_key(OIDC_ENV, "SESSION_SECRET")
            sess = {
                "sub": ui.get("preferred_username", ""),
                "name": ui.get("name") or ui.get("preferred_username", ""),
                "email": ui.get("email", ""),
                "csrf": b64url(secrets.token_bytes(24)),
                "exp": int(time.time() + SESSION_TTL),
            }
            cookie_val = sign_session(sess, session_secret)
            cookie_hdr = f"{COOKIE_NAME}={cookie_val}; Path=/; HttpOnly; Secure; SameSite=Lax; Max-Age={SESSION_TTL}"
            log_info(f"Admin login: {sess['sub']}")
            self._redirect("/", [("Set-Cookie", cookie_hdr)])
            return

        if path in ("/style.css", "/app.js"):
            self._serve_static(path.lstrip("/"))
            return

        # Expiring LAN/VPN-only bundle downloads for live-ISO bootstrap.sh and host files.
        # Caddy enforces lanOnly on the entire vhost; tokens are 192-bit random and expire.
        m_dl = re.match(r"^/dl/([A-Za-z0-9_-]{24,64})/(.+)$", path)
        if m_dl:
            token, rel = m_dl.group(1), m_dl.group(2)
            bundle = server_gen.load_bundle(DATA_DIR, token)
            if not bundle:
                body = b"Bundle not found or expired.\n"
                self._send_headers(404, "text/plain; charset=utf-8", len(body))
                self.wfile.write(body)
                return
            if rel == "host-files.tar.gz":
                raw = server_gen.build_tarball(bundle)
                fname = f"{bundle['hostname']}-config.tar.gz"
                self._send_headers(
                    200,
                    "application/gzip",
                    len(raw),
                    [
                        ("Content-Disposition", f'attachment; filename="{fname}"'),
                        ("Cache-Control", "no-store"),
                    ],
                )
                self.wfile.write(raw)
                return
            if rel in bundle["files"]:
                raw = bundle["files"][rel].encode("utf-8")
                ctype = "text/x-shellscript; charset=utf-8" if rel.endswith(".sh") else "text/plain; charset=utf-8"
                headers = [("Cache-Control", "no-store")]
                if rel != "bootstrap.sh":
                    headers.append(("Content-Disposition", f'inline; filename="{pathlib.Path(rel).name}"'))
                self._send_headers(200, ctype, len(raw), headers)
                self.wfile.write(raw)
                return
            body = b"File not found in bundle.\n"
            self._send_headers(404, "text/plain; charset=utf-8", len(body))
            self.wfile.write(body)
            return

        if path in ("/assets/favicon.svg", "/assets/favicon-32.png", "/assets/apple-touch-icon.png") and str(HOMEPAGE_ASSETS_DIR):
            asset = HOMEPAGE_ASSETS_DIR / pathlib.Path(path).name
            if asset.is_file():
                data = asset.read_bytes()
                ctype = "image/svg+xml" if asset.suffix == ".svg" else "image/png"
                self._send_headers(200, ctype, len(data), [("Cache-Control", "public, max-age=3600")])
                self.wfile.write(data)
                return

        sess = self._session()
        if path == "/":
            if not sess:
                self._redirect("/auth/login")
                return
            self._serve_static("index.html")
            return

        if path == "/api/state":
            if not self._require_auth():
                return
            try:
                groups = kc_list_groups()
                users = kc_list_users()
                peer_counts = wg_user_peer_counts()
                for u in users:
                    u["vpnPeers"] = peer_counts.get(u["username"], 0)
                coolify = get_coolify_state()
                presets = load_presets()
                self._send_json(200, {
                    "me": {"username": sess["sub"], "name": sess["name"], "email": sess["email"]},
                    "csrf": sess["csrf"],
                    "urls": {
                        "guide": GUIDE_URL,
                        "account": ACCOUNT_URL,
                        "keycloakAdmin": f"{KC_URL}/admin/master/console/#/{KC_REALM}/users",
                        "wgPortal": WG_URL,
                        "coolify": COOLIFY_URL,
                    },
                    "groups": groups,
                    "users": users,
                    "coolify": coolify,
                    "presets": presets,
                    "serverProvisioning": {
                        "presets": server_gen.PRESETS,
                        "knownHosts": server_gen.KNOWN_HOSTS,
                        "plannedServers": server_gen.PLANNED_SERVERS,
                        "bundles": server_gen.list_active_bundles(DATA_DIR),
                    },
                })
            except Exception as exc:
                log_info(f"state error: {exc}")
                self._send_json(500, {"error": str(exc)})
            return

        self._send_json(404, {"error": "Not found"})

    def do_POST(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path

        if path == "/auth/logout":
            cookie_hdr = f"{COOKIE_NAME}=; Path=/; HttpOnly; Secure; SameSite=Lax; Max-Age=0"
            logout_url = (
                f"{KC_URL}/realms/{KC_REALM}/protocol/openid-connect/logout?"
                + urllib.parse.urlencode({"client_id": OIDC_CLIENT_ID, "post_logout_redirect_uri": f"{PUBLIC_URL}/"})
            )
            self._send_json(200, {"logoutUrl": logout_url}, [("Set-Cookie", cookie_hdr)])
            return

        sess = self._require_auth(check_csrf=True)
        if not sess:
            return

        try:
            data = self._read_json()
        except Exception as exc:
            self._send_json(400, {"error": str(exc)})
            return

        if path == "/api/users":
            self._handle_create_user(sess, data)
            return

        m = re.match(r"^/api/users/([A-Za-z0-9_-]+)/access$", path)
        if m:
            self._handle_update_access(sess, m.group(1), data)
            return

        m = re.match(r"^/api/users/([A-Za-z0-9_-]+)/resend-invite$", path)
        if m:
            self._handle_resend_invite(sess, m.group(1))
            return

        m = re.match(r"^/api/users/([A-Za-z0-9_-]+)/enabled$", path)
        if m:
            self._handle_set_enabled(sess, m.group(1), data)
            return

        m = re.match(r"^/api/users/([A-Za-z0-9_-]+)/vpn$", path)
        if m:
            self._handle_provision_vpn(sess, m.group(1), data)
            return

        if path == "/api/presets":
            self._handle_save_preset(sess, data)
            return

        if path == "/api/servers/generate":
            try:
                bundle = server_gen.generate_bundle(data, DATA_DIR, PUBLIC_URL, sess["sub"])
                log_info(f"Server bundle generated by {sess['sub']}: {bundle['spec']['hostname']} ({bundle['spec']['ip']})")
                self._send_json(200, bundle)
            except ValueError as exc:
                self._send_json(400, {"error": str(exc)})
            except Exception as exc:
                log_info(f"server generate error: {exc}")
                self._send_json(500, {"error": str(exc)})
            return

        m_rev = re.match(r"^/api/servers/bundles/([A-Za-z0-9_-]{24,64})/revoke$", path)
        if m_rev:
            ok = server_gen.revoke_bundle(DATA_DIR, m_rev.group(1))
            if not ok:
                self._send_json(404, {"error": "Bundle not found"})
                return
            log_info(f"Server bundle revoked by {sess['sub']}: {m_rev.group(1)[:8]}...")
            self._send_json(200, {"ok": True})
            return

        m = re.match(r"^/api/presets/([a-z0-9-]+)$", path)
        if m and data.get("delete") is True:
            self._handle_delete_preset(sess, m.group(1))
            return

        self._send_json(404, {"error": "Not found"})

    def _handle_create_user(self, sess: dict, data: dict) -> None:
        username = str(data.get("username") or "").strip().lower()
        first_name = str(data.get("firstName") or "").strip()
        last_name = str(data.get("lastName") or "").strip()
        email = str(data.get("email") or "").strip().lower()
        send_invite = bool(data.get("sendInvite", True))
        gen_temp_pw = bool(data.get("generateTempPassword", False))
        create_vpn = bool(data.get("createVpn", False))
        vpn_peer_name = str(data.get("vpnPeerName") or f"{username}-laptop").strip()
        vpn_enc_mode = str(data.get("vpnEncryption") or "aes256_zip").strip()
        vpn_pgp_key = str(data.get("vpnPgpKey") or "").strip()
        raw_groups = data.get("groups") or []
        coolify_mode = str(data.get("coolifyMode") or "none")
        coolify_uuids = data.get("coolifyProjectUuids") or []
        coolify_level = str(data.get("coolifyLevel") or "root")

        if not USERNAME_RE.match(username):
            self._send_json(400, {"error": "Username must be lowercase letters, digits, or '-', starting with a letter (max 32 chars)."})
            return
        if username in RESERVED_USERNAMES:
            self._send_json(400, {"error": f"Username '{username}' is reserved for a local system account."})
            return
        if not EMAIL_RE.match(email):
            self._send_json(400, {"error": "Please enter a valid email address."})
            return
        if coolify_mode not in ("none", "admin", "member"):
            self._send_json(400, {"error": "Invalid Coolify access mode."})
            return
        if coolify_mode == "member" and coolify_level not in VALID_COOLIFY_LEVELS:
            self._send_json(400, {"error": "Invalid Coolify access level."})
            return
        if not send_invite and not gen_temp_pw:
            self._send_json(400, {"error": "Choose invite email, temporary password, or both."})
            return
        if create_vpn and vpn_enc_mode not in ("aes256_zip", "pgp"):
            self._send_json(400, {"error": "Invalid VPN encryption mode."})
            return
        if create_vpn and vpn_enc_mode == "pgp" and "BEGIN PGP PUBLIC KEY BLOCK" not in vpn_pgp_key:
            self._send_json(400, {"error": "Paste a valid ASCII-armored PGP public key or choose AES-256 encrypted ZIP."})
            return

        desired_groups = set(sanitize_group_list(raw_groups))
        desired_groups.discard("coolify_admin")
        desired_groups.discard("coolify_member")
        if coolify_mode == "admin":
            desired_groups.add("coolify_admin")
        elif coolify_mode == "member":
            desired_groups.add("coolify_member")

        steps: list[dict] = []
        temp_password = None
        try:
            required_actions = ["CONFIGURE_TOTP"]
            if send_invite and not gen_temp_pw:
                required_actions.insert(0, "UPDATE_PASSWORD")

            user_payload = {
                "username": username,
                "firstName": first_name,
                "lastName": last_name,
                "email": email,
                "emailVerified": True,
                "enabled": True,
                "realmRoles": [f"default-roles-{KC_REALM}"],
                "requiredActions": required_actions,
            }
            _, _, resp_headers = kc_admin("POST", "/users", user_payload)
            location = resp_headers.get("Location") or resp_headers.get("location") or ""
            uid = location.rstrip("/").split("/")[-1]
            if not UUID_RE.match(uid):
                _, found = kc_admin("GET", f"/users?username={urllib.parse.quote(username)}&exact=true")[:2]
                uid = (found or [{}])[0].get("id", "")
            if not uid:
                raise RuntimeError("Could not determine created Keycloak user ID")
            steps.append({"label": "Keycloak account created", "ok": True, "detail": f"{username} ({email})"})

            if gen_temp_pw:
                temp_password = generate_temp_password()
                kc_admin("PUT", f"/users/{uid}/reset-password", {
                    "type": "password",
                    "value": temp_password,
                    "temporary": True,
                })
                steps.append({"label": "Temporary password set", "ok": True, "detail": "Forced change + TOTP on first login"})

            added, _ = kc_set_user_groups(uid, sorted(desired_groups))
            steps.append({
                "label": "Keycloak groups assigned",
                "ok": True,
                "detail": ", ".join(added) if added else "none",
            })

            coolify_project_names = []
            if coolify_mode != "none":
                full_name = f"{first_name} {last_name}".strip() or username
                c_state = get_coolify_state()
                p_map = {p["uuid"]: p["name"] for p in c_state.get("projects", [])}
                coolify_project_names = [p_map[u] for u in coolify_uuids if u in p_map]
                c_res = sync_coolify_user(email, full_name, coolify_mode, coolify_uuids, coolify_level)
                detail = "Admin (all projects & server)" if coolify_mode == "admin" else (
                    f"Member ({coolify_level}): {', '.join(coolify_project_names) or 'no projects'}"
                )
                steps.append({"label": "Coolify access provisioned", "ok": True, "detail": f"{detail} [{c_res.get('status')}]"})

            invite_sent = False
            if send_invite:
                try:
                    kc_admin(
                        "PUT",
                        f"/users/{uid}/execute-actions-email?lifespan=86400",
                        ["UPDATE_PASSWORD", "CONFIGURE_TOTP"],
                    )
                    invite_sent = True
                    steps.append({"label": "Invite email sent", "ok": True, "detail": f"Sent to {email} (expires in 24 h)"})
                except Exception as exc:
                    steps.append({"label": "Invite email failed", "ok": False, "detail": str(exc)})

            vpn_result = None
            vpn_zip_passphrase = None
            if create_vpn:
                try:
                    peer = wg_create_peer_and_config(
                        username=username,
                        email=email,
                        first_name=first_name,
                        last_name=last_name,
                        peer_name=vpn_peer_name,
                        is_admin=("wg-admin" in desired_groups),
                    )
                    addr_desc = ", ".join(peer["addresses"]) or "wg0"
                    steps.append({"label": "WireGuard VPN peer created", "ok": True, "detail": f"{peer['peerName']} ({addr_desc})"})
                    mail_res = encrypt_and_email_vpn_config(
                        to_email=email,
                        first_name=first_name,
                        username=username,
                        peer_name=peer["peerName"],
                        config_txt=peer["config"],
                        addresses=peer["addresses"],
                        enc_mode=vpn_enc_mode,
                        pgp_pubkey=vpn_pgp_key,
                    )
                    vpn_zip_passphrase = mail_res.get("zipPassphrase")
                    vpn_result = {
                        "peerName": peer["peerName"],
                        "addresses": peer["addresses"],
                        "encMode": mail_res["encMode"],
                        "attachment": mail_res["attachment"],
                    }
                    enc_label = "PGP-encrypted" if vpn_enc_mode == "pgp" else "AES-256 ZIP-encrypted"
                    steps.append({"label": "Encrypted VPN config emailed", "ok": True, "detail": f"{enc_label} ({mail_res['attachment']}) sent to {email} via STARTTLS"})
                except Exception as exc:
                    steps.append({"label": "VPN provisioning/email failed", "ok": False, "detail": str(exc)})

            server_groups = [g for g in sorted(desired_groups) if g.startswith("srv-") or g.startswith("sudo-")]
            handoff = build_handoff_text(
                username=username,
                first_name=first_name,
                server_groups=server_groups,
                coolify_mode=coolify_mode,
                coolify_projects=coolify_project_names,
                used_email=invite_sent,
                used_temp_pw=bool(temp_password),
                vpn_info=vpn_result,
            )
            log_info(f"Created user {username} (groups={sorted(desired_groups)}, coolify={coolify_mode}, vpn={bool(vpn_result)}) by {sess['sub']}")
            self._send_json(201, {
                "ok": True,
                "userId": uid,
                "username": username,
                "email": email,
                "tempPassword": temp_password,
                "vpnZipPassphrase": vpn_zip_passphrase,
                "vpn": vpn_result,
                "suggestedWgPeer": vpn_peer_name if create_vpn else f"{username}-laptop",
                "steps": steps,
                "handoff": handoff,
            })
        except Exception as exc:
            log_info(f"create user {username} error: {exc}")
            self._send_json(500, {"error": str(exc), "steps": steps})

    def _handle_update_access(self, sess: dict, uid: str, data: dict) -> None:
        try:
            u = kc_find_user_by_id(uid)
            raw_groups = data.get("groups") or []
            coolify_mode = str(data.get("coolifyMode") or "none")
            coolify_uuids = data.get("coolifyProjectUuids") or []
            coolify_level = str(data.get("coolifyLevel") or "root")

            if coolify_mode not in ("none", "admin", "member"):
                self._send_json(400, {"error": "Invalid Coolify access mode."})
                return
            if coolify_mode == "member" and coolify_level not in VALID_COOLIFY_LEVELS:
                self._send_json(400, {"error": "Invalid Coolify access level."})
                return

            desired = set(sanitize_group_list(raw_groups))
            desired.discard("coolify_admin")
            desired.discard("coolify_member")
            if coolify_mode == "admin":
                desired.add("coolify_admin")
            elif coolify_mode == "member":
                desired.add("coolify_member")

            added, removed = kc_set_user_groups(uid, sorted(desired))
            coolify_res = None
            email = (u.get("email") or "").strip().lower()
            if email:
                full_name = f"{u.get('firstName', '')} {u.get('lastName', '')}".strip() or u.get("username", email)
                coolify_res = sync_coolify_user(email, full_name, coolify_mode, coolify_uuids, coolify_level)

            log_info(f"Updated access for {u.get('username')} (+{added} -{removed}, coolify={coolify_mode}) by {sess['sub']}")
            self._send_json(200, {"ok": True, "added": added, "removed": removed, "coolify": coolify_res})
        except Exception as exc:
            log_info(f"update access error: {exc}")
            self._send_json(500, {"error": str(exc)})

    def _handle_resend_invite(self, sess: dict, uid: str) -> None:
        try:
            u = kc_find_user_by_id(uid)
            email = u.get("email") or ""
            if not email:
                self._send_json(400, {"error": "User has no email address"})
                return
            kc_admin(
                "PUT",
                f"/users/{uid}/execute-actions-email?lifespan=86400",
                ["UPDATE_PASSWORD", "CONFIGURE_TOTP"],
            )
            log_info(f"Resent invite email to {u.get('username')} by {sess['sub']}")
            self._send_json(200, {"ok": True, "email": email})
        except Exception as exc:
            log_info(f"resend invite error: {exc}")
            self._send_json(500, {"error": str(exc)})

    def _handle_provision_vpn(self, sess: dict, uid: str, data: dict) -> None:
        try:
            u = kc_find_user_by_id(uid)
            username = u.get("username") or ""
            email = (u.get("email") or "").strip().lower()
            first_name = (u.get("firstName") or "").strip()
            last_name = (u.get("lastName") or "").strip()
            if not email:
                self._send_json(400, {"error": "User has no email address"})
                return
            peer_name = str(data.get("vpnPeerName") or f"{username}-laptop").strip()
            enc_mode = str(data.get("vpnEncryption") or "aes256_zip").strip()
            pgp_key = str(data.get("vpnPgpKey") or "").strip()
            if enc_mode not in ("aes256_zip", "pgp"):
                self._send_json(400, {"error": "Invalid encryption mode"})
                return
            if enc_mode == "pgp" and "BEGIN PGP PUBLIC KEY BLOCK" not in pgp_key:
                self._send_json(400, {"error": "Paste a valid ASCII-armored PGP public key."})
                return
            _, gs, _ = kc_admin("GET", f"/users/{uid}/groups?briefRepresentation=true")
            is_admin = any(g.get("name") == "wg-admin" for g in (gs or []))
            peer = wg_create_peer_and_config(username, email, first_name, last_name, peer_name, is_admin)
            mail_res = encrypt_and_email_vpn_config(
                to_email=email,
                first_name=first_name,
                username=username,
                peer_name=peer["peerName"],
                config_txt=peer["config"],
                addresses=peer["addresses"],
                enc_mode=enc_mode,
                pgp_pubkey=pgp_key,
            )
            log_info(f"Provisioned VPN peer {peer['peerName']} ({enc_mode}) for {username} by {sess['sub']}")
            self._send_json(201, {
                "ok": True,
                "username": username,
                "email": email,
                "peerName": peer["peerName"],
                "addresses": peer["addresses"],
                "encMode": mail_res["encMode"],
                "attachment": mail_res["attachment"],
                "zipPassphrase": mail_res.get("zipPassphrase"),
            })
        except Exception as exc:
            log_info(f"provision vpn error: {exc}")
            self._send_json(500, {"error": str(exc)})

    def _handle_set_enabled(self, sess: dict, uid: str, data: dict) -> None:
        try:
            u = kc_find_user_by_id(uid)
            enabled = bool(data.get("enabled"))
            if u.get("username") == sess.get("sub") and not enabled:
                self._send_json(400, {"error": "Refusing to disable your own account."})
                return
            u["enabled"] = enabled
            kc_admin("PUT", f"/users/{uid}", u)
            log_info(f"Set enabled={enabled} for {u.get('username')} by {sess['sub']}")
            self._send_json(200, {"ok": True, "enabled": enabled})
        except Exception as exc:
            log_info(f"set enabled error: {exc}")
            self._send_json(500, {"error": str(exc)})

    def _handle_save_preset(self, sess: dict, data: dict) -> None:
        name = str(data.get("name") or "").strip()
        if not name:
            self._send_json(400, {"error": "Preset name is required."})
            return
        existing_id = str(data.get("id") or "").strip()
        if existing_id and not re.match(r"^[a-z0-9-]+$", existing_id):
            self._send_json(400, {"error": "Invalid preset ID."})
            return
        pid = existing_id or re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:40]
        if not pid:
            self._send_json(400, {"error": "Invalid preset name."})
            return
        coolify_mode = str(data.get("coolifyMode") or "none")
        coolify_level = str(data.get("coolifyLevel") or "root")
        if coolify_mode not in ("none", "admin", "member"):
            self._send_json(400, {"error": "Invalid Coolify mode."})
            return
        if coolify_level not in VALID_COOLIFY_LEVELS:
            self._send_json(400, {"error": "Invalid Coolify level."})
            return
        preset = {
            "id": pid,
            "name": name,
            "description": str(data.get("description") or "").strip()[:200],
            "groups": sanitize_group_list(data.get("groups") or []),
            "coolifyMode": coolify_mode,
            "coolifyProjectNames": [str(x).strip() for x in (data.get("coolifyProjectNames") or []) if str(x).strip()],
            "coolifyLevel": coolify_level,
        }
        presets = load_presets()
        replaced = False
        for i, existing in enumerate(presets):
            if existing.get("id") == pid:
                presets[i] = preset
                replaced = True
                break
        if not replaced:
            presets.append(preset)
        save_presets(presets)
        action = "Updated" if replaced else "Saved"
        log_info(f"{action} preset '{name}' ({pid}) by {sess['sub']}")
        self._send_json(200, {"ok": True, "preset": preset, "presets": presets})

    def _handle_delete_preset(self, sess: dict, pid: str) -> None:
        presets = [p for p in load_presets() if p.get("id") != pid]
        save_presets(presets)
        log_info(f"Deleted preset '{pid}' by {sess['sub']}")
        self._send_json(200, {"ok": True, "presets": presets})


def main() -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    if not PRESETS_FILE.exists():
        save_presets(DEFAULT_PRESETS)
    httpd = ThreadingHTTPServer((LISTEN_HOST, LISTEN_PORT), OnboardHandler)
    log_info(f"Listening on http://{LISTEN_HOST}:{LISTEN_PORT} ({PUBLIC_URL})")
    httpd.serve_forever()


if __name__ == "__main__":
    main()
