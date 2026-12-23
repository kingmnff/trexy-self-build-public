#!/usr/bin/env python3
"""Fixed-operation process manager, intended to be invoked once per minute by cPanel Cron.
It never executes user-supplied shell commands and only manages this project's main.py.
"""
import json
import os
import html
import signal
import sqlite3
import subprocess
import sys
import time
import urllib.parse
import urllib.request
from datetime import datetime
from pathlib import Path

try:
    from dotenv import dotenv_values
except Exception:
    dotenv_values = None

ROOT = Path(__file__).resolve().parent
RUNTIME = ROOT / "runtime"
QUEUE = RUNTIME / "remote_queue"
LOGS = ROOT / "logs"
MAIN = (ROOT / "main.py").resolve()
PYTHON = ROOT / "venv" / "bin" / "python"
PID_FILE = RUNTIME / "main.pid"
STATE_FILE = RUNTIME / "desired_state.json"
DEPLOY_MARKER = RUNTIME / "DEPLOY_NOW"
OP_LOCK = RUNTIME / "operation.lock"
MAIN_LOG = LOGS / "main_remote.log"

for directory in (RUNTIME, QUEUE, LOGS, ROOT / "backups"):
    directory.mkdir(parents=True, exist_ok=True)


def load_env():
    if dotenv_values:
        values = dotenv_values(ROOT / ".env")
        return {k: (str(v) if v is not None else "") for k, v in values.items()}
    result = {}
    env_file = ROOT / ".env"
    if env_file.exists():
        for line in env_file.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            result[key.strip()] = value.strip().strip('"').strip("'")
    return result

ENV = load_env()
BOT_TOKEN = str(ENV.get("BOT_TOKEN", "")).strip()
ADMIN_ID = str(ENV.get("ADMIN_ID", "")).strip()


def send_telegram(chat_id, text):
    if not BOT_TOKEN or not chat_id:
        print("Cannot send Telegram response: BOT_TOKEN/chat_id missing", file=sys.stderr)
        return
    payload = urllib.parse.urlencode({
        "chat_id": str(chat_id), "text": text[:3900], "parse_mode": "HTML",
        "disable_web_page_preview": "true",
    }).encode()
    request = urllib.request.Request(
        f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage", data=payload
    )
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            response.read()
    except Exception as exc:
        print(f"Telegram send failed: {exc}", file=sys.stderr)


def read_process(pid):
    """Return True only for a same-account process whose cwd and argv identify this project main.py."""
    proc = Path("/proc") / str(pid)
    try:
        if proc.stat().st_uid != os.getuid():
            return False
        cwd = Path(os.readlink(proc / "cwd")).resolve()
        if cwd != ROOT.resolve():
            return False
        raw = (proc / "cmdline").read_bytes().split(b"\0")
        args = [x.decode(errors="ignore") for x in raw if x]
        if not args:
            return False
        has_main = any(arg == "main.py" or Path(arg).resolve() == MAIN for arg in args[1:])
        return has_main
    except (FileNotFoundError, PermissionError, ProcessLookupError, OSError, RuntimeError):
        return False


def find_main_pids():
    found = []
    try:
        entries = list(Path("/proc").iterdir())
    except OSError:
        return found
    for entry in entries:
        if entry.name.isdigit() and read_process(int(entry.name)):
            found.append(int(entry.name))
    return sorted(found)


def save_pid(pid):
    temp = PID_FILE.with_suffix(".tmp")
    temp.write_text(str(pid), encoding="ascii")
    temp.replace(PID_FILE)


def set_desired(state):
    temp = STATE_FILE.with_suffix(".tmp")
    temp.write_text(json.dumps({"state": state, "updated_at": datetime.now().isoformat()}), encoding="utf-8")
    temp.replace(STATE_FILE)


def get_desired():
    try:
        return json.loads(STATE_FILE.read_text(encoding="utf-8")).get("state")
    except Exception:
        return None


def start_main():
    if not MAIN.is_file():
        return "❌ فایل main.py پیدا نشد."
    if not PYTHON.is_file() or not os.access(PYTHON, os.X_OK):
        return "❌ Python محیط مجازی پیدا نشد: <code>venv/bin/python</code>"
    running = find_main_pids()
    if running:
        if len(running) == 1:
            save_pid(running[0])
            return f"ℹ️ ربات از قبل در حال اجراست.\nPID: <code>{running[0]}</code>"
        return "⚠️ بیش از یک پردازش main.py برای همین پروژه پیدا شد؛ برای جلوگیری از توقف اشتباه، اجرای جدید انجام نشد."

    log_handle = open(MAIN_LOG, "ab", buffering=0)
    try:
        proc = subprocess.Popen(
            [str(PYTHON), "-u", str(MAIN)], cwd=str(ROOT),
            stdin=subprocess.DEVNULL, stdout=log_handle, stderr=subprocess.STDOUT,
            start_new_session=True, close_fds=True,
        )
    finally:
        log_handle.close()
    save_pid(proc.pid)
    time.sleep(2)
    if read_process(proc.pid):
        return f"✅ main.py با موفقیت اجرا شد.\nPID: <code>{proc.pid}</code>"
    try:
        PID_FILE.unlink(missing_ok=True)
    except Exception:
        pass
    return "❌ پردازش اجرا شد اما سریع متوقف شد. آخرین خطاها را از بخش Logs بررسی کن."


