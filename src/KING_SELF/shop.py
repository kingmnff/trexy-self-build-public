"""COUNTER SHOP — فروشگاه کانتر (کوین، اسکین، پاس و اشتراک).

ماژول فروشگاه، جدا از مینی‌اپ TREXY SELF و کنار آن:

    دیتابیس:  database/shop.db      (کاملاً جدا از trexy_self.db)
    فایل‌ها:  webapp/shop/          (index.html، admin.html، css/js)
    API:      POST /api/shop/*      عمومی  (خریدار)
              POST /api/admin/*     پنل مدیریت (توکن)

فقط کتابخانه استاندارد پایتون. اتصال از passenger_wsgi:

    import shop as shop_app
    shop_app.configure(auth=_auth, admin_id=_admin_id, env=_env)

    GET  /shop، /shop/...    → صفحهٔ فروشگاه
    GET  /admin، /admin/...  → صفحهٔ پنل
    GET  /shop/a/<file>      → فایل‌های استاتیک فروشگاه
    POST /api/shop/*, /api/admin/* → shop_app.handle(path, body)

اگر SHOP_HOSTS در .env تنظیم شود (مثلاً «counterflameshop.ir»)، درخواست
به آن دامنه در مسیر «/» هم صفحهٔ فروشگاه را می‌گیرد؛ وگرنه مینی‌اپ.
"""

from __future__ import annotations

import hashlib
import hmac
import html
import json
import math
import os
import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path

BASE = Path(__file__).resolve().parent
DB_PATH = BASE / "database" / "shop.db"
WEB_DIR = BASE / "webapp" / "shop"

STATUSES = ("pending", "confirmed", "delivered", "canceled")
DELIVERY = ("auto", "manual")

DEFAULT_SETTINGS = {
    "shop_title": "کانتر شاپ",
    "shop_tagline": "کوین، اسکین و پاس — تحویل آنی با آیدی بازی",
    "currency": "تومان",
    "support_username": "",
    "rules_text": (
        "برای خرید فقط آیدی عددی داخل بازی لازم است.\n"
        "مبلغ نهایی هنگام صدور فاکتور در ربات ثبت می‌شود.\n"
        "اگر آیدی بازی اشتباه وارد شود، سفارش قابل بازگشت نیست.\n"
        "پشتیبانی در تلگرام پاسخ می‌دهد."
    ),
    "announce": "",
    "hero_badge": "تحویل خودکار پس از تأیید پرداخت",
    "delivery_note": "پس از تأیید پرداخت، سفارش به‌صورت خودکار تحویل می‌شود.",
    "min_order": "0",
}

# فیلدهایی که پنل مدیریت می‌تواند ذخیره کند (بقیه نادیده گرفته می‌شوند)
SAFE_SETTINGS = tuple(DEFAULT_SETTINGS.keys())

_cfg = {"auth": None, "admin_id": None, "env": None}
_ready = False


# ---------------------------------------------------------------------------
# config / helpers
# ---------------------------------------------------------------------------
def configure(auth=None, admin_id=None, env=None):
    """اتصال توابع اپ اصلی: اعتبارسنجی initData، آیدی ادمین و خواندن .env."""
    if auth is not None:
        _cfg["auth"] = auth
    if admin_id is not None:
        _cfg["admin_id"] = admin_id
    if env is not None:
        _cfg["env"] = env


def _env(name: str, default: str = "") -> str:
    fn = _cfg.get("env")
    if callable(fn):
        try:
            value = fn(name, default)
            if value:
                return value
        except Exception:
            pass
    return os.environ.get(name, default) or default


def _admin_id() -> int:
    fn = _cfg.get("admin_id")
    if callable(fn):
        try:
            return int(fn() or 0)
        except Exception:
            return 0
    try:
        return int(_env("ADMIN_ID", "0") or 0)
    except Exception:
        return 0


def _auth_user(body: dict):
    """(user | None, reason, signed) — همان اعتبارسنجی initData مینی‌اپ."""
    fn = _cfg.get("auth")
    if not callable(fn):
        return None, "no_auth", False
    try:
        return fn(body)
    except Exception:
        return None, "auth_error", False


def _now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime())


def _int(value, default: int = 0) -> int:
    try:
        return int(value)
    except Exception:
        return default


def _json_loads(raw, fallback):
    try:
        if isinstance(raw, (list, dict)):
            return raw
        out = json.loads(raw or "")
        return out if isinstance(out, type(fallback)) else fallback
    except Exception:
        return fallback


def _slug(text: str, fallback: str = "") -> str:
    """اسلاگ انگلیسی امن از یک متن؛ حروف فارسی حذف می‌شوند."""
    keep = []
    for ch in str(text or "").strip().lower():
        if ch.isascii() and (ch.isalnum() or ch in "-_"):
            keep.append(ch)
        elif ch in (" ", "_"):
            keep.append("-")
    out = "".join(keep).strip("-")
    while "--" in out:
        out = out.replace("--", "-")
    return out[:48] or fallback


def shop_host(host: str) -> bool:
    """آیا این دامنه، دامنهٔ فروشگاه است؟ (SHOP_HOSTS در .env)"""
    hosts = _env("SHOP_HOSTS", "")
    if not hosts.strip():
        return _env("SHOP_ROOT", "0").strip().lower() in ("1", "true", "yes", "on")
    h = (host or "").strip().lower()
    if h.startswith("www."):
        h = h[4:]
    for item in hosts.replace(",", " ").replace(";", " ").split():
        item = item.strip().lower()
        if item.startswith("www."):
            item = item[4:]
        if item and item == h:
            return True
    return False


# ---------------------------------------------------------------------------
# database
# ---------------------------------------------------------------------------
@contextmanager
def _db():
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(DB_PATH), timeout=15)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


SCHEMA = """
CREATE TABLE IF NOT EXISTS categories (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    slug       TEXT UNIQUE NOT NULL,
    title      TEXT NOT NULL,
    subtitle   TEXT DEFAULT '',
    icon       TEXT DEFAULT '',
    sort       INTEGER DEFAULT 0,
    is_active  INTEGER DEFAULT 1
);

CREATE TABLE IF NOT EXISTS items (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    category_id INTEGER NOT NULL DEFAULT 0,
    slug        TEXT UNIQUE NOT NULL,
    title       TEXT NOT NULL,
    subtitle    TEXT DEFAULT '',
    description TEXT DEFAULT '',
    price       INTEGER DEFAULT 0,
    old_price   INTEGER DEFAULT 0,
    unit        TEXT DEFAULT 'عدد',
    image       TEXT DEFAULT '',
    badge       TEXT DEFAULT '',
    stock       INTEGER DEFAULT -1,
    delivery    TEXT DEFAULT 'auto',
    fields      TEXT DEFAULT '[]',
    is_active   INTEGER DEFAULT 1,
    sort        INTEGER DEFAULT 0,
    created_at  TEXT DEFAULT ''
);

CREATE TABLE IF NOT EXISTS tiers (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    item_id   INTEGER NOT NULL,
    label     TEXT DEFAULT '',
    amount    INTEGER DEFAULT 0,
    price     INTEGER NOT NULL DEFAULT 0,
    is_active INTEGER DEFAULT 1,
    sort      INTEGER DEFAULT 0
);

CREATE TABLE IF NOT EXISTS orders (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    code        TEXT UNIQUE NOT NULL,
    tg_user_id  INTEGER DEFAULT 0,
    tg_username TEXT DEFAULT '',
    tg_name     TEXT DEFAULT '',
    game_id     TEXT DEFAULT '',
    fields      TEXT DEFAULT '{}',
    items       TEXT DEFAULT '[]',
    subtotal    INTEGER DEFAULT 0,
    discount    INTEGER DEFAULT 0,
    total       INTEGER DEFAULT 0,
    coupon      TEXT DEFAULT '',
    status      TEXT DEFAULT 'pending',
    admin_note  TEXT DEFAULT '',
    created_at  TEXT DEFAULT '',
    updated_at  TEXT DEFAULT ''
);

CREATE TABLE IF NOT EXISTS coupons (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    code       TEXT UNIQUE NOT NULL,
    percent    INTEGER DEFAULT 0,
    max_uses   INTEGER DEFAULT 0,
    used       INTEGER DEFAULT 0,
    is_active  INTEGER DEFAULT 1,
    expires_at TEXT DEFAULT ''
);

CREATE TABLE IF NOT EXISTS settings (
    k TEXT PRIMARY KEY,
    v TEXT DEFAULT ''
);

CREATE INDEX IF NOT EXISTS idx_items_cat  ON items(category_id);
CREATE INDEX IF NOT EXISTS idx_tiers_item ON tiers(item_id);
CREATE INDEX IF NOT EXISTS idx_orders_tg  ON orders(tg_user_id);
"""

