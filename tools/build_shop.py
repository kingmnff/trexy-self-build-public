#!/usr/bin/env python3
"""ساخت ZIP نسخهٔ مستقل کانتر شاپ (بدون ربات TREXY SELF).

خروجی: COUNTER_SHOP.zip در ریشهٔ مخزن؛ محتوایش Application root اپ پایتونی cPanel است:

    passenger_wsgi.py   (همان shop_wsgi.py)
    shop.py
    webapp/shop/...
    .env.example

اجرا:  python3 tools/build_shop.py
"""
from __future__ import annotations

import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
KING = ROOT / "src" / "KING_SELF"
OUT = ROOT / "COUNTER_SHOP.zip"

ENV_EXAMPLE = """\
# کانتر شاپ — این فایل را به .env تغییر نام بده و مقدارها را پر کن.

# تلگرام: اعتبارسنجی initData فروشگاه + اعلان سفارش به ادمین
BOT_TOKEN=
ADMIN_ID=

# ورود پنل (/admin): رمز برای وقتی بیرون تلگرام باز می‌کنی
SHOP_ADMIN_PASSWORD=
SHOP_SECRET=

# آدرس و دامنهٔ فروشگاه (برای canonical و sitemap.xml)
SHOP_URL=https://counterflameshop.ir
SHOP_HOSTS=counterflameshop.ir,www.counterflameshop.ir

# 0 یعنی فقط امضای تلگرام قبول شود (نه آیدی خوانده‌شده از صفحه)
WEBAPP_TRUST_UNSAFE=1
"""

FILES = (
    (KING / "shop.py", "shop.py"),
    (KING / "shop_wsgi.py", "passenger_wsgi.py"),
)


def main() -> int:
    static_dir = KING / "webapp" / "shop"
    missing = [str(src) for src, _ in FILES if not src.is_file()]
    if not static_dir.is_dir():
        missing.append(str(static_dir))
    if missing:
        print("missing:", ", ".join(missing))
        return 1

    with zipfile.ZipFile(OUT, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for src, name in FILES:
            z.write(src, name)
        for path in sorted(static_dir.rglob("*")):
            if path.is_dir() or path.name.startswith("."):
                continue
            if path.suffix == ".pyc":
                continue
            z.write(path, "webapp/shop/" + path.relative_to(static_dir).as_posix())
        z.writestr(".env.example", ENV_EXAMPLE)

    print(f"{OUT.relative_to(ROOT)}  ({OUT.stat().st_size / 1024:.0f} KB)")
    with zipfile.ZipFile(OUT) as z:
        for name in z.namelist():
            print("  " + name)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
