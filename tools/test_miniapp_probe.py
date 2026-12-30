"""Pure unit checks for modules.miniapp_probe (no Telegram/network needed)."""
import json
import sys
import urllib.parse

sys.path.insert(0, "src/KING_SELF")

from modules.miniapp_probe import (  # noqa: E402
    analyze_webview_url,
    _parse_webapp_data,
    _button_url,
    _scan_js_text,
    summarize_report,
    _store,
    get_probe_result,
    clear_session_probe_results,
)


def test_url_analysis_redacts_secrets():
    init_data = urllib.parse.urlencode({
        "query_id": "AAA",
        "user": json.dumps({"id": 123, "first_name": "Test"}),
        "auth_date": "1700000000",
        "hash": "SECRETHASH",
        "signature": "SECRETSIG",
    })
    frag = urllib.parse.urlencode({
        "tgWebAppData": init_data,
        "tgWebAppVersion": "8.0",
        "tgWebAppPlatform": "android",
    })
    url = "https://app.example.com/play?foo=bar&token=TOPSECRET#" + frag
    res = analyze_webview_url(url)
    assert res["valid"] is True
    assert res["host"] == "app.example.com"
    assert res["path"] == "/play"
    assert res["query_keys"] == ["foo", "token"]
    assert "tgWebAppData" in res["fragment_keys"]
    assert res["tg_web_app_data_location"] == "fragment"
    twd = res["tg_web_app_data"]
    assert twd["present"] is True
    assert twd["has_hash"] is True
    assert twd["has_signature"] is True
    assert twd["has_auth_date"] is True
    assert twd["has_user"] is True
    assert "hash" in twd["keys"] and "signature" in twd["keys"]
    assert res["sanitized_url"] == "https://app.example.com/play"
    dumped = json.dumps(res)
    for secret in ("SECRETHASH", "SECRETSIG", "TOPSECRET", "Test"):
        assert secret not in dumped, secret


def test_webapp_data_missing():
    res = analyze_webview_url("https://x.example.com/app")
    assert res["valid"] is True
    assert res["tg_web_app_data"]["present"] is False
    assert res["tg_web_app_data_location"] is None
    assert _parse_webapp_data("")["present"] is False


def test_button_url_variants():
    class B1:
        url = "https://a.example.com/x"

    class WebApp:
        url = "https://b.example.com/y"

    class B2:
        web_app = WebApp()

    class B3:
        url = None

    assert _button_url(B1()) == "https://a.example.com/x"
    assert _button_url(B2()) == "https://b.example.com/y"
    assert _button_url(B3()) is None


def test_js_scan_candidates():
    js = """
    const a = fetch('/api/gate/check');
    const b = fetch('/api/spin');
    const c = 'https://app.example.com/api/watch-ad';
    const sdk = 'showRewardedAd'; // WATCH AD
    """
    res = _scan_js_text(js, "app.example.com")
    assert "/api/gate/check" in res["endpoints"]
    assert "/api/spin" in res["endpoints"]
    assert "https://app.example.com/api/watch-ad" in res["same_origin_urls"]
    assert res["keyword_hits"].get("gate", 0) >= 1
    assert res["keyword_hits"].get("spin", 0) >= 1
    assert res["keyword_hits"].get("watch", 0) >= 1


def test_summary_has_no_secret():
    report = {
        "bot": "CCT_MARKETPLACE_BOT",
        "error": "",
        "url_analysis": analyze_webview_url(
            "https://app.example.com/play#tgWebAppData="
            + urllib.parse.quote("hash=SECRETHASH&signature=SECRETSIG&auth_date=1700000000")
        ),
        "web_assets": {
            "html_fetched": True,
            "scripts_found": 1,
            "scripts_fetched": 1,
            "api_candidates": ["/api/gate/check"],
            "endpoints": ["/api/gate/check"],
            "keyword_hits": {"gate": 1},
            "errors": [],
        },
        "confirmed": ["webview_url", "tgWebAppData_present"],
        "needs_webview": ["Gate", "Spin", "WATCH AD"],
    }
    text = summarize_report(report)
    assert "SECRETHASH" not in text and "SECRETSIG" not in text
    assert "tgWebAppData" in text
    assert "/api/gate/check" in text
    assert "Gate" in text and "Spin" in text and "WATCH AD" in text


def test_per_session_isolation():
    clear_session_probe_results(1)
    clear_session_probe_results(2)
    _store(1, "BotA", {"session_id": 1, "bot": "BotA"})
    _store(2, "BotA", {"session_id": 2, "bot": "BotA"})
    _store(1, "BotB", {"session_id": 1, "bot": "BotB"})
    assert get_probe_result(1, "bota")["session_id"] == 1
    assert get_probe_result(2, "bota")["session_id"] == 2
    assert get_probe_result(1, "BotB")["bot"] == "BotB"
    assert get_probe_result(3, "BotA") is None
    clear_session_probe_results(1)
    clear_session_probe_results(2)


if __name__ == "__main__":
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_") and callable(v)]
    for t in tests:
        t()
        print(f"PASS {t.__name__}")
    print(f"all {len(tests)} tests passed")
