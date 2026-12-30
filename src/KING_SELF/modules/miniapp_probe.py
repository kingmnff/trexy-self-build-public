"""TREXY SELF - Mini App WebView probe (discovery only).

For a connected session this module can:
  1. find a bot's Mini App button (url / web_app / web_view),
  2. call RequestWebViewRequest and keep the returned WebViewResultUrl,
  3. analyse the URL (scheme, host, path, query/fragment keys),
  4. report only the presence/status of tgWebAppData (never its value),
  5. fetch the Mini App HTML and same-origin JavaScript bundles and look for
     endpoint-like strings related to Gate / Spin / WATCH AD.

Nothing here performs a game action, a spin or an ad confirmation. All results
are kept separately per session id.
"""
from __future__ import annotations

import asyncio
import html as _html
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Dict, List, Optional

from loguru import logger

CCT_BOT = "CCT_MARKETPLACE_BOT"
MEOWIE_BOT = "MeowieeeQBot"

# per-session sanitized probe results: {session_id: {bot_key: report}}
_PROBE_RESULTS: Dict[int, Dict[str, dict]] = {}

_UA = (
    "Mozilla/5.0 (Linux; Android 14; Pixel 8) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/126.0 Mobile Safari/537.36 Telegram-Android/11.0"
)
_MAX_HTML = 512 * 1024
_MAX_JS = 512 * 1024
_MAX_JS_FILES = 8
_MAX_TOTAL_JS = 2 * 1024 * 1024

_ENDPOINT_RE = re.compile(r"""(?P<q>["'`])(?P<path>/(?:[A-Za-z0-9_\-]{1,40}/){0,4}[A-Za-z0-9_\-]{1,60}(?:\?[^"'`\s]{0,120})?)\1""")
_URL_RE = re.compile(r"""https?://[^\s"'`<>\\]{4,200}""")
_KEYWORDS = (
    "gate", "spin", "watch", "reward", "claim", "advert", "adsgram",
    "monetag", "showRewardedAd", "roulette", "wheel", "cct", "ad_",
)


# ---------------------------------------------------------------------------
# small helpers
# ---------------------------------------------------------------------------
def _button_url(button: Any) -> Optional[str]:
    """Return the URL of a keyboard button, including Bot API 8 web_app buttons."""
    for attr in ("url",):
        val = getattr(button, attr, None)
        if isinstance(val, str) and val.strip():
            return val.strip()
    for attr in ("web_app", "web_view", "simple_web_view"):
        obj = getattr(button, attr, None)
        if obj is not None:
            val = getattr(obj, "url", None)
            if isinstance(val, str) and val.strip():
                return val.strip()
    inner = getattr(button, "button", None)
    if inner is not None and inner is not button:
        return _button_url(inner)
    return None


def _extract_button_url_from_message(m: Any) -> Optional[str]:
    markup = getattr(m, "reply_markup", None)
    rows = getattr(markup, "rows", None) or []
    for row in rows:
        for b in getattr(row, "buttons", []) or []:
            url = _button_url(b)
            if url:
                return url
    try:
        for row in getattr(m, "buttons", None) or []:
            items = row if isinstance(row, (list, tuple)) else [row]
            for b in items:
                url = _button_url(b)
                if url:
                    return url
    except Exception:
        pass
    return None


def _parse_webapp_data(raw_value: str) -> Dict[str, Any]:
    """Summarise tgWebAppData without returning any secret value."""
    out: Dict[str, Any] = {
        "present": bool(raw_value),
        "keys": [],
        "has_user": False,
        "has_auth_date": False,
        "has_hash": False,
        "has_signature": False,
        "has_query_id": False,
        "auth_age_seconds": None,
        "expired_24h": None,
    }
    if not raw_value:
        return out
    try:
        pairs = dict(urllib.parse.parse_qsl(raw_value, keep_blank_values=True))
    except Exception:
        return out
    out["keys"] = sorted(pairs.keys())
    out["has_user"] = "user" in pairs and bool(pairs.get("user"))
    out["has_auth_date"] = "auth_date" in pairs
    out["has_hash"] = bool(pairs.get("hash"))
    out["has_signature"] = bool(pairs.get("signature"))
    out["has_query_id"] = bool(pairs.get("query_id"))
    try:
        auth_date = int(pairs.get("auth_date") or 0)
    except Exception:
        auth_date = 0
    if auth_date:
        age = max(0, int(time.time()) - auth_date)
        out["auth_age_seconds"] = age
        out["expired_24h"] = age > 86400
    return out


