#!/usr/bin/env python3
"""تست سریع کانتر شاپِ مستقل، بدون سرور و بدون اینترنت.

اپ فروشگاه را درون همین پروسه صدا می‌زند و کد پاسخ مسیرهای اصلی را می‌گیرد:

    python3 tools/shop_test.py
"""
from __future__ import annotations

import io
import json
import os
import sys
import tempfile
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parent.parent
KING = ROOT / "src" / "KING_SELF"
sys.path.insert(0, str(KING))

os.environ.setdefault("BOT_TOKEN", "123456789:AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA")
os.environ.setdefault("ADMIN_ID", "123456789")
os.environ.setdefault("SHOP_ADMIN_PASSWORD", "test-pass")

import shop_wsgi  # noqa: E402
import shop as shop_mod  # noqa: E402

# دیتابیس تست جدا، تا فایل دیتابیس داخل مخزن ساخته نشود
shop_mod.DB_PATH = Path(tempfile.mkdtemp(prefix="shop-test-")) / "shop.db"

FAILS: list[str] = []


def call(method: str, url: str, payload=None):
    """(status, body) — یک درخواست WSGI درون‌پروسه‌ای."""
    raw = json.dumps(payload).encode("utf-8") if payload is not None else b""
    parsed = urlparse(url)
    env = {
        "REQUEST_METHOD": method,
        "PATH_INFO": parsed.path or "/",
        "QUERY_STRING": parsed.query or "",
        "HTTP_HOST": "127.0.0.1",
        "SERVER_NAME": "127.0.0.1",
        "SERVER_PORT": "8080",
        "CONTENT_LENGTH": str(len(raw)),
        "CONTENT_TYPE": "application/json",
        "wsgi.version": (1, 0),
        "wsgi.url_scheme": "http",
        "wsgi.input": io.BytesIO(raw),
        "wsgi.errors": sys.stderr,
        "wsgi.multithread": False,
        "wsgi.multiprocess": False,
        "wsgi.run_once": False,
    }
    box: dict = {}

    def start_response(status, headers, exc_info=None):
        box["status"] = status
        box["headers"] = dict(headers)

    body = b"".join(shop_wsgi.application(env, start_response))
    return int(box["status"].split()[0]), body


def check(label: str, method: str, url: str, expect: int, payload=None, needle: str = ""):
    try:
        code, body = call(method, url, payload)
        text = body.decode("utf-8", "replace")
        ok = code == expect and (not needle or needle in text)
        print(f"  {'ok  ' if ok else 'FAIL'} {label}: {code} {url}"[:160])
        if not ok:
            FAILS.append(f"{label}: {code}" + (f" (نداشت: {needle})" if needle and needle not in text else ""))
            if not ok:
                print("       " + text[:200].replace("\n", " "))
    except Exception as exc:
        FAILS.append(f"{label}: {exc.__class__.__name__}: {exc}")
        print(f"  FAIL {label}: {exc.__class__.__name__}: {exc}")


print("== صفحه‌ها ==")
check("خانه", "GET", "/", 200, needle="<html")
check("فروشگاه", "GET", "/shop/", 200, needle="<title>")
check("پنل", "GET", "/admin", 200, needle="پنل مدیریت")
check("robots", "GET", "/robots.txt", 200, needle="Sitemap:")
check("sitemap", "GET", "/sitemap.xml", 200, needle="<urlset")
check("استاتیک", "GET", "/shop/a/app.css", 200, needle="--")
check("فونت", "GET", "/shop/a/vazirmatn.woff2", 200)
check("۴۰۴", "GET", "/shop/p/nope", 404, needle="پیدا نشد")
check("۴۰۴ مسیر", "GET", "/nothing", 404)

print("\n== API ==")
check("bootstrap", "POST", "/api/shop/bootstrap", 200, {}, needle='"ok": true')
check("ورود پنل", "POST", "/api/admin/login", 200, {"password": "test-pass"}, needle='"token"')
code, body = call("POST", "/api/admin/login", {"password": "test-pass"})
token = json.loads(body).get("token", "") if code == 200 else ""
if token:
    check("داده‌های پنل", "POST", "/api/admin/data", 200, {"token": token}, needle='"ok": true')
else:
    FAILS.append("ورود پنل: توکن برنگشت")
check("توکن غلط", "POST", "/api/admin/data", 401, {"token": "bad"}, needle='"token"')

print("\n== نتیجه ==")
if FAILS:
    for f in FAILS:
        print("  ✗ " + f)
    sys.exit(1)
print("همه چیز درست است")