COIN_FIELDS = json.dumps([
    {"key": "game_id", "label": "آیدی عددی بازی", "type": "text", "required": True,
     "hint": "از پروفایل داخل بازی کپی کن"},
    {"key": "nickname", "label": "نام نمایشی (اختیاری)", "type": "text", "required": False,
     "hint": ""},
], ensure_ascii=False)

SKIN_FIELDS = json.dumps([
    {"key": "game_id", "label": "آیدی عددی بازی", "type": "text", "required": True,
     "hint": ""},
    {"key": "steam_trade", "label": "لینک ترید استیم", "type": "text", "required": False,
     "hint": "اگر تحویل روی استیم است"},
], ensure_ascii=False)

# آیتم‌های نمونه؛ فقط یک‌بار و با INSERT OR IGNORE (اسلاگ یکتا) ساخته می‌شوند
SEED_CATEGORIES = [
    ("coins", "کوین", "ارز داخل بازی، هر تعداد که بخواهی", "coin", 1),
    ("skins", "اسکین", "اسکین‌های CS2 با تحویل امن", "skin", 2),
    ("passes", "پاس و اشتراک", "بتل پس، آرسنال پس، پرایم و فراست‌فایر", "pass", 3),
]

SEED_ITEMS = [
    # slug, category, title, subtitle, price, old, unit, badge, delivery, fields, sort
    ("coin", "coins", "کوین کانتر", "بسته‌های ۱۰۰۰ تا ۲۰۰٬۰۰۰ کوین", 130000, 150000,
     "بسته", "پرفروش", "auto", COIN_FIELDS, 1),
    ("frostfire", "passes", "فراست‌فایر", "پنج مرحله اسکین و مدال اختصاصی", 225000, 0,
     "مرحله", "", "auto", SKIN_FIELDS, 1),
    ("snowfall", "passes", "اسنوفال", "گلد و سکهٔ اسنوفال", 265000, 0,
     "مرحله", "", "auto", SKIN_FIELDS, 2),
    ("arsenal-pass", "passes", "آرسنال پس", "تیکت‌های آرسنال پس به ترتیب", 680000, 0,
     "تیکت", "", "auto", SKIN_FIELDS, 3),
    ("battle-pass", "passes", "بتل پس", "گلد پس و خرید لول بتل پس", 1354000, 0,
     "لول", "پیشنهاد ما", "auto", SKIN_FIELDS, 4),
    ("prime", "passes", "پرایم", "اشتراک Prime با پاداش و امکانات ویژه", 450000, 0,
     "ماه", "", "auto", SKIN_FIELDS, 5),
    ("ak-neon", "skins", "AK-47 | Neon Rider", "فکتوری نیو، تحویل با ترید", 3200000, 3600000,
     "عدد", "تخفیف", "manual", SKIN_FIELDS, 1),
    ("awp-asiimov", "skins", "AWP | Asiimov", "مینت کاندیشن", 5400000, 0,
     "عدد", "", "manual", SKIN_FIELDS, 2),
]

# آیدی آیتم → [(label, amount, price)]
SEED_TIERS = {
    "coin": [
        ("۱٬۰۰۰ کوین", 1000, 130000),
        ("۵٬۰۰۰ کوین", 5000, 620000),
        ("۱۰٬۰۰۰ کوین", 10000, 1180000),
        ("۲۵٬۰۰۰ کوین", 25000, 2800000),
        ("۵۰٬۰۰۰ کوین", 50000, 5300000),
        ("۱۰۰٬۰۰۰ کوین", 100000, 10000000),
        ("۲۰۰٬۰۰۰ کوین", 200000, 19000000),
    ],
    "frostfire": [
        ("مرحله ۱", 1, 225000),
        ("مرحله ۲", 2, 420000),
        ("مرحله ۳", 3, 600000),
        ("مرحله ۴", 4, 760000),
        ("مرحله ۵ + مدال", 5, 900000),
    ],
    "battle-pass": [
        ("لول ۱ تا ۱۰", 10, 1354000),
        ("لول ۱ تا ۲۵", 25, 2900000),
        ("لول ۱ تا ۵۰", 50, 5200000),
    ],
}


def ensure() -> None:
    """ساخت جدول‌ها و دادهٔ نمونه؛ چندبار صدا زدنش بی‌خطر است."""
    global _ready
    if _ready:
        return
    with _db() as conn:
        conn.executescript(SCHEMA)
        for k, v in DEFAULT_SETTINGS.items():
            conn.execute("INSERT OR IGNORE INTO settings (k, v) VALUES (?, ?)", (k, v))
        has = conn.execute("SELECT COUNT(*) AS c FROM categories").fetchone()["c"]
        if not has:
            for slug, title, subtitle, icon, sort in SEED_CATEGORIES:
                conn.execute(
                    "INSERT OR IGNORE INTO categories (slug, title, subtitle, icon, sort, is_active) "
                    "VALUES (?, ?, ?, ?, ?, 1)",
                    (slug, title, subtitle, icon, sort),
                )
            cat_ids = {
                r["slug"]: r["id"]
                for r in conn.execute("SELECT id, slug FROM categories").fetchall()
            }
            for (slug, cat, title, subtitle, price, old, unit, badge, delivery,
                 fields, sort) in SEED_ITEMS:
                conn.execute(
                    "INSERT OR IGNORE INTO items "
                    "(category_id, slug, title, subtitle, description, price, old_price, unit, "
                    " badge, stock, delivery, fields, is_active, sort, created_at) "
                    "VALUES (?, ?, ?, ?, '', ?, ?, ?, ?, -1, ?, ?, 1, ?, ?)",
                    (cat_ids.get(cat, 0), slug, title, subtitle, price, old, unit,
                     badge, delivery, fields, sort, _now()),
                )
            item_ids = {
                r["slug"]: r["id"]
                for r in conn.execute("SELECT id, slug FROM items").fetchall()
            }
            for slug, rows in SEED_TIERS.items():
                item_id = item_ids.get(slug)
                if not item_id:
                    continue
                for i, (label, amount, price) in enumerate(rows, start=1):
                    conn.execute(
                        "INSERT INTO tiers (item_id, label, amount, price, is_active, sort) "
                        "VALUES (?, ?, ?, ?, 1, ?)",
                        (item_id, label, amount, price, i),
                    )
    _ready = True