def analyze_webview_url(raw_url: str) -> Dict[str, Any]:
    """Parse a WebViewResultUrl into a sanitized structural report.

    Query and fragment values are never copied into the report; only key names
    and tgWebAppData presence/status are recorded.
    """
    result: Dict[str, Any] = {
        "valid": False,
        "scheme": "",
        "host": "",
        "path": "",
        "query_keys": [],
        "fragment_keys": [],
        "tg_web_app_data": _parse_webapp_data(""),
        "tg_web_app_data_location": None,
        "tg_web_app_version": "",
        "tg_web_app_platform": "",
        "sanitized_url": "",
    }
    if not raw_url or not isinstance(raw_url, str):
        return result
    try:
        parts = urllib.parse.urlsplit(raw_url)
    except Exception:
        return result
    result["valid"] = bool(parts.scheme and parts.netloc)
    result["scheme"] = parts.scheme
    result["host"] = (parts.hostname or "").lower()
    result["path"] = parts.path or "/"
    query_pairs = dict(urllib.parse.parse_qsl(parts.query, keep_blank_values=True))
    frag_pairs = dict(urllib.parse.parse_qsl(parts.fragment, keep_blank_values=True))
    result["query_keys"] = sorted(query_pairs.keys())
    result["fragment_keys"] = sorted(frag_pairs.keys())

    data_value = None
    location = None
    if "tgWebAppData" in frag_pairs and frag_pairs.get("tgWebAppData"):
        data_value = frag_pairs.get("tgWebAppData")
        location = "fragment"
    if "tgWebAppData" in query_pairs and query_pairs.get("tgWebAppData"):
        if location:
            location = "fragment+query"
        else:
            data_value = query_pairs.get("tgWebAppData")
            location = "query"
    result["tg_web_app_data_location"] = location
    result["tg_web_app_data"] = _parse_webapp_data(data_value or "")

    version = frag_pairs.get("tgWebAppVersion") or query_pairs.get("tgWebAppVersion") or ""
    platform = frag_pairs.get("tgWebAppPlatform") or query_pairs.get("tgWebAppPlatform") or ""
    result["tg_web_app_version"] = str(version)[:32]
    result["tg_web_app_platform"] = str(platform)[:32]

    # Sanitized URL keeps only origin + path; no query/fragment values.
    netloc = parts.hostname or ""
    if parts.port:
        netloc = f"{netloc}:{parts.port}"
    result["sanitized_url"] = urllib.parse.urlunsplit(
        (parts.scheme, netloc, parts.path or "/", "", "")
    )
    return result


# ---------------------------------------------------------------------------
# HTTP fetch (stdlib only, executed in a worker thread)
# ---------------------------------------------------------------------------
def _fetch_text_sync(url: str, max_bytes: int) -> str:
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": _UA,
            "Accept": "text/html,application/javascript,*/*;q=0.8",
            "Accept-Language": "en-US,en;q=0.9",
        },
    )
    with urllib.request.urlopen(req, timeout=10) as resp:
        data = resp.read(max_bytes + 1)
        try:
            charset = resp.headers.get_content_charset()
        except Exception:
            charset = None
    if len(data) > max_bytes:
        data = data[:max_bytes]
    return data.decode(charset or "utf-8", errors="replace")


async def _fetch_text(url: str, max_bytes: int) -> str:
    loop = asyncio.get_running_loop()
    return await loop.run_in_executor(None, _fetch_text_sync, url, max_bytes)


def _extract_script_srcs(html_text: str, base_url: str) -> List[str]:
    srcs: List[str] = []
    for m in re.finditer(r"""<script[^>]+src\s*=\s*["']([^"']+)["']""", html_text, re.I):
        src = _html.unescape(m.group(1)).strip()
        if not src:
            continue
        full = urllib.parse.urljoin(base_url, src)
        if full not in srcs:
            srcs.append(full)
    return srcs


def _scan_js_text(text: str, base_host: str) -> Dict[str, Any]:
    endpoints: List[str] = []
    urls: List[str] = []
    for m in _ENDPOINT_RE.finditer(text):
        p = m.group("path")
        if p and p not in endpoints and len(endpoints) < 80:
            endpoints.append(p)
    for m in _URL_RE.finditer(text):
        u = m.group(0)
        try:
            host = (urllib.parse.urlsplit(u).hostname or "").lower()
        except Exception:
            host = ""
        if host and (host == base_host or host.endswith("." + base_host)):
            if u not in urls and len(urls) < 40:
                urls.append(u)
    lowered = text.lower()
    hits = {}
    for kw in _KEYWORDS:
        c = lowered.count(kw.lower())
        if c:
            hits[kw] = c
    interesting = [p for p in endpoints if any(
        k in p.lower() for k in ("gate", "spin", "watch", "ad", "reward", "claim", "wheel", "roulette", "api")
    )]
    return {
        "endpoints": endpoints,
        "same_origin_urls": urls,
        "keyword_hits": hits,
        "api_candidates": interesting[:40],
    }


