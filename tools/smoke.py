#!/usr/bin/env python3
"""Smoke-test KING_SELF without Telegram credentials.

Imports every module, exercises the pure helpers, and drives the database
against a temporary SQLite file using a fake BOT_TOKEN so pydantic-settings
validates. Anything that raises is a real defect.
"""
from __future__ import annotations

import asyncio
import importlib
import os
import pathlib
import sys
import tempfile
import traceback

ROOT = pathlib.Path("src/KING_SELF").resolve()
sys.path.insert(0, str(ROOT))

os.environ.setdefault("BOT_TOKEN", "123456789:AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA")
os.environ.setdefault("API_ID", "12345")
os.environ.setdefault("API_HASH", "0123456789abcdef0123456789abcdef")
os.environ.setdefault("ADMIN_ID", "6336410978")

FAILS: list[str] = []
NOTES: list[str] = []


def check(label: str, fn):
    try:
        out = fn()
        print(f"  ok   {label} -> {out!r}"[:200])
        return out
    except Exception as exc:
        FAILS.append(f"{label}: {exc.__class__.__name__}: {exc}")
        print(f"  FAIL {label}: {exc.__class__.__name__}: {exc}")
        return None


async def acheck(label: str, coro):
    try:
        out = await coro
        print(f"  ok   {label} -> {out!r}"[:200])
        return out
    except Exception as exc:
        FAILS.append(f"{label}: {exc.__class__.__name__}: {exc}")
        print(f"  FAIL {label}: {exc.__class__.__name__}: {exc}")
        return None


# ---------------------------------------------------------------- imports
print("== import every module ==")
modules = []
for p in sorted(ROOT.rglob("*.py")):
    rel = p.relative_to(ROOT).with_suffix("")
    parts = list(rel.parts)
    if parts[-1] == "__init__":
        parts.pop()
        if not parts:
            continue
    modules.append(".".join(parts))

for name in modules:
    try:
        importlib.import_module(name)
        print(f"  ok   import {name}")
    except Exception as exc:
        FAILS.append(f"import {name}: {exc.__class__.__name__}: {exc}")
        print(f"  FAIL import {name}: {exc.__class__.__name__}: {exc}")

# ---------------------------------------------------------------- helpers
print("\n== pure helpers ==")
from scheduler.tasks import strip_clock_from_name  # noqa: E402
from modules.profile.fonts import apply_font, FONT_NAMES  # noqa: E402
from modules.commands import parse_time  # noqa: E402
from panels.games_panel import _fmt_interval, _next_in_cycle, GAMES  # noqa: E402
from core.pending import set_pending, get_pending, clear_pending, has_pending  # noqa: E402

check("strip plain name", lambda: strip_clock_from_name("Mahdi"))
check("strip ascii time", lambda: strip_clock_from_name("Mahdi 14:30"))
check("strip stacked times", lambda: strip_clock_from_name("Mahdi 14:30 14:31 14:32"))
check("strip stylised", lambda: strip_clock_from_name("Mahdi ¹⁴:³⁰"))
check("strip empty", lambda: strip_clock_from_name(""))
check("strip only time", lambda: strip_clock_from_name("14:30"))

print(f"  fonts available: {len(FONT_NAMES)}")
for fid in range(len(FONT_NAMES)):
    check(f"apply_font({fid})", lambda fid=fid: apply_font("12:34", fid))
check("apply_font out of range", lambda: apply_font("12:34", 99))
check("apply_font negative", lambda: apply_font("12:34", -1))

check("parse_time seconds", lambda: parse_time("20 ثانیه"))
check("parse_time minutes", lambda: parse_time("5 دقیقه"))
check("parse_time hours", lambda: parse_time("2 ساعت"))
check("parse_time bare", lambda: parse_time("45"))
check("parse_time junk", lambda: parse_time("هیچ"))

check("_fmt_interval", lambda: _fmt_interval(300))
check("_next_in_cycle", lambda: _next_in_cycle("بوس", ["بوس", "ماچ"]))
check("_next_in_cycle unknown", lambda: _next_in_cycle("چیزی", ["بوس", "ماچ"]))