# ---------------------------------------------------------------------------
# reads
# ---------------------------------------------------------------------------
def _settings() -> dict:
    out = dict(DEFAULT_SETTINGS)
    with _db() as conn:
        for row in conn.execute("SELECT k, v FROM settings").fetchall():
            out[row["k"]] = row["v"] or ""
    return out


def _categories(active_only: bool = True) -> list[dict]:
    sql = "SELECT * FROM categories"
    if active_only:
        sql += " WHERE is_active = 1"
    sql += " ORDER BY sort, id"
    with _db() as conn:
        rows = conn.execute(sql).fetchall()
    return [
        {
            "id": r["id"], "slug": r["slug"], "title": r["title"],
            "subtitle": r["subtitle"] or "", "icon": r["icon"] or "",
            "sort": _int(r["sort"]), "is_active": bool(_int(r["is_active"], 1)),
        }
        for r in rows
    ]


def _tiers(item_ids=None) -> dict:
    sql = "SELECT * FROM tiers"
    args: tuple = ()
    if item_ids:
        marks = ",".join("?" for _ in item_ids)
        sql += f" WHERE item_id IN ({marks})"
        args = tuple(int(i) for i in item_ids)
    sql += " ORDER BY sort, price"
    out: dict = {}
    with _db() as conn:
        for r in conn.execute(sql, args).fetchall():
            out.setdefault(r["item_id"], []).append({
                "id": r["id"], "label": r["label"] or "",
                "amount": _int(r["amount"]), "price": _int(r["price"]),
                "is_active": bool(_int(r["is_active"], 1)),
            })
    return out


def _item(row, tiers: dict) -> dict:
    stock = _int(row["stock"], -1)
    return {
        "id": row["id"],
        "category_id": row["category_id"],
        "slug": row["slug"],
        "title": row["title"],
        "subtitle": row["subtitle"] or "",
        "description": row["description"] or "",
        "price": _int(row["price"]),
        "old_price": _int(row["old_price"]),
        "unit": row["unit"] or "عدد",
        "image": row["image"] or "",
        "badge": row["badge"] or "",
        "stock": stock,
        "delivery": row["delivery"] or "auto",
        "fields": _json_loads(row["fields"], []),
        "is_active": bool(_int(row["is_active"], 1)),
        "sort": _int(row["sort"]),
        "tiers": [
            t for t in tiers.get(row["id"], []) if t["is_active"]
        ],
    }


def _items(active_only: bool = True) -> list[dict]:
    sql = "SELECT * FROM items"
    if active_only:
        sql += " WHERE is_active = 1"
    sql += " ORDER BY category_id, sort, id"
    with _db() as conn:
        rows = conn.execute(sql).fetchall()
    tiers = _tiers([r["id"] for r in rows])
    return [_item(r, tiers) for r in rows]


def _order_public(row) -> dict:
    return {
        "id": row["id"],
        "code": row["code"],
        "game_id": row["game_id"] or "",
        "items": _json_loads(row["items"], []),
        "total": _int(row["total"]),
        "subtotal": _int(row["subtotal"]),
        "discount": _int(row["discount"]),
        "coupon": row["coupon"] or "",
        "status": row["status"] or "pending",
        "admin_note": row["admin_note"] or "",
        "created_at": row["created_at"] or "",
        "updated_at": row["updated_at"] or "",
        "fields": _json_loads(row["fields"], {}),
    }


# ---------------------------------------------------------------------------
# best combination (بهترین ترکیب بسته‌ها برای تعداد دلخواه کوین)
# ---------------------------------------------------------------------------
def best_combination(tiers: list[dict], amount: int):
    """ارزان‌ترین ترکیب بسته‌ها برای «amount». (None, None) اگر نشد."""
    if amount <= 0:
        return None, None
    sizes = []
    for t in tiers:
        size = _int(t.get("amount"))
        price = _int(t.get("price"))
        if size > 0 and price > 0:
            sizes.append((size, price))
    if not sizes:
        return None, None

    step = 0
    for size, _ in sizes:
        step = math.gcd(step, size) if step else size
    if step <= 0:
        return None, None
    if amount % step:
        return None, None

    target = amount // step
    if target > 20000:  # سقف امن برای اینکه محاسبه کند نشود
        return None, None

    inf = float("inf")
    dp = [inf] * (target + 1)
    pick = [None] * (target + 1)
    dp[0] = 0
    for need in range(1, target + 1):
        for size, price in sizes:
            unit = size // step
            if unit <= need and dp[need - unit] + price < dp[need]:
                dp[need] = dp[need - unit] + price
                pick[need] = (size, price)
    if dp[target] == inf:
        return None, None

    counts: dict = {}
    need = target
    while need > 0 and pick[need]:
        size, price = pick[need]
        counts[(size, price)] = counts.get((size, price), 0) + 1
        need -= size // step
    parts = [
        {"size": size, "price": price, "qty": qty}
        for (size, price), qty in sorted(counts.items(), key=lambda kv: -kv[0][0])
    ]
    return int(dp[target]), parts


# ---------------------------------------------------------------------------
# admin token
# ---------------------------------------------------------------------------
def _secret() -> bytes:
    raw = _env("SHOP_SECRET", "")
    if raw:
        return raw.encode("utf-8")
    base = _env("BOT_TOKEN", "") or "counter-shop"
    return hashlib.sha256(("shop-token:" + base).encode("utf-8")).digest()


def _token(tg_id: int, ttl: int = 86400 * 3) -> str:
    exp = int(time.time()) + ttl
    msg = f"{tg_id}:{exp}".encode("utf-8")
    sig = hmac.new(_secret(), msg, hashlib.sha256).hexdigest()[:32]
    return f"{tg_id}.{exp}.{sig}"


def _token_ok(token: str) -> int:
    """آیدی ادمینِ توکن را برمی‌گرداند، یا 0."""
    try:
        tg_id_s, exp_s, sig = str(token or "").split(".", 2)
        tg_id, exp = int(tg_id_s), int(exp_s)
    except Exception:
        return 0
    if exp < int(time.time()):
        return 0
    expect = hmac.new(_secret(), f"{tg_id}:{exp}".encode("utf-8"),
                      hashlib.sha256).hexdigest()[:32]
    return tg_id if hmac.compare_digest(expect, sig) else 0


def _admin_guard(body: dict):
    """(ok, error_response) — توکن پنل را بررسی می‌کند."""
    token = str(body.get("token") or "")
    tg_id = _token_ok(token)
    if not tg_id:
        return False, ({"ok": False, "error": "token"}, 401)
    owner = _admin_id()
    if owner and tg_id != owner:
        return False, ({"ok": False, "error": "forbidden"}, 403)
    return True, None