async def analyze_miniapp_web_assets(raw_url: str) -> Dict[str, Any]:
    """Fetch the Mini App page and same-origin JS bundles, then scan strings.

    This is static discovery only; a string found in JS is a *candidate*, not
    proof that the Mini App calls it at runtime.
    """
    out: Dict[str, Any] = {
        "html_fetched": False,
        "html_status": "",
        "scripts_found": 0,
        "scripts_fetched": 0,
        "endpoints": [],
        "same_origin_urls": [],
        "keyword_hits": {},
        "api_candidates": [],
        "errors": [],
    }
    try:
        parts = urllib.parse.urlsplit(raw_url)
    except Exception:
        out["errors"].append("bad_url")
        return out
    if parts.scheme not in ("http", "https") or not parts.netloc:
        out["errors"].append("unsupported_scheme")
        return out
    # Page request: origin + path only (drop query and fragment).
    page_url = urllib.parse.urlunsplit((parts.scheme, parts.netloc, parts.path or "/", "", ""))
    base_host = (parts.hostname or "").lower()
    try:
        html_text = await _fetch_text(page_url, _MAX_HTML)
        out["html_fetched"] = True
    except Exception as e:
        out["errors"].append(f"html:{type(e).__name__}")
        return out

    srcs = _extract_script_srcs(html_text, page_url)
    out["scripts_found"] = len(srcs)
    # Inline scripts also carry useful strings.
    inline = "\n".join(re.findall(r"<script(?![^>]+src=)[^>]*>(.*?)</script>", html_text, re.I | re.S))
    scanned = 0
    all_endpoints: List[str] = []
    all_urls: List[str] = []
    all_hits: Dict[str, int] = {}
    all_candidates: List[str] = []

    def merge(res: Dict[str, Any]):
        nonlocal all_endpoints, all_urls, all_hits, all_candidates
        for p in res.get("endpoints", []):
            if p not in all_endpoints and len(all_endpoints) < 100:
                all_endpoints.append(p)
        for u in res.get("same_origin_urls", []):
            if u not in all_urls and len(all_urls) < 50:
                all_urls.append(u)
        for k, v in res.get("keyword_hits", {}).items():
            all_hits[k] = all_hits.get(k, 0) + int(v)
        for c in res.get("api_candidates", []):
            if c not in all_candidates and len(all_candidates) < 50:
                all_candidates.append(c)

    if inline.strip():
        merge(_scan_js_text(inline, base_host))
        scanned += len(inline)

    for src in srcs[:_MAX_JS_FILES]:
        if scanned >= _MAX_TOTAL_JS:
            break
        # Only fetch same-host scripts (avoid pulling unrelated third parties).
        try:
            sp = urllib.parse.urlsplit(src)
            shost = (sp.hostname or "").lower()
        except Exception:
            continue
        if shost and shost != base_host and not shost.endswith("." + base_host):
            out["errors"].append("skipped_external_script")
            continue
        try:
            js_text = await _fetch_text(src, _MAX_JS)
            out["scripts_fetched"] += 1
            scanned += len(js_text)
            merge(_scan_js_text(js_text, base_host))
        except Exception as e:
            out["errors"].append(f"js:{type(e).__name__}")
    out["endpoints"] = all_endpoints
    out["same_origin_urls"] = all_urls
    out["keyword_hits"] = all_hits
    out["api_candidates"] = all_candidates
    return out


# ---------------------------------------------------------------------------
# Telegram WebView request
# ---------------------------------------------------------------------------
async def _find_miniapp_url(client, bot, wait_seconds: int = 60) -> Optional[str]:
    try:
        await client.send_message(bot, "/start")
    except Exception as e:
        logger.debug(f"miniapp probe: /start failed: {type(e).__name__}")
    started = time.time()
    deadline = started + max(5, int(wait_seconds))
    while time.time() < deadline:
        await asyncio.sleep(3)
        try:
            async for m in client.iter_messages(bot, limit=8):
                if getattr(m, "out", False):
                    continue
                date_obj = getattr(m, "date", None)
                msg_ts = date_obj.timestamp() if hasattr(date_obj, "timestamp") else None
                if msg_ts and msg_ts < started - 5:
                    continue
                url = _extract_button_url_from_message(m)
                if url:
                    return url
        except Exception as e:
            logger.debug(f"miniapp probe: wait menu: {type(e).__name__}")
    return None


