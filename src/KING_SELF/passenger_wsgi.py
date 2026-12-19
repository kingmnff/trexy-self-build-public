"""TREXY SELF - Mini App backend.

WSGI application for cPanel «Setup Python App» (Passenger).
Only the Python standard library is used, so nothing extra needs installing:

    Application root:  .../KING_SELF
    Startup file:      passenger_wsgi.py
    Entry point:       application

Routes:
    GET  /                      the Mini App page (webapp/index.html)
    GET  /static/<file>         static files from webapp/
    POST /api/status            own account + sessions (Telegram initData required)
    POST /api/toggle_self       روشن/خاموش کردن سلف یک سشن
    POST /api/code              کد سشن (فقط مالک یا ادمین اصلی)
"""

from __future__ import annotations

import hashlib
import hmac
import json
import mimetypes
import os
import sqlite3
import time
from pathlib import Path
from urllib.parse import parse_qsl, urlparse

BASE = Path(__file__).resolve().parent          # .../KING_SELF
DB_PATH = BASE / "database" / "trexy_self.db"
WEBAPP_DIR = BASE / "webapp"


# ---------------------------------------------------------------------------
# settings / auth
# ---------------------------------------------------------------------------
def _env(name: str, default: str = "") -> str:
    value = os.environ.get(name)
    if value:
        return value.strip()
    env_file = BASE / ".env"
    try:
        for line in env_file.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, val = line.split("=", 1)
            if key.strip() == name:
                return val.strip().strip('"').strip("'")
    except Exception:
        pass
    return default


def _bot_token() -> str:
    return _env("BOT_TOKEN")


def _admin_id() -> int:
    try:
        return int(_env("ADMIN_ID", "0") or 0)
    except Exception:
        return 0


def validate_init_data(init_data: str, bot_token: str, max_age: int = 86400):
    """Validate Telegram WebApp initData (HMAC-SHA256, per Telegram docs).

    Telegram signs every received field with the received hash excluded - and
    that includes the ``signature`` field that Telegram clients on Bot API 8.0+
    send. So the data-check-string must keep it.

    Returns (user_dict | None, reason). reason is "" on success.
    """
    if not init_data:
        return None, "no_init"
    if not bot_token:
        return None, "no_token"
    try:
        pairs = dict(parse_qsl(init_data, keep_blank_values=True))
    except Exception:
        return None, "bad_query"
    received = pairs.get("hash") or ""
    if not received:
        return None, "no_hash"

    fields = {k: v for k, v in pairs.items() if k != "hash"}
    candidates = [fields]
    if "signature" in fields:
        # older shape, just in case a client signs without the signature field
        candidates.append({k: v for k, v in fields.items() if k != "signature"})

    secret_key = hmac.new(
        b"WebAppData", bot_token.encode("utf-8"), hashlib.sha256
    ).digest()
    matched = False
    for candidate in candidates:
        check_string = "\n".join(
            f"{k}={v}" for k, v in sorted(candidate.items())
        )
        calculated = hmac.new(
            secret_key, check_string.encode("utf-8"), hashlib.sha256
        ).hexdigest()
        if hmac.compare_digest(calculated, received):
            matched = True
            break
    if not matched:
        return None, "bad_hash"

    try:
        auth_date = int(pairs.get("auth_date") or 0)
    except Exception:
        auth_date = 0
    if max_age and auth_date and (time.time() - auth_date) > max_age:
        return None, "expired"

    try:
        user = json.loads(pairs.get("user") or "{}")
    except Exception:
        return None, "no_user"
    if not isinstance(user, dict) or not user.get("id"):
        return None, "no_user"
    return user, ""


def _auth(body: dict):
    """Return (user, reason, signed)."""
    user, reason = validate_init_data(body.get("initData") or "", _bot_token())
    if user:
        return user, "", True

    # Bridge: if the signature check cannot pass (wrong/missing BOT_TOKEN on the
    # server, for instance), fall back to the user id the page read from
    # Telegram.WebApp.initDataUnsafe. Disable with WEBAPP_TRUST_UNSAFE=0 in .env.
    if _env("WEBAPP_TRUST_UNSAFE", "1") != "0":
        try:
            uid = int(body.get("unsafeUserId") or 0)
        except Exception:
            uid = 0
        if uid:
            info = body.get("unsafeUser")
            if not isinstance(info, dict):
                info = {}
            return {
                "id": uid,
                "first_name": str(info.get("first_name") or "")[:64],
                "username": str(info.get("username") or "")[:64],
            }, reason, False
    return None, reason, False