# ---------------------------------------------------------------------------
# telegram notification
# ---------------------------------------------------------------------------
def _notify(text: str) -> None:
    """پیام به ادمین در تلگرام؛ هر خطایی بی‌صدا رد می‌شود."""
    token = _env("BOT_TOKEN", "")
    chat_id = _admin_id()
    if not token or not chat_id:
        return
    try:
        import urllib.parse
        import urllib.request
        data = urllib.parse.urlencode({
            "chat_id": chat_id, "text": text,
            "parse_mode": "HTML", "disable_web_page_preview": "true",
        }).encode("utf-8")
        req = urllib.request.Request(
            f"https://api.telegram.org/bot{token}/sendMessage", data=data
        )
        urllib.request.urlopen(req, timeout=6).read()
    except Exception:
        pass


def _money(value: int) -> str:
    return f"{_int(value):,}".replace(",", "٬")


# ---------------------------------------------------------------------------
# public API
# ---------------------------------------------------------------------------
def _api_bootstrap(body: dict):
    ensure()
    settings = _settings()
    return {
        "ok": True,
        "settings": settings,
        "categories": _categories(),
        "items": _items(),
    }, 200


def _api_item(body: dict):
    ensure()
    slug = str(body.get("slug") or "").strip()
    item_id = _int(body.get("id"))
    with _db() as conn:
        if slug:
            row = conn.execute("SELECT * FROM items WHERE slug = ?", (slug,)).fetchone()
        else:
            row = conn.execute("SELECT * FROM items WHERE id = ?", (item_id,)).fetchone()
    if not row or not _int(row["is_active"], 1):
        return {"ok": False, "error": "not_found"}, 404
    tiers = _tiers([row["id"]])
    return {"ok": True, "item": _item(row, tiers)}, 200


def _api_quote(body: dict):
    ensure()
    item_id = _int(body.get("item_id"))
    amount = _int(body.get("amount"))
    if not item_id:
        return {"ok": False, "error": "item_id"}, 400
    tiers = _tiers([item_id]).get(item_id, [])
    price, parts = best_combination(tiers, amount)
    if price is None:
        return {"ok": False, "error": "combination", "parts": []}, 200
    return {"ok": True, "amount": amount, "price": price, "parts": parts}, 200


def _api_coupon(body: dict):
    ensure()
    code = str(body.get("code") or "").strip().upper()
    if not code:
        return {"ok": False, "error": "code"}, 400
    with _db() as conn:
        row = conn.execute("SELECT * FROM coupons WHERE code = ?", (code,)).fetchone()
    if not row or not _int(row["is_active"], 1):
        return {"ok": False, "error": "not_found"}, 200
    used, limit = _int(row["used"]), _int(row["max_uses"])
    if limit and used >= limit:
        return {"ok": False, "error": "used_up"}, 200
    exp = row["expires_at"] or ""
    if exp and exp < _now():
        return {"ok": False, "error": "expired"}, 200
    return {"ok": True, "code": row["code"], "percent": _int(row["percent"])}, 200


def _api_orders(body: dict):
    ensure()
    user, reason, _signed = _auth_user(body)
    if not user:
        return {"ok": False, "error": "auth", "reason": reason}, 401
    tg_id = _int(user.get("id"))
    with _db() as conn:
        rows = conn.execute(
            "SELECT * FROM orders WHERE tg_user_id = ? ORDER BY id DESC LIMIT 50",
            (tg_id,),
        ).fetchall()
    return {"ok": True, "orders": [_order_public(r) for r in rows]}, 200


def _api_track(body: dict):
    ensure()
    code = str(body.get("code") or "").strip().upper()
    if not code:
        return {"ok": False, "error": "code"}, 400
    with _db() as conn:
        row = conn.execute("SELECT * FROM orders WHERE code = ?", (code,)).fetchone()
    if not row:
        return {"ok": False, "error": "not_found"}, 404
    data = _order_public(row)
    data.pop("admin_note", None)
    return {"ok": True, "order": data}, 200


def _new_code(conn) -> str:
    alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
    for _ in range(20):
        raw = os.urandom(6)
        code = "CF-" + "".join(alphabet[b % len(alphabet)] for b in raw)
        if not conn.execute("SELECT 1 FROM orders WHERE code = ?", (code,)).fetchone():
            return code
    return "CF-" + hashlib.sha1(os.urandom(12)).hexdigest()[:8].upper()


def _api_order(body: dict):
    ensure()
    user, reason, _signed = _auth_user(body)
    if not user:
        return {"ok": False, "error": "auth", "reason": reason}, 401
    tg_id = _int(user.get("id"))
    if not tg_id:
        return {"ok": False, "error": "auth", "reason": "no_user"}, 401

    lines_in = body.get("items")
    if not isinstance(lines_in, list) or not lines_in:
        return {"ok": False, "error": "items"}, 400
    if len(lines_in) > 20:
        return {"ok": False, "error": "too_many"}, 400

    game_fields = body.get("fields")
    if not isinstance(game_fields, dict):
        game_fields = {}
    safe_fields = {str(k)[:32]: str(v)[:120] for k, v in list(game_fields.items())[:20]}

    min_order = _int(_settings().get("min_order"), 0)
    lines: list[dict] = []
    subtotal = 0
    with _db() as conn:
        items_map = {
            r["id"]: r for r in conn.execute("SELECT * FROM items").fetchall()
        }
        for raw in lines_in:
            if not isinstance(raw, dict):
                return {"ok": False, "error": "items"}, 400
            item = items_map.get(_int(raw.get("item_id")))
            if not item or not _int(item["is_active"], 1):
                return {"ok": False, "error": "item_not_found"}, 400
            qty = max(1, min(99, _int(raw.get("qty"), 1)))
            tier = None
            tier_id = _int(raw.get("tier_id"))
            if tier_id:
                tier = conn.execute(
                    "SELECT * FROM tiers WHERE id = ? AND item_id = ? AND is_active = 1",
                    (tier_id, item["id"]),
                ).fetchone()
                if not tier:
                    return {"ok": False, "error": "tier_not_found"}, 400

            # «تعداد دلخواه»: قیمت همیشه روی سرور از روی بسته‌ها حساب می‌شود،
            # هرگز از ورودی کاربر پذیرفته نمی‌شود.
            custom_amount = 0
            if not tier:
                custom_amount = max(0, _int(raw.get("amount")))
            if custom_amount:
                rows = conn.execute(
                    "SELECT * FROM tiers WHERE item_id = ? AND is_active = 1", (item["id"],)
                ).fetchall()
                item_tiers = [
                    {"amount": _int(r["amount"]), "price": _int(r["price"])} for r in rows
                ]
                combo_price, _parts = best_combination(item_tiers, custom_amount)
                if combo_price is None:
                    return {"ok": False, "error": "combination", "item": item["title"]}, 400
                unit_price = combo_price
            else:
                unit_price = _int(tier["price"]) if tier else _int(item["price"])
            if unit_price <= 0:
                return {"ok": False, "error": "price"}, 400
            stock = _int(item["stock"], -1)
            if stock >= 0 and qty > stock:
                return {"ok": False, "error": "stock", "item": item["title"]}, 400
            total = unit_price * qty
            subtotal += total
            lines.append({
                "item_id": item["id"],
                "slug": item["slug"],
                "title": item["title"],
                "delivery": item["delivery"] or "auto",
                "tier_id": _int(tier["id"]) if tier else 0,
                "tier_label": (tier["label"] or "") if tier else "",
                "amount": custom_amount or (_int(tier["amount"]) if tier else 0),
                "qty": qty,
                "unit_price": unit_price,
                "total": total,
            })

        coupon_code = ""
        discount = 0
        raw_coupon = str(body.get("coupon") or "").strip().upper()
        if raw_coupon:
            crow = conn.execute(
                "SELECT * FROM coupons WHERE code = ? AND is_active = 1", (raw_coupon,)
            ).fetchone()
            if crow:
                limit = _int(crow["max_uses"])
                expired = (crow["expires_at"] or "") and crow["expires_at"] < _now()
                if (not limit or _int(crow["used"]) < limit) and not expired:
                    percent = max(0, min(90, _int(crow["percent"])))
                    discount = (subtotal * percent) // 100
                    coupon_code = crow["code"]
        total = max(0, subtotal - discount)
        if min_order and total < min_order:
            return {"ok": False, "error": "min_order", "min": min_order}, 400

        game_id = str(body.get("game_id") or safe_fields.get("game_id") or "").strip()[:40]
        code = _new_code(conn)
        conn.execute(
            "INSERT INTO orders (code, tg_user_id, tg_username, tg_name, game_id, fields, "
            " items, subtotal, discount, total, coupon, status, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'pending', ?, ?)",
            (
                code, tg_id,
                str(user.get("username") or "")[:64],
                str(user.get("first_name") or "")[:64],
                game_id,
                json.dumps(safe_fields, ensure_ascii=False),
                json.dumps(lines, ensure_ascii=False),
                subtotal, discount, total, coupon_code, _now(), _now(),
            ),
        )
        for line in lines:
            conn.execute(
                "UPDATE items SET stock = stock - ? WHERE id = ? AND stock >= 0",
                (line["qty"], line["item_id"]),
            )
        if coupon_code:
            conn.execute("UPDATE coupons SET used = used + 1 WHERE code = ?", (coupon_code,))

    titles = "، ".join(f"{l['title']}{(' (' + l['tier_label'] + ')') if l['tier_label'] else ''}"
                       f" ×{l['qty']}" for l in lines)
    _notify(
        f"🛒 سفارش جدید <b>{code}</b>\n"
        f"کاربر: {user.get('first_name') or ''} @{user.get('username') or '—'}\n"
        f"آیدی بازی: <code>{game_id or '—'}</code>\n"
        f"اقلام: {titles}\n"
        f"مبلغ: {_money(total)} تومان"
    )
    return {"ok": True, "code": code, "total": total, "discount": discount}, 200


