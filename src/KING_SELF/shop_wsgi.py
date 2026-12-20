"""COUNTER SHOP — نسخهٔ مستقل (هیچ ربطی به ربات TREXY SELF ندارد).

این فایل Application Entry اپ پایتونی cPanel است: کنار shop.py و webapp/shop
می‌نشیند و فقط از کتابخانهٔ استاندارد پایتون استفاده می‌کند.

اجرای آزمایشی روی کامپیوتر (یا هرجا پایتون ۳.۹+ دارد):

    python3 shop_wsgi.py              # http://127.0.0.1:8080
    PORT=9000 python3 shop_wsgi.py

.env در همین پوشه (کنار shop.py) خوانده می‌شود:

    BOT_TOKEN=...               # اعتبارسنجی initData و پیام اعلان سفارش
    ADMIN_ID=...                # آیدی عددی تلگرام ادمین
    SHOP_ADMIN_PASSWORD=...     # ورود پنل با رمز (بیرون تلگرام)
    SHOP_SECRET=...             # امضای توکن پنل
    SHOP_URL=https://counterflameshop.ir
    SHOP_HOSTS=counterflameshop.ir,www.counterflameshop.ir
    WEBAPP_TRUST_UNSAFE=1       # 0 یعنی فقط امضای تلگرام قبول باشد

مسیرها:
    GET  /  و  /shop/...     صفحهٔ فروشگاه     GET /admin  پنل مدیریت
    GET  /shop/a/<file>      فایل استاتیک      GET /robots.txt، /sitemap.xml
    POST /api/shop/*  و  /api/admin/*         اندپوینت‌های فروشگاه
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import sys
import time
from pathlib import Path
from urllib.parse import parse_qsl, urlparse

BASE = Path(__file__).resolve().parent
if str(BASE) not in sys.path:
    sys.path.insert(0, str(BASE))

import shop as shop_app  # noqa: E402

STATIC_PREFIX = "/shop/a/"


# ---------------------------------------------------------------------------
# .env / settings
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
    """بررسی امضای initData تلگرام (همان قاعدهٔ مستندات تلگرام).

    فیلد «signature» که کلاینت‌های Bot API 8.0+ می‌فرستند در رشتهٔ امضا می‌ماند.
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
    """(user | None, reason, signed) — همان قرارداد shop.configure(auth=...)."""
    user, reason = validate_init_data(body.get("initData") or "", _bot_token())
    if user:
        return user, "", True

    # اگر BOT_TOKEN یا امضا در دسترس نبود، به آیدی که صفحه از initDataUnsafe
    # خوانده تکیه کن. با WEBAPP_TRUST_UNSAFE=0 در .env خاموش می‌شود.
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


shop_app.configure(auth=_auth, admin_id=_admin_id, env=_env)


# ---------------------------------------------------------------------------
# WSGI helpers
# ---------------------------------------------------------------------------
def _respond(start_response, status: str, body: bytes, ctype: str):
    start_response(status, [
        ("Content-Type", ctype),
        ("Content-Length", str(len(body))),
        ("Cache-Control", "no-store" if ctype.startswith("application/json") else "public, max-age=300"),
        ("X-Content-Type-Options", "nosniff"),
    ])
    return [body]


def _json(start_response, data, code: int = 200):
    raw = json.dumps(data, ensure_ascii=False).encode("utf-8")
    return _respond(
        start_response,
        f"{code} OK" if code == 200 else f"{code} Error",
        raw,
        "application/json; charset=utf-8",
    )


def _not_found(start_response):
    return _respond(start_response, "404 Not Found", b"not found",
                    "text/plain; charset=utf-8")


def _serve_shop(start_response, name: str):
    found = shop_app.static_file(name)
    if not found:
        return _not_found(start_response)
    body, ctype = found
    return _respond(start_response, "200 OK", body, ctype)


def _serve_page(start_response, path: str, host: str):
    body, status = shop_app.page(path, host)
    return _respond(start_response, status, body, "text/html; charset=utf-8")


def application(environ, start_response):
    method = (environ.get("REQUEST_METHOD") or "GET").upper()
    path = urlparse(environ.get("PATH_INFO") or "/").path or "/"
    host = (environ.get("HTTP_HOST") or "").split(":")[0]

    if method in ("GET", "HEAD"):
        if path.startswith(STATIC_PREFIX):
            name = path.split(STATIC_PREFIX, 1)[-1]
            if name and "/" not in name and not name.startswith("."):
                return _serve_shop(start_response, name)
            return _not_found(start_response)
        if path == "/robots.txt":
            return _respond(start_response, "200 OK",
                            shop_app.robots(host).encode("utf-8"),
                            "text/plain; charset=utf-8")
        if path == "/sitemap.xml":
            return _respond(start_response, "200 OK",
                            shop_app.sitemap(host).encode("utf-8"),
                            "application/xml; charset=utf-8")
        if path in ("/admin", "/admin/", "/admin.html"):
            return _serve_shop(start_response, "admin.html")
        if path in ("/", "/index.html", "/shop", "/shop/"):
            return _serve_page(start_response, "/shop/", host)
        if path.startswith("/shop/"):
            return _serve_page(start_response, path, host)
        return _not_found(start_response)

    if method == "POST":
        if not shop_app.handles(path):
            return _not_found(start_response)
        try:
            length = int(environ.get("CONTENT_LENGTH") or 0)
            raw = environ["wsgi.input"].read(min(length, 65536)) if length else b""
            body = json.loads(raw.decode("utf-8") or "{}")
            if not isinstance(body, dict):
                body = {}
        except Exception:
            return _json(start_response, {"ok": False, "error": "bad_request"}, 400)
        try:
            data, code = shop_app.handle(path, body)
        except Exception as exc:  # هیچ‌وقت traceback به صفحه نرسد
            data, code = {"ok": False, "error": str(exc)}, 500
        return _json(start_response, data, code)

    return _not_found(start_response)


# ---------------------------------------------------------------------------
# اجرای آزمایشی: python3 shop_wsgi.py
# ---------------------------------------------------------------------------
def serve(host: str = "127.0.0.1", port: int | None = None):
    from wsgiref.simple_server import WSGIRequestHandler, make_server

    port = int(port or _env("PORT", "8080") or 8080)
    httpd = make_server(host, port, application, handler_class=WSGIRequestHandler)
    print(f"فروشگاه → http://{host}:{port}/")
    print(f"پنل     → http://{host}:{port}/admin")
    print("Ctrl+C برای خروج")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nخاموش شد")


if __name__ == "__main__":
    serve()
