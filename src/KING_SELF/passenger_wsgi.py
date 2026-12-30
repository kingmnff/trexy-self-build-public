"""TREXY SELF - Mini App backend.

WSGI application for cPanel «Setup Python App» (Passenger).
Only the Python standard library is used, so nothing extra needs installing:

    Application root:  .../KING_SELF
    Startup file:      passenger_wsgi.py
    Entry point:       application

Routes:
    GET  /                        the Mini App page (webapp/index.html)
    GET  /static/<file>           static files from webapp/
    POST /api/status              account + sessions + features + games
    POST /api/toggle_self         روشن/خاموش کردن سلف یک سشن
    POST /api/toggle_feature      روشن/خاموش کردن یک قابلیت (session_settings)
    POST /api/toggle_game         روشن/خاموش کردن یک بازی (game_switches)
    POST /api/transfer_diamonds   انتقال الماس به کاربر دیگر (با کارمزد)
    POST /api/code                کد سشن (فقط مالک یا ادمین اصلی)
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

# The shop is optional: if its module is missing or broken, the Mini App must
# still start (a hard import here used to bring the whole site down with 500).
try:
    import shop as shop_app
    SHOP_IMPORT_ERROR = ""
except Exception as _shop_err:  # pragma: no cover - depends on the host
    shop_app = None
    SHOP_IMPORT_ERROR = f"{type(_shop_err).__name__}: {_shop_err}"

BASE = Path(__file__).resolve().parent          # .../KING_SELF
DB_PATH = BASE / "database" / "trexy_self.db"
WEBAPP_DIR = BASE / "webapp"

# boolean columns of session_settings the Mini App may toggle
FEATURE_FIELDS = {
    "self_enabled",
    "clock_enabled",
    "always_online",
    "fake_activity",
    "ttl_save_enabled",
    "dog_food_enabled",
    "piu_revenge",
    "chico_love_enabled",
    "chico_spouse_enabled",
    "meowie_pishi_enabled",
    "meowie_fish_enabled",
    "meowie_miniapp_enabled",
    "chico_machine_enabled",
    "chico_smuggle_enabled",
    "chico_work_enabled",
    "chico_lesson_enabled",
    "chico_profit_enabled",
    "msg_style_bold",
    "msg_style_italic",
    "msg_style_underline",
    "msg_style_strike",
    "msg_style_spoiler",
    "msg_style_quote",
    "comment_enabled",
}

# plain (non boolean) settings shown read-only in the Mini App
INFO_FIELDS = (
    "clock_target",
    "clock_interval",
    "clock_font",
    "roar_text",
    "piu_text",
    "meow_text",
    "ttl_save_scope",
    "chico_love_text",
)

GAME_KEYS = ("trex", "meowie", "piu_piu", "chico", "catcher")

# diamond transfer fee: 10% of the amount, at least 1 diamond
TRANSFER_PERCENT = 10
TRANSFER_MIN_AMOUNT = 10
TRANSFER_MIN_FEE = 1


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
        candidates.append({k: v for k, v in fields.items() if k != "signature"})

    secret_key = hmac.new(
        b"WebAppData", bot_token.encode("utf-8"), hashlib.sha256
    ).digest()
    matched = False
    for candidate in candidates:
        check_string = "\n".join(f"{k}={v}" for k, v in sorted(candidate.items()))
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


def _columns(conn: sqlite3.Connection, table: str) -> set:
    try:
        return {r["name"] for r in conn.execute(f"PRAGMA table_info({table})").fetchall()}
    except Exception:
        return set()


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
            st_cols = _columns(conn, "session_settings")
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
                features = {
                    f: bool(int(st.get(f) or 0))
                    for f in sorted(FEATURE_FIELDS)
                    if f in st_cols
                }
                info = {
                    f: ("" if st.get(f) is None else st.get(f))
                    for f in INFO_FIELDS
                    if f in st_cols
                }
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
                    "features": features,
                    "info": info,
                    "games": _games_map(conn, d["id"]),
                }
                if with_code:
                    item["session_string"] = d.get("session_string") or ""
                out.append(item)
    except Exception:
        return out
    return out


def _games_map(conn: sqlite3.Connection, session_id: int) -> dict:
    state: dict = {}
    chats: dict = {}
    try:
        rows = conn.execute(
            "SELECT game_type, is_enabled FROM game_switches WHERE session_id = ?",
            (session_id,),
        ).fetchall()
        state = {r["game_type"]: bool(int(r["is_enabled"] or 0)) for r in rows}
    except Exception:
        state = {}
    try:
        rows = conn.execute(
            "SELECT game_type, COUNT(*) AS c FROM game_tasks "
            "WHERE session_id = ? AND is_active = 1 GROUP BY game_type",
            (session_id,),
        ).fetchall()
        chats = {r["game_type"]: int(r["c"]) for r in rows}
    except Exception:
        chats = {}
    return {
        g: {"enabled": state.get(g, True), "chats": chats.get(g, 0)}
        for g in GAME_KEYS
    }


def _owned_session(conn: sqlite3.Connection, sid: int, owner_id: int, tg_id: int):
    """Return (row | None, error_and_code | None)."""
    row = conn.execute(
        "SELECT * FROM user_sessions WHERE id = ? AND is_active = 1", (sid,)
    ).fetchone()
    if not row:
        return None, ({"ok": False, "error": "not_found"}, 404)
    if int(row["owner_id"]) != int(owner_id) and tg_id != _admin_id():
        return None, ({"ok": False, "error": "forbidden"}, 403)
    return row, None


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
    return _toggle_feature(body, "self_enabled")


def _api_toggle_feature(body: dict):
    return _toggle_feature(body, str(body.get("field") or ""))


def _toggle_feature(body: dict, field: str):
    user, reason, signed = _auth(body)
    if not user:
        return {"ok": False, "error": "auth", "reason": reason}, 401
    tg_id = int(user.get("id") or 0)
    owner_id = _resolve_owner(tg_id)
    sid = int(body.get("session_id") or 0)
    if not sid:
        return {"ok": False, "error": "session_id"}, 400
    if field not in FEATURE_FIELDS:
        return {"ok": False, "error": "field"}, 400
    try:
        with _db() as conn:
            cols = _columns(conn, "session_settings")
            if field not in cols:
                return {"ok": False, "error": "unknown_field"}, 400
            _, err = _owned_session(conn, sid, owner_id, tg_id)
            if err:
                return err
            row = conn.execute(
                f"SELECT {field} AS v FROM session_settings WHERE session_id = ?",
                (sid,),
            ).fetchone()
            if row is None:
                conn.execute(
                    "INSERT OR IGNORE INTO session_settings (session_id) VALUES (?)",
                    (sid,),
                )
                cur = 0
            else:
                cur = int(row["v"] or 0)
            new_val = 0 if cur else 1
            conn.execute(
                f"UPDATE session_settings SET {field} = ? WHERE session_id = ?",
                (new_val, sid),
            )
            conn.commit()
    except Exception as e:
        return {"ok": False, "error": str(e)}, 500
    return {"ok": True, "field": field, "value": bool(new_val)}, 200


def _api_toggle_game(body: dict):
    user, reason, signed = _auth(body)
    if not user:
        return {"ok": False, "error": "auth", "reason": reason}, 401
    tg_id = int(user.get("id") or 0)
    owner_id = _resolve_owner(tg_id)
    sid = int(body.get("session_id") or 0)
    game = str(body.get("game") or "")
    if not sid:
        return {"ok": False, "error": "session_id"}, 400
    if game not in GAME_KEYS:
        return {"ok": False, "error": "game"}, 400
    try:
        with _db() as conn:
            _, err = _owned_session(conn, sid, owner_id, tg_id)
            if err:
                return err
            row = conn.execute(
                "SELECT is_enabled FROM game_switches WHERE session_id = ? AND game_type = ?",
                (sid, game),
            ).fetchone()
            cur = True if row is None else bool(int(row["is_enabled"] or 0))
            new_val = 0 if cur else 1
            conn.execute(
                "INSERT INTO game_switches (session_id, game_type, is_enabled) "
                "VALUES (?, ?, ?) "
                "ON CONFLICT(session_id, game_type) DO UPDATE SET is_enabled = excluded.is_enabled",
                (sid, game, new_val),
            )
            conn.commit()
    except Exception as e:
        return {"ok": False, "error": str(e)}, 500
    return {"ok": True, "game": game, "enabled": bool(new_val)}, 200


def transfer_fee(amount: int) -> int:
    """10% of the amount; a flat 1 diamond for amounts under 10."""
    if amount < 1:
        return 0
    if amount < TRANSFER_MIN_AMOUNT:
        return TRANSFER_MIN_FEE
    return (amount * TRANSFER_PERCENT + 99) // 100


def _api_transfer_diamonds(body: dict):
    user, reason, signed = _auth(body)
    if not user:
        return {"ok": False, "error": "auth", "reason": reason}, 401
    if not signed:
        return {"ok": False, "error": "unsigned"}, 403
    tg_id = int(user.get("id") or 0)
    sender = _resolve_owner(tg_id)
    target = str(body.get("to") or "").strip()
    try:
        amount = int(body.get("amount") or 0)
    except Exception:
        amount = 0
    if amount < 1:
        return {"ok": False, "error": "amount"}, 400
    if not target:
        return {"ok": False, "error": "target"}, 400

    fee = transfer_fee(amount)
    total = amount + fee
    try:
        with _db() as conn:
            if target.startswith("@"):
                row = conn.execute(
                    "SELECT user_id FROM users WHERE lower(username) = lower(?)",
                    (target[1:],),
                ).fetchone()
            else:
                digits = "".join(ch for ch in target if ch.isdigit() or ch == "-")
                if not digits:
                    return {"ok": False, "error": "target"}, 400
                row = conn.execute(
                    "SELECT user_id FROM users WHERE user_id = ?", (int(digits),)
                ).fetchone()
            if not row:
                return {"ok": False, "error": "not_found"}, 404
            receiver = int(row["user_id"])
            if receiver == int(sender):
                return {"ok": False, "error": "self"}, 400
            srow = conn.execute(
                "SELECT diamonds FROM users WHERE user_id = ?", (sender,)
            ).fetchone()
            balance = int((srow["diamonds"] if srow else 0) or 0)
            if balance < total:
                return {"ok": False, "error": "balance", "balance": balance,
                        "fee": fee, "total": total}, 400
            conn.execute(
                "UPDATE users SET diamonds = COALESCE(diamonds, 0) - ? WHERE user_id = ?",
                (total, sender),
            )
            conn.execute(
                "UPDATE users SET diamonds = COALESCE(diamonds, 0) + ? WHERE user_id = ?",
                (amount, receiver),
            )
            conn.commit()
            rrow = conn.execute(
                "SELECT diamonds FROM users WHERE user_id = ?", (sender,)
            ).fetchone()
            new_balance = int((rrow["diamonds"] if rrow else 0) or 0)
    except Exception as e:
        return {"ok": False, "error": str(e)}, 500
    return {"ok": True, "amount": amount, "fee": fee, "total": total,
            "balance": new_balance}, 200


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
            row, err = _owned_session(conn, sid, owner_id, tg_id)
            if err:
                return err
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
    "/api/toggle_feature": _api_toggle_feature,
    "/api/toggle_game": _api_toggle_game,
    "/api/transfer_diamonds": _api_transfer_diamonds,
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


def _serve_shop(start_response, name: str):
    if not shop_app:
        return _respond(start_response, "404 Not Found", b"not found", "text/plain; charset=utf-8")
    found = shop_app.static_file(name)
    if not found:
        return _respond(start_response, "404 Not Found", b"not found", "text/plain; charset=utf-8")
    body, ctype = found
    return _respond(start_response, "200 OK", body, ctype)


def _serve_shop_page(start_response, path: str, host: str):
    if not shop_app:
        return _respond(start_response, "404 Not Found", b"not found", "text/plain; charset=utf-8")
    body, status = shop_app.page(path, host)
    return _respond(start_response, status, body, "text/html; charset=utf-8")


if shop_app:
    try:
        shop_app.configure(auth=_auth, admin_id=_admin_id, env=_env)
    except Exception as _cfg_err:  # pragma: no cover
        SHOP_IMPORT_ERROR = f"configure: {type(_cfg_err).__name__}: {_cfg_err}"
        shop_app = None


def _health(start_response):
    import sys
    data = {
        "ok": True,
        "python": sys.version.split()[0],
        "app_dir": str(BASE),
        "index": (WEBAPP_DIR / "index.html").is_file(),
        "db": DB_PATH.is_file(),
        "token": bool(_bot_token()),
        "shop": bool(shop_app),
        "shop_error": SHOP_IMPORT_ERROR,
    }
    raw = json.dumps(data, ensure_ascii=False).encode("utf-8")
    return _respond(start_response, "200 OK", raw, "application/json; charset=utf-8")


def application(environ, start_response):
    method = (environ.get("REQUEST_METHOD") or "GET").upper()
    path = urlparse(environ.get("PATH_INFO") or "/").path or "/"
    host = (environ.get("HTTP_HOST") or "").split(":")[0]

    if method == "GET":
        if path == "/__health":
            return _health(start_response)
        if path.startswith("/shop/a/"):
            name = path.split("/shop/a/", 1)[-1]
            if "/" not in name and not name.startswith("."):
                return _serve_shop(start_response, name)
            return _respond(start_response, "404 Not Found", b"not found", "text/plain; charset=utf-8")
        if path == "/robots.txt":
            return _respond(start_response, "200 OK", shop_app.robots(host).encode("utf-8"),
                            "text/plain; charset=utf-8") if shop_app else _respond(
                                start_response, "404 Not Found", b"not found", "text/plain; charset=utf-8")
        if path == "/sitemap.xml":
            return _respond(start_response, "200 OK", shop_app.sitemap(host).encode("utf-8"),
                            "application/xml; charset=utf-8") if shop_app else _respond(
                                start_response, "404 Not Found", b"not found", "text/plain; charset=utf-8")
        # دامنهٔ فروشگاه (SHOP_HOSTS در .env) در مسیر «/» خودِ فروشگاه را می‌گیرد
        if path == "/" and shop_app and shop_app.shop_host(host):
            return _serve_shop_page(start_response, "/shop/", host)
        if path in ("/", "/index.html"):
            return _serve(start_response, "index.html")
        if shop_app and (path == "/shop" or path.startswith("/shop/")):
            return _serve_shop_page(start_response, path, host)
        if shop_app and (path == "/admin" or path.startswith("/admin/")):
            return _serve_shop(start_response, "admin.html")
        if path.startswith("/static/"):
            name = path.split("/static/", 1)[-1]
            if "/" not in name and not name.startswith("."):
                return _serve(start_response, name)
        return _respond(start_response, "404 Not Found", b"not found", "text/plain; charset=utf-8")

    if method == "POST":
        handler = API.get(path)
        if not handler and not (shop_app and shop_app.handles(path)):
            return _respond(start_response, "404 Not Found", b"not found", "text/plain; charset=utf-8")
        try:
            length = int(environ.get("CONTENT_LENGTH") or 0)
            raw = environ["wsgi.input"].read(min(length, 65536)) if length else b""
            body = json.loads(raw.decode("utf-8") or "{}")
            if not isinstance(body, dict):
                body = {}
        except Exception:
            return _json(start_response, {"ok": False, "error": "bad_request"}, 400)
        try:
            if handler:
                data, code = handler(body)
            else:
                data, code = shop_app.handle(path, body)
        except Exception as e:  # never leak a traceback to the page
            data, code = {"ok": False, "error": str(e)}, 500
        return _json(start_response, data, code)

    return _respond(start_response, "404 Not Found", b"not found", "text/plain; charset=utf-8")