# ---------------------------------------------------------------------------
# admin API
# ---------------------------------------------------------------------------
def _api_admin_login(body: dict):
    ensure()
    user, reason, _signed = _auth_user(body)
    tg_id = _int(user.get("id")) if user else 0
    owner = _admin_id()
    if tg_id and owner and tg_id == owner:
        return {"ok": True, "token": _token(tg_id), "tg_id": tg_id, "via": "telegram"}, 200
    password = str(body.get("password") or "")
    expect = _env("SHOP_ADMIN_PASSWORD", "")
    if expect and password and hmac.compare_digest(
        password.encode("utf-8"), expect.encode("utf-8")
    ):
        return {"ok": True, "token": _token(owner or tg_id or 1), "tg_id": owner, "via": "password"}, 200
    return {"ok": False, "error": "denied", "reason": reason, "admin": bool(owner)}, 401


def _api_admin_overview(body: dict):
    ok, err = _admin_guard(body)
    if not ok:
        return err
    ensure()
    with _db() as conn:
        def one(sql, args=()):
            row = conn.execute(sql, args).fetchone()
            return _int(row[0]) if row else 0

        pending = one("SELECT COUNT(*) FROM orders WHERE status = 'pending'")
        delivered = one("SELECT COUNT(*) FROM orders WHERE status = 'delivered'")
        revenue = one("SELECT COALESCE(SUM(total), 0) FROM orders WHERE status IN ('confirmed', 'delivered')")
        orders = one("SELECT COUNT(*) FROM orders")
        items = one("SELECT COUNT(*) FROM items")
        customers = one("SELECT COUNT(DISTINCT tg_user_id) FROM orders")
        recent = conn.execute(
            "SELECT * FROM orders ORDER BY id DESC LIMIT 8"
        ).fetchall()
    return {
        "ok": True,
        "stats": {
            "pending": pending, "delivered": delivered, "revenue": revenue,
            "orders": orders, "items": items, "customers": customers,
        },
        "recent": [_order_public(r) for r in recent],
    }, 200


def _api_admin_data(body: dict):
    ok, err = _admin_guard(body)
    if not ok:
        return err
    ensure()
    status = str(body.get("status") or "")
    sql = "SELECT * FROM orders"
    args: tuple = ()
    if status in STATUSES:
        sql += " WHERE status = ?"
        args = (status,)
    sql += " ORDER BY id DESC LIMIT 300"
    with _db() as conn:
        orders = conn.execute(sql, args).fetchall()
        coupons = conn.execute("SELECT * FROM coupons ORDER BY id DESC").fetchall()
    return {
        "ok": True,
        "settings": _settings(),
        "categories": _categories(active_only=False),
        "items": _items(active_only=False),
        "orders": [_order_public(r) for r in orders],
        "coupons": [
            {
                "id": c["id"], "code": c["code"], "percent": _int(c["percent"]),
                "max_uses": _int(c["max_uses"]), "used": _int(c["used"]),
                "is_active": bool(_int(c["is_active"], 1)),
                "expires_at": c["expires_at"] or "",
            }
            for c in coupons
        ],
    }, 200