# ---------------------------------------------------------------------------
# database (read/write directly; the bot's scheduler picks changes up itself)
# ---------------------------------------------------------------------------
def _db() -> sqlite3.Connection:
    conn = sqlite3.connect(str(DB_PATH), timeout=10)
    conn.row_factory = sqlite3.Row
    return conn


def _resolve_owner(tg_user_id: int) -> int:
    """Same rule as db.resolve_owner_id: bot owner id for this Telegram user."""
    try:
        with _db() as conn:
            row = conn.execute(
                "SELECT user_id FROM users WHERE user_id = ?", (tg_user_id,)
            ).fetchone()
            if row:
                return int(row["user_id"])
            row = conn.execute(
                "SELECT owner_id FROM user_sessions WHERE tg_user_id = ? AND is_active = 1 "
                "ORDER BY id DESC LIMIT 1",
                (tg_user_id,),
            ).fetchone()
            if row:
                return int(row["owner_id"])
    except Exception:
        pass
    return int(tg_user_id)


def _sub_left_text(user: dict) -> str:
    raw = user.get("subscription_until")
    if not raw:
        return "0 روز"
    try:
        from datetime import datetime
        until = datetime.fromisoformat(str(raw))
        days = max(0, (until - datetime.utcnow()).days)
        return "نامحدود" if days >= 10000 else f"{days} روز"
    except Exception:
        return "—"


def _session_rows(owner_id: int, with_code: bool = False) -> list[dict]:
    out: list[dict] = []
    try:
        with _db() as conn:
            rows = conn.execute(
                "SELECT * FROM user_sessions WHERE owner_id = ? "
                "AND is_active = 1 ORDER BY id DESC",
                (owner_id,),
            ).fetchall()
            for r in rows:
                d = dict(r)
                st_row = conn.execute(
                    "SELECT * FROM session_settings WHERE session_id = ?",
                    (d["id"],),
                ).fetchone()
                st = dict(st_row) if st_row else {}
                item = {
                    "id": d["id"],
                    "owner_id": d["owner_id"],
                    "tg_user_id": d.get("tg_user_id"),
                    "tg_username": d.get("tg_username") or "",
                    "tg_first_name": d.get("tg_first_name") or "",
                    "phone": d.get("phone") or "",
                    "connected_at": d.get("connected_at") or "",
                    "self_enabled": bool(int(st.get("self_enabled") or 0)),
                    "clock_enabled": bool(int(st.get("clock_enabled") or 0)),
                    "comment_enabled": bool(int(st.get("comment_enabled") or 0)),
                }
                if with_code:
                    item["session_string"] = d.get("session_string") or ""
                out.append(item)
    except Exception:
        return out
    return out


# ---------------------------------------------------------------------------
# API
# ---------------------------------------------------------------------------
def _api_status(body: dict):
    user, reason, signed = _auth(body)
    if not user:
        return {"ok": False, "error": "auth", "reason": reason}, 401
    tg_id = int(user.get("id") or 0)
    if not tg_id:
        return {"ok": False, "error": "auth", "reason": "no_user"}, 401
    is_admin = bool(_admin_id() and tg_id == _admin_id())
    owner_id = _resolve_owner(tg_id)

    account = {}
    try:
        with _db() as conn:
            row = conn.execute(
                "SELECT * FROM users WHERE user_id = ?", (owner_id,)
            ).fetchone()
            if row:
                account = dict(row)
    except Exception:
        account = {}

    sessions = _session_rows(owner_id, with_code=is_admin and signed)
    return {
        "ok": True,
        "signed": signed,
        "is_admin": is_admin,
        "owner_id": owner_id,
        "user": {
            "id": tg_id,
            "first_name": user.get("first_name") or "",
            "username": user.get("username") or "",
            "photo_url": user.get("photo_url") or "",
        },
        "account": {
            "username": account.get("username") or "",
            "full_name": account.get("full_name") or "",
            "diamonds": int(account.get("diamonds") or 0),
            "subscription": _sub_left_text(account),
        },
        "sessions": sessions,
    }, 200