async def _request_webview(client, bot, url: Optional[str]):
    from telethon.tl.functions.messages import RequestWebViewRequest
    if url:
        req = RequestWebViewRequest(
            peer=bot,
            bot=bot,
            platform="android",
            from_bot_menu=False,
            url=url,
            start_param="",
        )
    else:
        req = RequestWebViewRequest(
            peer=bot,
            bot=bot,
            platform="android",
            from_bot_menu=True,
        )
    return await client(req)


async def probe_miniapp(
    session_id: int,
    bot_username: str,
    wait_seconds: int = 60,
    analyze_assets: bool = True,
) -> Dict[str, Any]:
    """Run a full discovery pass for one bot on one connected session."""
    report: Dict[str, Any] = {
        "ok": False,
        "session_id": session_id,
        "bot": bot_username,
        "checked_at": int(time.time()),
        "stage": "start",
        "error": "",
        "button_url_found": False,
        "webview_result": {
            "received": False,
            "url_present": False,
            "query_id_present": False,
        },
        "url_analysis": analyze_webview_url(""),
        "web_assets": {},
        "confirmed": [],
        "needs_webview": [
            "Gate", "Spin", "WATCH AD",
        ],
    }
    try:
        from core.client import clients
    except Exception as e:
        report["error"] = f"client_import:{type(e).__name__}"
        report["stage"] = "client"
        _store(session_id, bot_username, report)
        return report
    client = clients.get_client(session_id)
    if not client:
        report["error"] = "session_not_connected"
        report["stage"] = "client"
        _store(session_id, bot_username, report)
        return report
    try:
        bot = await client.get_entity(bot_username)
    except Exception as e:
        report["error"] = f"entity:{type(e).__name__}"
        report["stage"] = "entity"
        _store(session_id, bot_username, report)
        return report

    url = None
    try:
        url = await _find_miniapp_url(client, bot, wait_seconds=wait_seconds)
    except Exception as e:
        logger.debug(f"miniapp probe: find url error: {type(e).__name__}")
    report["button_url_found"] = bool(url)
    report["stage"] = "button"

    result = None
    try:
        result = await _request_webview(client, bot, url)
    except Exception as e:
        report["error"] = f"request_webview:{type(e).__name__}"
        logger.warning(f"miniapp probe: RequestWebView failed ({bot_username}): {type(e).__name__}")
        # If a button URL was found but the request failed, keep the URL analysis
        if url:
            report["url_analysis"] = analyze_webview_url(url)
            report["confirmed"].append("button_url")
        _store(session_id, bot_username, report)
        return report

    result_url = getattr(result, "url", None)
    result_query_id = getattr(result, "query_id", None)
    report["webview_result"] = {
        "received": bool(result is not None),
        "url_present": bool(result_url),
        "query_id_present": result_query_id is not None,
        "result_type": type(result).__name__ if result is not None else "",
    }
    effective_url = result_url or url
    if effective_url:
        report["url_analysis"] = analyze_webview_url(effective_url)
        report["confirmed"].append("webview_url")
        if report["url_analysis"].get("tg_web_app_data", {}).get("present"):
            report["confirmed"].append("tgWebAppData_present")
        report["stage"] = "analyzed"
        report["ok"] = True
    else:
        report["stage"] = "no_url"
        report["error"] = "no_url_in_result"

    # Static JS discovery (best effort; never raises to caller)
    if analyze_assets and effective_url:
        try:
            report["web_assets"] = await analyze_miniapp_web_assets(effective_url)
        except Exception as e:
            report["web_assets"] = {"errors": [f"assets:{type(e).__name__}"]}

    _store(session_id, bot_username, report)
    _log_summary(report)
    return report


def _log_summary(report: Dict[str, Any]):
    ua = report.get("url_analysis") or {}
    twd = ua.get("tg_web_app_data") or {}
    wa = report.get("web_assets") or {}
    logger.info(
        "miniapp probe session={sid} bot={bot} ok={ok} stage={stage} "
        "host={host} path={path} tgWebAppData={twd} loc={loc} "
        "scripts={sf}/{sn} endpoints={ep} errors={err}".format(
            sid=report.get("session_id"),
            bot=report.get("bot"),
            ok=report.get("ok"),
            stage=report.get("stage"),
            host=ua.get("host", ""),
            path=ua.get("path", ""),
            twd=twd.get("present", False),
            loc=ua.get("tg_web_app_data_location"),
            sf=wa.get("scripts_fetched", 0),
            sn=wa.get("scripts_found", 0),
            ep=len(wa.get("endpoints") or []),
            err=report.get("error", ""),
        )
    )