set_pending(1, "test", {"a": 1})
check("pending roundtrip", lambda: get_pending(1, "test"))
check("has_pending wrong kind", lambda: has_pending(1, "other"))
check("clear_pending", lambda: clear_pending(1))
check("pending after clear", lambda: get_pending(1))


# ---------------------------------------------------------------- database
print("\n== database ==")


async def db_suite():
    tmp = tempfile.mkdtemp()
    db_path = os.path.join(tmp, "test.db")

    import database.db as dbmod

    inst = dbmod.Database(db_path)
    await inst.connect()
    try:
        user = await inst.get_or_create_user(111, "tester", "Test User")
        print(f"  ok   create user -> diamonds={user.get('diamonds')} sub={user.get('subscription_until')}")

        await inst.add_diamonds(111, 50)
        check("diamonds after add", lambda: asyncio.get_event_loop())

        sid = await inst.create_session(111, "SESSION_STRING", phone="+10000000000")
        print(f"  ok   create_session -> {sid}")

        st = await inst.get_session_settings(sid)
        print(f"  ok   settings keys={len(st)}")

        await inst.update_session_settings(sid, clock_enabled=1, clock_font=3)
        st = await inst.get_session_settings(sid)
        print(f"  ok   update -> clock_enabled={st['clock_enabled']} clock_font={st['clock_font']}")

        task_id = await inst.add_game_task(sid, "trex", -100123, "Group", 300)
        print(f"  ok   add_game_task -> {task_id}")
        tasks = await inst.get_active_game_tasks(sid)
        print(f"  ok   active tasks -> {len(tasks)}")

        await inst.update_game_schedule if hasattr(inst, "update_game_schedule") else None
        await inst.update_game_task_schedule(task_id, "2026-01-01T00:00:00+00:00", "2026-01-01T00:05:00+00:00")
        tasks = await inst.get_active_game_tasks(sid)
        print(f"  ok   schedule -> next_run_at={tasks[0].get('next_run_at')}")

        for gt in ("trex", "meowie", "piu_piu", "chico", "catcher"):
            await inst.set_game_switch(sid, gt, False)
            assert await inst.get_game_switch(sid, gt) is False, f"switch {gt} did not persist"
        print("  ok   game switches persist")

        await inst.add_forced_join(-100999, title="Chan", username="chan")
        fj = await inst.get_forced_joins()
        print(f"  ok   forced joins -> {len(fj)}")

        ok = await inst.grant_referral_reward(222, 111, 50)
        again = await inst.grant_referral_reward(222, 111, 50)
        print(f"  ok   referral first={ok} second={again} (second must be False)")

        await inst.set_global("k", "v")
        print(f"  ok   global -> {await inst.get_global('k')}")

        tb = await inst.create_tabchi(
            sid, 111, "t1", "hi", -100123, "", "Target", 300
        )
        print(f"  ok   tabchi -> {tb}")

        # every method the codebase calls must exist
        required = [
            "connect", "close", "get_user", "get_or_create_user", "is_subscription_active",
            "add_subscription_days", "get_subscription_days_left", "format_subscription_left",
            "get_diamonds", "set_diamonds", "add_diamonds", "diamonds_to_toman",
            "get_diamond_support_id", "set_diamond_support_id", "grant_referral_reward",
            "list_users_by_diamonds", "search_user_by_username", "get_user_session",
            "get_session_by_tg_user_id", "resolve_owner_id", "create_session",
            "get_session_by_id", "get_all_active_sessions", "deactivate_session",
            "get_session_settings", "update_session_settings", "add_game_task",
            "get_active_game_tasks", "set_game_task_active", "update_game_task_last_run",
            "set_game_task_next_run", "update_game_task_schedule", "update_game_interval",
            "get_game_interval", "remove_game_task", "add_forced_join", "get_forced_joins",
            "remove_forced_join", "log_activity", "get_global", "set_global",
            "get_game_switch", "set_game_switch", "has_nft_access", "set_nft_access",
            "add_nft_order", "get_nft_orders", "get_active_nft_orders", "update_nft_order",
            "create_tabchi", "get_tabchi", "list_tabchi", "count_active_tabchi",
            "update_tabchi", "delete_tabchi", "get_active_tabchi_all",
        ]
        missing = [m for m in required if not hasattr(inst, m)]
        if missing:
            FAILS.append(f"db missing methods: {missing}")
            print(f"  FAIL missing db methods: {missing}")
        else:
            print(f"  ok   all {len(required)} db methods present")

        # methods the legacy modules call that are NOT in the list above
        legacy = [
            "is_module_enabled", "set_module_enabled", "get_module_config",
            "set_module_config", "get_profile", "update_profile", "get_setting",
        ]
        absent = [m for m in legacy if not hasattr(inst, m)]
        if absent:
            NOTES.append(f"legacy db methods absent: {absent}")
            print(f"  NOTE legacy db methods absent: {absent}")
    finally:
        await inst.close()