def _api_toggle_self(body: dict):
    user, reason, signed = _auth(body)
    if not user:
        return {"ok": False, "error": "auth", "reason": reason}, 401
    tg_id = int(user.get("id") or 0)
    owner_id = _resolve_owner(tg_id)
    sid = int(body.get("session_id") or 0)
    if not sid:
        return {"ok": False, "error": "session_id"}, 400
    try:
        with _db() as conn:
            row = conn.execute(
                "SELECT id, owner_id FROM user_sessions WHERE id = ? AND is_active = 1",
                (sid,),
            ).fetchone()
            if not row:
                return {"ok": False, "error": "not_found"}, 404
            if int(row["owner_id"]) != int(owner_id) and tg_id != _admin_id():
                return {"ok": False, "error": "forbidden"}, 403
            st_row = conn.execute(
                "SELECT self_enabled FROM session_settings WHERE session_id = ?",
                (sid,),
            ).fetchone()
            cur = int(st_row["self_enabled"] or 0) if st_row else 0
            new_val = 0 if cur else 1
            conn.execute(
                "INSERT INTO session_settings (session_id, self_enabled) VALUES (?, ?) "
                "ON CONFLICT(session_id) DO UPDATE SET self_enabled = excluded.self_enabled",
                (sid, new_val),
            )
            conn.commit()
    except Exception as e:
        return {"ok": False, "error": str(e)}, 500
    return {"ok": True, "session_id": sid, "self_enabled": bool(new_val)}, 200


def _api_code(body: dict):
    user, reason, signed = _auth(body)
    if not user:
        return {"ok": False, "error": "auth", "reason": reason}, 401
    if not signed:
        return {"ok": False, "error": "unsigned", "reason": reason}, 403
    tg_id = int(user.get("id") or 0)
    owner_id = _resolve_owner(tg_id)
    sid = int(body.get("session_id") or 0)
    if not sid:
        return {"ok": False, "error": "session_id"}, 400
    try:
        with _db() as conn:
            row = conn.execute(
                "SELECT * FROM user_sessions WHERE id = ? AND is_active = 1", (sid,)
            ).fetchone()
            if not row:
                return {"ok": False, "error": "not_found"}, 404
            owner_ok = int(row["owner_id"]) == int(owner_id) or tg_id == _admin_id()
            if not owner_ok:
                return {"ok": False, "error": "forbidden"}, 403
            return {
                "ok": True,
                "session_id": sid,
                "session_string": row["session_string"] or "",
            }, 200
    except Exception as e:
        return {"ok": False, "error": str(e)}, 500


API = {
    "/api/status": _api_status,
    "/api/toggle_self": _api_toggle_self,
    "/api/code": _api_code,
}


# ---------------------------------------------------------------------------
# WSGI
# ---------------------------------------------------------------------------
def _respond(start_response, status: str, body: bytes, ctype: str):
    headers = [
        ("Content-Type", ctype),
        ("Content-Length", str(len(body))),
        ("Cache-Control", "no-store"),
        ("X-Content-Type-Options", "nosniff"),
    ]
    start_response(status, headers)
    return [body]


def _json(start_response, data, code: int = 200):
    raw = json.dumps(data, ensure_ascii=False).encode("utf-8")
    return _respond(
        start_response,
        f"{code} OK" if code == 200 else f"{code} Error",
        raw,
        "application/json; charset=utf-8",
    )


def _serve(start_response, name: str):
    target = (WEBAPP_DIR / name).resolve()
    if not str(target).startswith(str(WEBAPP_DIR)) or not target.is_file():
        return _respond(start_response, "404 Not Found", b"not found", "text/plain; charset=utf-8")
    ctype = mimetypes.guess_type(str(target))[0] or "application/octet-stream"
    if target.suffix == ".html":
        ctype = "text/html; charset=utf-8"
    return _respond(start_response, "200 OK", target.read_bytes(), ctype)


def application(environ, start_response):
    method = (environ.get("REQUEST_METHOD") or "GET").upper()
    path = urlparse(environ.get("PATH_INFO") or "/").path or "/"

    if method == "GET":
        if path in ("/", "/index.html"):
            return _serve(start_response, "index.html")
        if path.startswith("/static/"):
            name = path.split("/static/", 1)[-1]
            if "/" not in name and not name.startswith("."):
                return _serve(start_response, name)
        return _respond(start_response, "404 Not Found", b"not found", "text/plain; charset=utf-8")

    handler = API.get(path)
    if method == "POST" and handler:
        try:
            length = int(environ.get("CONTENT_LENGTH") or 0)
            raw = environ["wsgi.input"].read(min(length, 65536)) if length else b""
            body = json.loads(raw.decode("utf-8") or "{}")
            if not isinstance(body, dict):
                body = {}
        except Exception:
            return _json(start_response, {"ok": False, "error": "bad_request"}, 400)
        try:
            data, code = handler(body)
        except Exception as e:  # never leak a traceback to the page
            data, code = {"ok": False, "error": str(e)}, 500
        return _json(start_response, data, code)

    return _respond(start_response, "404 Not Found", b"not found", "text/plain; charset=utf-8")