def _store(session_id: int, bot_username: str, report: Dict[str, Any]):
    key = (bot_username or "").lower()
    _PROBE_RESULTS.setdefault(int(session_id), {})[key] = report


def get_probe_result(session_id: int, bot_username: str) -> Optional[dict]:
    return _PROBE_RESULTS.get(int(session_id), {}).get((bot_username or "").lower())


def get_session_probe_results(session_id: int) -> Dict[str, dict]:
    return dict(_PROBE_RESULTS.get(int(session_id), {}))


def clear_session_probe_results(session_id: int):
    _PROBE_RESULTS.pop(int(session_id), None)


def summarize_report(report: Dict[str, Any]) -> str:
    """Persian human-readable summary with no secret values."""
    if not report:
        return "نتیجه‌ای موجود نیست."
    ua = report.get("url_analysis") or {}
    twd = ua.get("tg_web_app_data") or {}
    wa = report.get("web_assets") or {}
    lines = [
        f"<b>🔍 بررسی مینی‌اپ {report.get('bot', '')}</b>",
        "━━━━━━━━━━━━━━━━━━━━",
    ]
    if report.get("error"):
        lines.append(f"⚠️ خطا: <code>{_html.escape(str(report.get('error'))[:200])}</code>")
    if ua.get("host"):
        lines.append(f"دامنه: <code>{_html.escape(str(ua.get('host')))}</code>")
        lines.append(f"مسیر: <code>{_html.escape(str(ua.get('path')))}</code>")
    else:
        lines.append("URL برگشتی: دریافت نشد")
    if ua.get("query_keys"):
        lines.append(f"کلیدهای query: <code>{_html.escape(', '.join(ua.get('query_keys') or []))}</code>")
    if ua.get("fragment_keys"):
        lines.append(f"کلیدهای fragment: <code>{_html.escape(', '.join(ua.get('fragment_keys') or []))}</code>")
    if twd.get("present"):
        flags = []
        for k, label in (("has_user", "user"), ("has_auth_date", "auth_date"),
                         ("has_hash", "hash"), ("has_signature", "signature")):
            flags.append(f"{label}: {'✅' if twd.get(k) else '❌'}")
        lines.append(
            f"tgWebAppData: ✅ موجود ({ua.get('tg_web_app_data_location') or '؟'}) — "
            + " · ".join(flags)
        )
        if twd.get("auth_age_seconds") is not None:
            lines.append(f"عمر auth_date: {twd.get('auth_age_seconds')} ثانیه")
    else:
        lines.append("tgWebAppData: ❌ پیدا نشد")
    if wa:
        if wa.get("html_fetched"):
            lines.append(
                f"صفحه: دریافت شد · اسکریپت: {wa.get('scripts_fetched', 0)}/{wa.get('scripts_found', 0)}"
            )
        else:
            errs = wa.get("errors") or []
            lines.append("صفحه: دریافت نشد" + (f" ({', '.join(map(str, errs[:3]))})" if errs else ""))
        cands = wa.get("api_candidates") or []
        if cands:
            lines.append("مسیرهای مشکوک (فقط از روی متن JS، تأییدنشده):")
            for p in cands[:12]:
                lines.append(f"• <code>{_html.escape(str(p))}</code>")
        elif wa.get("endpoints"):
            lines.append(f"تعداد مسیرهای استخراج‌شده از JS: {len(wa.get('endpoints') or [])}")
        kh = wa.get("keyword_hits") or {}
        if kh:
            lines.append(
                "کلمات کلیدی در JS: "
                + " · ".join(f"{k}: {v}" for k, v in list(kh.items())[:8])
            )
    confirmed = report.get("confirmed") or []
    if confirmed:
        labels = {
            "button_url": "URL دکمهٔ ربات",
            "webview_url": "URL برگشتی WebView",
            "tgWebAppData_present": "وجود tgWebAppData",
        }
        lines.append("تأییدشده: " + " · ".join(labels.get(c, c) for c in confirmed))
    lines.append("نیازمند بررسی داخل WebView: Gate · Spin · WATCH AD")
    lines.append("")
    lines.append("این مرحله فقط کشف و تحلیل است؛ هیچ Gate/Spin/تبلیغی اجرا نشده.")
    return "\n".join(lines)


async def run_meowie_probe(session_id: int, wait_seconds: int = 45) -> str:
    """Convenience wrapper for @MeowieeeQBot (discovery only)."""
    report = await probe_miniapp(session_id, MEOWIE_BOT, wait_seconds=wait_seconds)
    return summarize_report(report)