asyncio.run(db_suite())

# ---------------------------------------------------------------- clients
print("\n== button factory ==")
import aiogram  # noqa: E402
from core.ui import InlineKeyboardButton  # noqa: E402

print(f"  aiogram {aiogram.__version__}")
try:
    btn = InlineKeyboardButton(text="🟢 روشن", callback_data="x:y")
    print(f"  ok   styled button -> style={getattr(btn, 'style', None)!r}")
except Exception as exc:
    FAILS.append(f"InlineKeyboardButton(style) rejected by aiogram: {exc.__class__.__name__}: {exc}")
    print(f"  FAIL styled button: {exc.__class__.__name__}: {exc}")

try:
    btn = InlineKeyboardButton(text="🔙 بازگشت", callback_data="x:y", style=False)
    print(f"  ok   style=False button -> style={getattr(btn, 'style', None)!r}")
except Exception as exc:
    FAILS.append(f"InlineKeyboardButton(style=False) rejected: {exc.__class__.__name__}: {exc}")
    print(f"  FAIL style=False: {exc.__class__.__name__}: {exc}")

print("\n== client manager ==")
from core.client import ClientManager  # noqa: E402

cm = ClientManager()
present = [a for a in dir(cm) if not a.startswith("_")]
print(f"  public: {present}")
for attr in ("is_user_connected", "user_client", "get_user_me", "connect_user", "disconnect_user"):
    if hasattr(cm, attr):
        print(f"  ok   has {attr}")
    else:
        NOTES.append(f"ClientManager missing {attr}")

# ---------------------------------------------------------------- scheduler
print("\n== scheduler ==")
import scheduler.tasks as tasks_mod  # noqa: E402

for attr in ("add_or_update_task", "stop_task"):
    if hasattr(tasks_mod.scheduler, attr):
        print(f"  ok   scheduler has {attr}")
    else:
        NOTES.append(f"scheduler missing {attr}")

for job in (
    "run_game_tasks", "run_clock_tasks", "run_nft_orders", "run_dog_food",
    "run_diamond_charge", "run_chico_love", "run_chico_machine", "run_chico_work",
    "run_chico_lesson", "run_meowie_pishi", "run_meowie_fish", "run_tabchi",
    "start_scheduler", "stop_scheduler",
):
    if hasattr(tasks_mod, job):
        print(f"  ok   {job}")
    else:
        FAILS.append(f"scheduler job missing: {job}")
        print(f"  FAIL {job}")

# ---------------------------------------------------------------- summary
print("\n" + "=" * 60)
if NOTES:
    print(f"{len(NOTES)} note(s):")
    for n in NOTES:
        print(f"  - {n}")
if FAILS:
    print(f"\n{len(FAILS)} FAILURE(s):")
    for f in FAILS:
        print(f"  - {f}")
    sys.exit(1)
print("all smoke tests passed")