def _api_admin_item_save(body: dict):
    ok, err = _admin_guard(body)
    if not ok:
        return err
    ensure()
    raw = body.get("item")
    if not isinstance(raw, dict):
        return {"ok": False, "error": "item"}, 400
    item_id = _int(raw.get("id"))
    title = str(raw.get("title") or "").strip()[:120]
    if not title:
        return {"ok": False, "error": "title"}, 400
    slug = _slug(raw.get("slug") or title, "")
    if not slug:
        slug = "item-" + hashlib.sha1(os.urandom(8)).hexdigest()[:6]
    fields = raw.get("fields")
    if not isinstance(fields, list):
        fields = []
    clean_fields = []
    for f in fields[:12]:
        if not isinstance(f, dict):
            continue
        key = _slug(f.get("key") or f.get("label") or "", "")
        if not key:
            key = "field" + str(len(clean_fields) + 1)
        clean_fields.append({
            "key": key,
            "label": str(f.get("label") or key)[:80],
            "type": "number" if f.get("type") == "number" else "text",
            "required": bool(f.get("required")),
            "hint": str(f.get("hint") or "")[:120],
        })
    delivery = raw.get("delivery") if raw.get("delivery") in DELIVERY else "auto"
    values = (
        _int(raw.get("category_id")),
        slug,
        title,
        str(raw.get("subtitle") or "")[:160],
        str(raw.get("description") or "")[:4000],
        max(0, _int(raw.get("price"))),
        max(0, _int(raw.get("old_price"))),
        str(raw.get("unit") or "عدد")[:24],
        str(raw.get("image") or "")[:300],
        str(raw.get("badge") or "")[:24],
        _int(raw.get("stock"), -1),
        delivery,
        json.dumps(clean_fields, ensure_ascii=False),
        1 if raw.get("is_active") in (1, True, "1", "true") else 0,
        _int(raw.get("sort")),
    )

    # بسته‌ها یک‌جا جایگزین می‌شوند: هر بسته‌ای که در فرم نمانده باشد حذف می‌شود
    rows_in = raw.get("tiers")
    clean_tiers = []
    if isinstance(rows_in, list):
        for t in rows_in[:60]:
            if not isinstance(t, dict):
                continue
            price = max(0, _int(t.get("price")))
            if price <= 0:
                continue
            clean_tiers.append((
                str(t.get("label") or "")[:80], max(0, _int(t.get("amount"))), price,
                1 if t.get("is_active") in (1, True, "1", "true", None) else 0,
            ))

    with _db() as conn:
        if item_id:
            conn.execute(
                "UPDATE items SET category_id = ?, slug = ?, title = ?, subtitle = ?, "
                " description = ?, price = ?, old_price = ?, unit = ?, image = ?, badge = ?, "
                " stock = ?, delivery = ?, fields = ?, is_active = ?, sort = ? WHERE id = ?",
                values + (item_id,),
            )
        else:
            cur = conn.execute(
                "INSERT INTO items (category_id, slug, title, subtitle, description, price, "
                " old_price, unit, image, badge, stock, delivery, fields, is_active, sort, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                values + (_now(),),
            )
            item_id = cur.lastrowid
        if isinstance(rows_in, list):
            conn.execute("DELETE FROM tiers WHERE item_id = ?", (item_id,))
            for i, (label, amount, price, active) in enumerate(clean_tiers, start=1):
                conn.execute(
                    "INSERT INTO tiers (item_id, label, amount, price, is_active, sort) "
                    "VALUES (?, ?, ?, ?, ?, ?)",
                    (item_id, label, amount, price, active, i),
                )
    return {"ok": True, "id": item_id, "slug": slug}, 200


def _api_admin_item_delete(body: dict):
    ok, err = _admin_guard(body)
    if not ok:
        return err
    item_id = _int(body.get("id"))
    if not item_id:
        return {"ok": False, "error": "id"}, 400
    with _db() as conn:
        conn.execute("DELETE FROM tiers WHERE item_id = ?", (item_id,))
        conn.execute("DELETE FROM items WHERE id = ?", (item_id,))
    return {"ok": True}, 200


def _api_admin_category_save(body: dict):
    ok, err = _admin_guard(body)
    if not ok:
        return err
    ensure()
    raw = body.get("category")
    if not isinstance(raw, dict):
        return {"ok": False, "error": "category"}, 400
    title = str(raw.get("title") or "").strip()[:80]
    if not title:
        return {"ok": False, "error": "title"}, 400
    slug = _slug(raw.get("slug") or title, "")
    if not slug:
        slug = "cat-" + hashlib.sha1(os.urandom(8)).hexdigest()[:6]
    values = (
        slug, title, str(raw.get("subtitle") or "")[:160],
        str(raw.get("icon") or "")[:24], _int(raw.get("sort")),
        1 if raw.get("is_active") in (1, True, "1", "true") else 0,
    )
    cat_id = _int(raw.get("id"))
    with _db() as conn:
        if cat_id:
            conn.execute(
                "UPDATE categories SET slug = ?, title = ?, subtitle = ?, icon = ?, "
                " sort = ?, is_active = ? WHERE id = ?",
                values + (cat_id,),
            )
        else:
            cur = conn.execute(
                "INSERT INTO categories (slug, title, subtitle, icon, sort, is_active) "
                "VALUES (?, ?, ?, ?, ?, ?)", values,
            )
            cat_id = cur.lastrowid
    return {"ok": True, "id": cat_id}, 200


def _api_admin_category_delete(body: dict):
    ok, err = _admin_guard(body)
    if not ok:
        return err
    cat_id = _int(body.get("id"))
    if not cat_id:
        return {"ok": False, "error": "id"}, 400
    with _db() as conn:
        conn.execute("DELETE FROM categories WHERE id = ?", (cat_id,))
        conn.execute("UPDATE items SET category_id = 0 WHERE category_id = ?", (cat_id,))
    return {"ok": True}, 200


def _api_admin_tier_save(body: dict):
    ok, err = _admin_guard(body)
    if not ok:
        return err
    ensure()
    raw = body.get("tier")
    if not isinstance(raw, dict):
        return {"ok": False, "error": "tier"}, 400
    item_id = _int(raw.get("item_id"))
    price = _int(raw.get("price"))
    if not item_id or price < 0:
        return {"ok": False, "error": "tier"}, 400
    values = (
        item_id, str(raw.get("label") or "")[:80], max(0, _int(raw.get("amount"))),
        price, 1 if raw.get("is_active") in (1, True, "1", "true") else 0,
        _int(raw.get("sort")),
    )
    tier_id = _int(raw.get("id"))
    with _db() as conn:
        if tier_id:
            conn.execute(
                "UPDATE tiers SET item_id = ?, label = ?, amount = ?, price = ?, "
                " is_active = ?, sort = ? WHERE id = ?",
                values + (tier_id,),
            )
        else:
            cur = conn.execute(
                "INSERT INTO tiers (item_id, label, amount, price, is_active, sort) "
                "VALUES (?, ?, ?, ?, ?, ?)", values,
            )
            tier_id = cur.lastrowid
    return {"ok": True, "id": tier_id}, 200


def _api_admin_tier_delete(body: dict):
    ok, err = _admin_guard(body)
    if not ok:
        return err
    tier_id = _int(body.get("id"))
    if not tier_id:
        return {"ok": False, "error": "id"}, 400
    with _db() as conn:
        conn.execute("DELETE FROM tiers WHERE id = ?", (tier_id,))
    return {"ok": True}, 200


def _api_admin_order_status(body: dict):
    ok, err = _admin_guard(body)
    if not ok:
        return err
    order_id = _int(body.get("id"))
    status = str(body.get("status") or "")
    if not order_id or status not in STATUSES:
        return {"ok": False, "error": "status"}, 400
    note = str(body.get("admin_note") or "")[:500]
    delivered_now = False
    with _db() as conn:
        row = conn.execute("SELECT * FROM orders WHERE id = ?", (order_id,)).fetchone()
        if not row:
            return {"ok": False, "error": "not_found"}, 404
        lines = _json_loads(row["items"], [])
        # تحویل خودکار: با تأیید پرداخت، سفارشِ همه‌اتوماتیک خودش تحویل می‌شود
        if status == "confirmed" and lines and all(
            (l.get("delivery") or "auto") == "auto" for l in lines if isinstance(l, dict)
        ):
            status = "delivered"
            delivered_now = True
        conn.execute(
            "UPDATE orders SET status = ?, admin_note = ?, updated_at = ? WHERE id = ?",
            (status, note, _now(), order_id),
        )
    if delivered_now:
        _notify(
            f"✅ سفارش <b>{row['code']}</b> تحویل شد.\n"
            f"آیدی بازی: <code>{row['game_id'] or '—'}</code>"
        )
    return {"ok": True, "status": status, "auto_delivered": delivered_now}, 200