def stop_main():
    pids = find_main_pids()
    if not pids:
        PID_FILE.unlink(missing_ok=True)
        return "ℹ️ پردازش main.py در حال اجرا نیست."
    for pid in pids:
        if read_process(pid):
            try:
                os.kill(pid, signal.SIGTERM)
            except ProcessLookupError:
                pass
            except PermissionError:
                return f"❌ اجازه توقف پردازش {pid} وجود ندارد."
    deadline = time.time() + 25
    while time.time() < deadline:
        still = [pid for pid in pids if read_process(pid)]
        if not still:
            PID_FILE.unlink(missing_ok=True)
            return "✅ پردازش TREXY با موفقیت متوقف شد."
        time.sleep(0.5)
    return "⚠️ پردازش پس از ۲۵ ثانیه هنوز در حال خروج است. برای جلوگیری از آسیب، SIGKILL اجرا نشد."


def process_action(action):
    if action == "status":
        pids = find_main_pids()
        if not pids:
            return "🔴 <b>وضعیت:</b> متوقف\nپردازش main.py پیدا نشد."
        if len(pids) > 1:
            return f"⚠️ <b>وضعیت:</b> چند پردازش پیدا شد ({len(pids)})\nPIDها: <code>{', '.join(map(str, pids))}</code>"
        save_pid(pids[0])
        return f"🟢 <b>وضعیت:</b> روشن\nPID: <code>{pids[0]}</code>\nPython: <code>3.12 venv</code>"

    if action == "start":
        set_desired("running")
        return start_main()

    if action == "stop":
        set_desired("stopped")
        return stop_main()

    if action == "restart":
        set_desired("running")
        stopped = stop_main()
        if "هنوز در حال خروج" in stopped or "اجازه توقف" in stopped:
            return "⚠️ راه‌اندازی مجدد انجام نشد؛ توقف پردازش قبلی کامل نشد.\n" + stopped
        started = start_main()
        return "🔄 <b>نتیجه راه‌اندازی مجدد</b>\n" + stopped + "\n" + started

    if action == "logs":
        candidates = [ROOT / "logs" / "trexy_self.log", MAIN_LOG]
        existing = [p for p in candidates if p.exists()]
        if not existing:
            return "📄 هنوز فایل لاگی وجود ندارد."
        path = max(existing, key=lambda p: p.stat().st_mtime)
        try:
            lines = path.read_text(encoding="utf-8", errors="replace").splitlines()[-22:]
            output = "\n".join(lines) or "(خالی)"
            return f"📄 <b>آخرین لاگ‌ها</b>\n<code>{html.escape(output[-3300:])}</code>"
        except Exception as exc:
            return f"❌ خواندن لاگ ناموفق بود: {exc}"

    if action == "backup":
        rel = ENV.get("DATABASE_PATH", "database/trexy_self.db") or "database/trexy_self.db"
        source = (ROOT / rel).resolve()
        try:
            source.relative_to(ROOT.resolve())
        except ValueError:
            return "❌ مسیر دیتابیس خارج از پوشه پروژه است؛ پشتیبان‌گیری لغو شد."
        if not source.is_file():
            return f"❌ دیتابیس پیدا نشد: <code>{source.relative_to(ROOT)}</code>"
        backup_dir = ROOT / "backups"
        backup_dir.mkdir(exist_ok=True)
        target = backup_dir / f"database_{datetime.now().strftime('%Y%m%d_%H%M%S')}.sqlite3"
        with sqlite3.connect(str(source)) as src, sqlite3.connect(str(target)) as dst:
            src.backup(dst)
        return f"✅ پشتیبان دیتابیس ساخته شد:\n<code>{target.relative_to(ROOT)}</code>\nفایل دیتابیس اصلی تغییر نکرد."

    return "❌ عملیات ناشناخته است."


def main():
    # The cPanel Cron command also uses flock; this lock protects manual duplicate invocations.
    try:
        import fcntl
        lock_handle = open(OP_LOCK, "a+")
        try:
            fcntl.flock(lock_handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return
    except Exception:
        lock_handle = None

    # ZIP extraction drops this one-shot marker. Cron consumes it and activates the
    # newly uploaded main.py without requiring the old bot to understand /deploy.
    if DEPLOY_MARKER.exists():
        try:
            DEPLOY_MARKER.unlink()
        except OSError:
            pass
        set_desired("running")
        stopped = stop_main()
        if "هنوز در حال خروج" in stopped or "اجازه توقف" in stopped:
            deploy_result = "⚠️ فایل‌ها استخراج شدند، اما پردازش قبلی کامل متوقف نشد؛ نسخه جدید اجرا نشد.\n" + stopped
        else:
            deploy_result = "📦 <b>استخراج نسخه جدید شناسایی شد.</b>\n" + stopped + "\n" + start_main()
        send_telegram(ADMIN_ID, deploy_result)

    for request_file in sorted(QUEUE.glob("*.json")):
        try:
            request = json.loads(request_file.read_text(encoding="utf-8"))
            if str(request.get("admin_id")) != ADMIN_ID:
                request_file.unlink(missing_ok=True)
                continue
            chat_id = int(request.get("chat_id", 0))
            action = request.get("action")
            if action not in {"start", "stop", "restart", "status", "logs", "backup"}:
                result = "❌ درخواست نامعتبر است."
            else:
                result = process_action(action)
            send_telegram(chat_id, result)
            request_file.unlink(missing_ok=True)
        except Exception as exc:
            print(f"Request processing failed for {request_file.name}: {exc}", file=sys.stderr)
            try:
                request_file.unlink(missing_ok=True)
            except Exception:
                pass

    # Watchdog: restart only after an explicit Start/Restart has set desired_state=running.
    if get_desired() == "running" and not find_main_pids():
        result = start_main()
        if "موفقیت" in result or "از قبل" in result:
            print("Watchdog: " + result)
        else:
            print("Watchdog start attempt: " + result)


if __name__ == "__main__":
    main()
