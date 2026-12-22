"""YouTube sign-in: the in-app account cookies, fallbacks and error messages."""

from __future__ import annotations

import pytest

from core import config, youtube, youtube_account

SIGNED_IN = [
    {"name": "LOGIN_INFO", "value": "a", "domain": "youtube.com", "path": "/", "secure": True,
     "http_only": True, "expires": 1999999999},
    {"name": "__Secure-3PAPISID", "value": "b", "domain": ".youtube.com", "path": "/", "secure": True,
     "expires": 0},
    {"name": "SID", "value": "c", "domain": "google.com", "path": "/"},
    {"name": "tracker", "value": "d", "domain": "example.com", "path": "/"},
]


def test_account_cookies_are_written_for_yt_dlp():
    from yt_dlp.cookies import YoutubeDLCookieJar

    assert youtube_account.save(SIGNED_IN)["signed_in"]
    jar = YoutubeDLCookieJar(str(youtube_account.cookie_file()))
    jar.load()
    names = {(c.domain, c.name) for c in jar}
    assert (".youtube.com", "LOGIN_INFO") in names
    assert (".youtube.com", "__Secure-3PAPISID") in names  # session cookie kept
    assert (".google.com", "SID") in names
    assert not any(name == "tracker" for _, name in names)


def test_unfinished_sign_in_is_rejected():
    with pytest.raises(ValueError):
        youtube_account.save([c for c in SIGNED_IN if c["name"] != "LOGIN_INFO"])
    assert not youtube_account.status()["signed_in"]


def test_sign_out_removes_the_session():
    youtube_account.save(SIGNED_IN)
    assert youtube.has_auth({"auth_method": "account"})
    assert not youtube_account.sign_out()["signed_in"]
    assert not youtube.has_auth({"auth_method": "account"})


def test_account_method_sends_the_cookie_file():
    youtube_account.save(SIGNED_IN)
    opts = youtube._base_opts({"auth_method": "account"})
    assert opts["cookiefile"] == str(youtube_account.cookie_file())
    assert "cookiefile" not in youtube._base_opts({"auth_method": "account"}, auth=False)


def test_oauth2_setting_migrates_to_account():
    cfg = config._migrate(config._merge(config.DEFAULTS, {"youtube_settings": {"auth_method": "oauth2"}}))
    assert cfg["youtube_settings"]["auth_method"] == "account"


def test_signed_in_failure_retries_anonymously():
    youtube_account.save(SIGNED_IN)
    seen = []

    def run(opts):
        seen.append("cookiefile" in opts)
        if opts.get("cookiefile"):
            raise RuntimeError("ERROR: [youtube] x: The page needs to be reloaded.")
        return "ok"

    assert youtube._with_auth_fallback({"auth_method": "account"}, run) == "ok"
    assert seen == [True, False]


def test_anonymous_failure_is_not_retried():
    calls = []

    def run(opts):
        calls.append(1)
        raise RuntimeError("ERROR: [youtube] x: Sign in to confirm you're not a bot.")

    with pytest.raises(RuntimeError, match="signed-in account"):
        youtube._with_auth_fallback({"auth_method": "none"}, run)
    assert len(calls) == 1


def test_reload_error_explains_missing_js_runtime(monkeypatch):
    monkeypatch.setattr(youtube, "js_runtimes", lambda settings=None: {})
    message = youtube.friendly_error(RuntimeError("The page needs to be reloaded."), {"auth_method": "cookies"})
    assert "JavaScript runtime" in message


def test_js_runtime_passed_to_yt_dlp(monkeypatch):
    monkeypatch.setattr(youtube, "js_runtimes", lambda settings=None: {"node": {"path": "/usr/bin/node"}})
    opts = youtube._base_opts({})
    assert opts["js_runtimes"] == {"node": {"path": "/usr/bin/node"}}
    assert "ejs:github" in opts["remote_components"]