def _api_admin_coupon_save(body: dict):
    ok, err = _admin_guard(body)
    if not ok:
        return err
    ensure()
    raw = body.get("coupon")
    if not isinstance(raw, dict):
        return {"ok": False, "error": "coupon"}, 400
    code = str(raw.get("code") or "").strip().upper()[:24]
    if not code:
        return {"ok": False, "error": "code"}, 400
    values = (
        code, max(0, min(90, _int(raw.get("percent")))),
        max(0, _int(raw.get("max_uses"))),
        1 if raw.get("is_active") in (1, True, "1", "true") else 0,
        str(raw.get("expires_at") or "")[:19],
    )
    coupon_id = _int(raw.get("id"))
    with _db() as conn:
        if coupon_id:
            conn.execute(
                "UPDATE coupons SET code = ?, percent = ?, max_uses = ?, "
                " is_active = ?, expires_at = ? WHERE id = ?",
                values + (coupon_id,),
            )
        else:
            cur = conn.execute(
                "INSERT INTO coupons (code, percent, max_uses, is_active, expires_at) "
                "VALUES (?, ?, ?, ?, ?)", values,
            )
            coupon_id = cur.lastrowid
    return {"ok": True, "id": coupon_id}, 200


def _api_admin_coupon_delete(body: dict):
    ok, err = _admin_guard(body)
    if not ok:
        return err
    coupon_id = _int(body.get("id"))
    if not coupon_id:
        return {"ok": False, "error": "id"}, 400
    with _db() as conn:
        conn.execute("DELETE FROM coupons WHERE id = ?", (coupon_id,))
    return {"ok": True}, 200


def _api_admin_settings_save(body: dict):
    ok, err = _admin_guard(body)
    if not ok:
        return err
    ensure()
    raw = body.get("settings")
    if not isinstance(raw, dict):
        return {"ok": False, "error": "settings"}, 400
    saved = {}
    with _db() as conn:
        for key in SAFE_SETTINGS:
            if key not in raw:
                continue
            value = str(raw.get(key) or "")[:4000]
            conn.execute(
                "INSERT INTO settings (k, v) VALUES (?, ?) "
                "ON CONFLICT(k) DO UPDATE SET v = excluded.v", (key, value),
            )
            saved[key] = value
    return {"ok": True, "saved": saved}, 200


HANDLERS = {
    "/api/shop/bootstrap": _api_bootstrap,
    "/api/shop/item": _api_item,
    "/api/shop/quote": _api_quote,
    "/api/shop/coupon": _api_coupon,
    "/api/shop/order": _api_order,
    "/api/shop/orders": _api_orders,
    "/api/shop/track": _api_track,
    "/api/admin/login": _api_admin_login,
    "/api/admin/overview": _api_admin_overview,
    "/api/admin/data": _api_admin_data,
    "/api/admin/item_save": _api_admin_item_save,
    "/api/admin/item_delete": _api_admin_item_delete,
    "/api/admin/category_save": _api_admin_category_save,
    "/api/admin/category_delete": _api_admin_category_delete,
    "/api/admin/tier_save": _api_admin_tier_save,
    "/api/admin/tier_delete": _api_admin_tier_delete,
    "/api/admin/order_status": _api_admin_order_status,
    "/api/admin/coupon_save": _api_admin_coupon_save,
    "/api/admin/coupon_delete": _api_admin_coupon_delete,
    "/api/admin/settings_save": _api_admin_settings_save,
}


def handles(path: str) -> bool:
    return path in HANDLERS


def handle(path: str, body: dict):
    fn = HANDLERS.get(path)
    if not fn:
        return {"ok": False, "error": "unknown"}, 404
    return fn(body)


def _base_url(host: str) -> str:
    url = _env("SHOP_URL", "").strip().rstrip("/")
    if url:
        return url
    h = (host or "").strip()
    return ("https://" + h) if h else ""


def _fa(value: int) -> str:
    return f"{_int(value):,}".replace(",", "٬")


def _h(text) -> str:
    """escape برای HTML"""
    return html.escape(str(text or ""), quote=True)


def lowest(item: dict) -> int:
    """ارزان‌ترین قیمت یک محصول (بسته‌ها یا قیمت پایه)."""
    prices = [t.get("price", 0) for t in (item.get("tiers") or [])]
    if not prices:
        prices = [item.get("price", 0)]
    prices = [p for p in prices if p > 0]
    return min(prices) if prices else 0


def _seo(path: str, host: str):
    """(seo_head, prerender_html, status) برای یک مسیر فروشگاه.

    صفحه برای گوگل از سمت سرور هم تگ و متن دارد؛ جاوااسکریپت بعد از
    بالا آمدن همان محتوا را زنده و تعاملی می‌کند."""
    ensure()
    base = _base_url(host)
    settings = _settings()
    brand = settings.get("shop_title") or "کانتر شاپ"

    rest = path[len("/shop"):] if path.startswith("/shop") else "/"
    rest = rest.rstrip("/") or "/"

    title = brand + " | فروشگاه کوین، اسکین و پاس"
    desc = settings.get("shop_tagline") or ""
    canonical = base + "/shop/" if base else "/shop/"
    robots = ""
    body = ""
    status = "200 OK"
    extra = ""

    def head_for(t, d, url, is_product=False, extra_ld=""):
        out = [
            f"<title>{_h(t)}</title>",
            f'<meta name="description" content="{_h(d)}">',
            f'<link rel="canonical" href="{_h(url)}">',
            f'<meta property="og:type" content="{"product" if is_product else "website"}">',
            f'<meta property="og:title" content="{_h(t)}">',
            f'<meta property="og:description" content="{_h(d)}">',
            f'<meta property="og:url" content="{_h(url)}">',
            f'<meta property="og:site_name" content="{_h(brand)}">',
            f'<meta property="og:locale" content="fa_IR">',
            '<meta name="twitter:card" content="summary_large_image">',
            robots,
        ]
        if extra_ld:
            out.append(extra_ld)
        return "\n".join(x for x in out if x)

    if rest.startswith("/p/"):
        slug = rest[len("/p/"):]
        with _db() as conn:
            row = conn.execute("SELECT * FROM items WHERE slug = ?", (slug,)).fetchone()
        if not row or not _int(row["is_active"], 1):
            status = "404 Not Found"
            robots = '<meta name="robots" content="noindex">'
            body = '<div class="wrap"><div class="empty" style="margin-top:30px"><b>محصول پیدا نشد</b></div></div>'
            return head_for("محصول پیدا نشد | " + brand, "این محصول وجود ندارد.", base + path), body, status
        item = _item(row, _tiers([row["id"]]))
        low = lowest(item)
        title = f"{item['title']} — خرید با تحویل آنی | {brand}"
        desc = (item["subtitle"] or item["description"] or f"خرید {item['title']}")[:155]
        canonical = base + "/shop/p/" + item["slug"]
        ld = json.dumps({
            "@context": "https://schema.org",
            "@type": "Product",
            "name": item["title"],
            "description": (item["description"] or item["subtitle"])[:300],
            **({"image": item["image"]} if item["image"] else {}),
            "brand": {"@type": "Brand", "name": brand},
            "offers": {
                "@type": "Offer",
                "url": canonical,
                "priceCurrency": "IRR",
                "price": low * 10,          # ریال؛ قیمت‌ها به تومان ثبت می‌شوند
                "availability": "https://schema.org/InStock" if item["stock"] != 0
                else "https://schema.org/OutOfStock",
            },
        }, ensure_ascii=False)
        extra = f'<script type="application/ld+json">{ld.replace("</", "<\\/")}</script>'
        tiers_html = "".join(
            f"<li>{_h(t['label'] or _fa(t['amount']))} — {_fa(t['price'])} تومان</li>"
            for t in item["tiers"]
        )
        body = (
            '<div class="wrap"><div class="crumb"><a href="/shop/">خانه</a> / '
            f"<span>{_h(item['title'])}</span></div>"
            f"<h1>{_h(item['title'])}</h1>"
            f"<p>{_h(item['subtitle'] or '')}</p>"
            f"<p>قیمت از {_fa(low)} تومان</p>"
            + (f"<p>{_h(item['description'])}</p>" if item["description"] else "")
            + (f"<ul>{tiers_html}</ul>" if tiers_html else "")
            + "</div>"
        )
        return head_for(title, desc, canonical, True, extra), body, status

    if rest.startswith("/c/"):
        slug = rest[len("/c/"):]
        with _db() as conn:
            row = conn.execute("SELECT * FROM categories WHERE slug = ?", (slug,)).fetchone()
        if not row or not _int(row["is_active"], 1):
            status = "404 Not Found"
            robots = '<meta name="robots" content="noindex">'
            body = '<div class="wrap"><div class="empty" style="margin-top:30px"><b>دسته پیدا نشد</b></div></div>'
            return head_for("دسته پیدا نشد | " + brand, "این دسته وجود ندارد.", base + path), body, status
        cat = row
        items = [i for i in _items() if i["category_id"] == cat["id"]]
        title = f"{cat['title']} — {brand}"
        desc = (cat["subtitle"] or f"خرید {cat['title']} از {brand}")[:155]
        canonical = base + "/shop/c/" + cat["slug"]
        cards = "".join(
            f'<li><a href="/shop/p/{_h(i["slug"])}" data-link>{_h(i["title"])}</a> — '
            + f'{_fa(lowest(i))} تومان</li>'
            for i in items
        )
        body = (
            '<div class="wrap"><div class="crumb"><a href="/shop/">خانه</a> / '
            f"<span>{_h(cat['title'])}</span></div>"
            f"<h1>{_h(cat['title'])}</h1><p>{_h(cat['subtitle'] or '')}</p>"
            f"<ul>{cards}</ul></div>"
        )
        return head_for(title, desc, canonical), body, status

    if rest in ("/cart", "/orders", "/track"):
        robots = '<meta name="robots" content="noindex, follow">'
        titles = {"/cart": "سبد خرید", "/orders": "سفارش‌های من", "/track": "پیگیری سفارش"}
        body = f'<div class="wrap"><h1>{titles[rest]}</h1></div>'
        return head_for(f"{titles[rest]} | {brand}", desc, base + path), body, status

    if rest == "/rules":
        title = f"قوانین و شرایط | {brand}"
        canonical = base + "/shop/rules"
        body = ('<div class="wrap"><h1>قوانین و شرایط</h1>'
                f'<p>{_h(settings.get("rules_text", ""))}</p></div>')
        return head_for(title, "قوانین خرید و تحویل سفارش.", canonical), body, status

    # خانه
    cats = _categories()
    items = _items()
    cheapest = 0
    for it in items:
        price = lowest(it)
        if price and (not cheapest or price < cheapest):
            cheapest = price
    ld = json.dumps({
        "@context": "https://schema.org",
        "@type": "OnlineStore",
        "name": brand,
        "description": desc,
        "url": base + "/shop/" if base else "/shop/",
        "currenciesAccepted": "IRR",
        "paymentAccepted": "کارت به کارت",
    }, ensure_ascii=False)
    cat_links = "".join(
        f'<li><a href="/shop/c/{_h(c["slug"])}" data-link>{_h(c["title"])}</a> — {_h(c["subtitle"])}</li>'
        for c in cats
    )
    item_links = "".join(
        f'<li><a href="/shop/p/{_h(i["slug"])}" data-link>{_h(i["title"])}</a> — '
        + f'{_fa(lowest(i))} تومان</li>'
        for i in items[:12]
    )
    body = (
        '<div class="wrap"><h1>' + _h(brand) + ' — فروشگاه کوین، اسکین و پاس</h1>'
        f"<p>{_h(desc)}</p>"
        + (f"<p>قیمت‌ها از {_fa(cheapest)} تومان شروع می‌شود.</p>" if cheapest else "")
        + f"<h2>دسته‌بندی‌ها</h2><ul>{cat_links}</ul>"
        + f"<h2>محصولات</h2><ul>{item_links}</ul></div>"
    )
    return head_for(brand + " | فروشگاه کوین، اسکین و پاس", desc, canonical, False,
                    f'<script type="application/ld+json">{ld.replace("</", "<\\/")}</script>'), body, status


def page(path: str, host: str):
    """(bytes, status) صفحهٔ HTML فروشگاه با تگ‌های سئو و متن پیش‌رندر."""
    try:
        shell = (WEB_DIR / "index.html").read_text(encoding="utf-8")
    except Exception:
        return b"not found", "404 Not Found"
    try:
        seo, body, status = _seo(path, host)
    except Exception:
        seo, body, status = "<title>کانتر شاپ</title>", "", "200 OK"
    out = shell.replace("<!--SEO-->", seo).replace("<!--PRERENDER-->", body)
    return out.encode("utf-8"), status


def robots(host: str) -> str:
    base = _base_url(host)
    return (
        "User-agent: *\n"
        "Allow: /\n"
        "Disallow: /admin\n"
        "Disallow: /api/\n"
        "Disallow: /shop/cart\n"
        "Disallow: /shop/orders\n"
        "Disallow: /shop/track\n"
        + (f"Sitemap: {base}/sitemap.xml\n" if base else "")
    )


def sitemap(host: str) -> str:
    ensure()
    base = _base_url(host)
    urls = [base + "/shop/", base + "/shop/rules"]
    for c in _categories():
        urls.append(base + "/shop/c/" + c["slug"])
    for i in _items():
        urls.append(base + "/shop/p/" + i["slug"])
    parts = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">',
    ]
    for u in urls:
        parts.append(f"<url><loc>{html.escape(u)}</loc></url>")
    parts.append("</urlset>")
    return "\n".join(parts)


def static_file(name: str):
    """(bytes, content-type) برای webapp/shop/<name>، یا None."""
    name = str(name or "").strip().replace("\\", "/").lstrip("/")
    if not name or "/" in name or name.startswith("."):
        return None
    target = (WEB_DIR / name).resolve()
    try:
        if not str(target).startswith(str(WEB_DIR.resolve())):
            return None
    except Exception:
        return None
    if not target.is_file():
        return None
    suffix = target.suffix.lower()
    ctype = {
        ".html": "text/html; charset=utf-8",
        ".css": "text/css; charset=utf-8",
        ".js": "application/javascript; charset=utf-8",
        ".json": "application/json; charset=utf-8",
        ".svg": "image/svg+xml",
        ".png": "image/png",
        ".jpg": "image/jpeg",
        ".webp": "image/webp",
        ".woff2": "font/woff2",
        ".ico": "image/x-icon",
    }.get(suffix) or "application/octet-stream"
    return target.read_bytes(), ctype
