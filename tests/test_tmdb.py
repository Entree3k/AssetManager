"""TMDB and MediUX artwork: client ranking and ID lookup, and the pick-and-save API flow."""

from __future__ import annotations

import pytest

from core import mediux, posters, tmdb
from core.models import MediaItem
from tests.test_engine import _job, engine  # noqa: F401  (fixture)


def _img(path, lang=None, votes=0.0, count=0, width=1000):
    return {"file_path": path, "iso_639_1": lang, "vote_average": votes, "vote_count": count,
            "width": width, "height": 1500}


def test_images_rank_language_and_skip_svg(monkeypatch):
    client = tmdb.TmdbClient("k")
    monkeypatch.setattr(client, "_get", lambda path, **p: {
        "posters": [_img("/fr.jpg", "fr", 9), _img("/none.jpg", None, 8), _img("/en.jpg", "en", 5)],
        "backdrops": [_img("/en.jpg", "en", 9), _img("/clean.jpg", None, 1)],
        "logos": [_img("/vector.svg", "en", 10), _img("/en.png", "en", 2)],
    })
    images = client.images("movie", "1")
    assert [i["language"] for i in images["poster"]] == ["en", None, "fr"]
    assert images["background"][0]["language"] is None  # textless backgrounds first
    assert [i["url"] for i in images["logo"]] == [tmdb.image_url("/en.png")]
    assert images["poster"][0]["thumb"] == "https://image.tmdb.org/t/p/w342/en.jpg"


def test_resolve_id_falls_back_to_imdb_then_search(monkeypatch):
    client = tmdb.TmdbClient("k")
    calls = []

    def fake_get(path, **params):
        calls.append(path)
        if path.startswith("/find/"):
            return {"movie_results": [], "tv_results": [{"id": 77}]}
        return {"results": [{"id": 42}]}

    monkeypatch.setattr(client, "_get", fake_get)
    assert client.resolve_id(MediaItem("1", "X", "movie", tmdb_id="9")) == "9"
    assert client.resolve_id(MediaItem("1", "X", "show", imdb_id="tt1")) == "77"
    assert client.resolve_id(MediaItem("1", "X", "movie", imdb_id="tt1", year=2001)) == "42"
    assert calls[-1] == "/search/movie"


def test_v4_token_uses_bearer_header():
    assert tmdb.TmdbClient("eyJhbGciOi.x.y")._session.headers["Authorization"].startswith("Bearer ")
    assert "Authorization" not in tmdb.TmdbClient("abc123")._session.headers


def test_api_without_a_key_needs_a_tmdb_id(engine, monkeypatch):  # noqa: F811
    api, _ = engine
    assert api.call("app.info", {})["tmdb"] is False
    item = api._item("1")
    item.tmdb_id = None
    api.ctx.db.upsert_item(api.server, item)
    monkeypatch.setattr(mediux.MediuxClient, "sets", lambda *a: pytest.fail("MediUX asked without an ID"))
    with pytest.raises(Exception, match="TMDB API key"):
        api.call("tmdb.images", {"id": "1"})


# ------------------------------------------------------------------ mediux

def _mx(image_id, ext="jpg", lang="en", width=1500):
    return {"id": image_id, "extension": ext, "language": lang, "width": width, "height": 2250}


def _set(set_id, downloads, user, **title):
    return {"id": set_id, "downloadCount": downloads, "creator": {"username": user}, **title}


SHOW_SETS = [
    _set(1, 10, "ann", show={"poster": _mx("p1"), "backdrop": _mx("b1", lang="xx"), "logo": _mx("l1", "svg"),
                             "seasons": [{"seasonNumber": 1, "poster": _mx("s1")},
                                         {"seasonNumber": 2, "poster": _mx("s2", "png")}]}),
    _set(2, 500, "bob", show={"poster": _mx("p2", lang="de"), "backdrop": None, "logo": _mx("l2", "png"),
                              "seasons": [{"seasonNumber": 1, "poster": _mx("s1b")}]}),
    _set(3, 900, "cid", show={"poster": _mx("p3"), "backdrop": _mx("b1", lang="xx")}),  # b1 reused
]


def test_mediux_images_from_sets():
    images = mediux.MediuxClient("en").images(SHOW_SETS, "show")
    assert [i["url"] for i in images["poster"]] == [  # your language first, then by downloads
        mediux.original_url("p3", "jpg"), mediux.original_url("p1", "jpg"), mediux.original_url("p2", "jpg")]
    assert images["poster"][0]["thumb"] == "https://img.mediux.io/assets/jpg/p3.jpg"
    assert images["poster"][0]["source"] == "mediux" and images["poster"][0]["creator"] == "cid"
    assert len(images["background"]) == 1 and images["background"][0]["language"] is None  # textless
    # SVG logos can't be saved as logo.png; logos preview as the original to keep transparency.
    assert [i["url"] for i in images["logo"]] == [mediux.original_url("l2", "png")]
    assert images["logo"][0]["thumb"] == images["logo"][0]["url"]


def test_mediux_season_images():
    images = mediux.MediuxClient().season_images(SHOW_SETS, 1)
    assert [i["creator"] for i in images["poster"]] == ["bob", "ann"]
    assert images["background"] == [] and images["logo"] == []
    assert mediux.MediuxClient().season_images(SHOW_SETS, 7)["poster"] == []


def test_mediux_sets_reads_each_set(monkeypatch):
    client = mediux.MediuxClient()
    seen = []

    def fake_get(path):
        seen.append(path)
        if path == "/movies/603/sets":
            return [{"id": 5, "downloadCount": 1}, {"id": 6, "downloadCount": 9}]
        if path == "/movie-set/5":
            raise mediux.MediuxError("boom")  # one bad set doesn't hide the rest
        return {"id": 6, "movie": {}}

    monkeypatch.setattr(client, "_get", fake_get)
    assert client.sets("movie", "603") == [{"id": 6, "movie": {}}]
    assert sorted(seen) == ["/movie-set/5", "/movie-set/6", "/movies/603/sets"]
    assert client.sets("movie", "not-an-id") == []


def test_mediux_missing_title_has_no_sets(monkeypatch):
    client = mediux.MediuxClient()
    monkeypatch.setattr(client._session, "get", lambda url, **kw: type("R", (), {"status_code": 404})())
    assert client.sets("show", "1") == []


def test_api_merges_mediux_before_tmdb(engine, monkeypatch):  # noqa: F811
    api, _ = engine
    api.ctx.config["tmdb_api_key"] = "k"
    sets_calls = []
    monkeypatch.setattr(mediux.MediuxClient, "sets",
                        lambda self, kind, tmdb_id: sets_calls.append(tmdb_id) or [
                            _set(1, 1, "ann", movie={"poster": _mx("p1")})])
    monkeypatch.setattr(tmdb.TmdbClient, "_get", lambda self, path, **p: {"posters": [_img("/t.jpg", "en")]})
    images = api.call("tmdb.images", {"id": "1"})["images"]
    assert [i["source"] for i in images["poster"]] == ["mediux", "tmdb"]
    api.call("tmdb.images", {"id": "1", "season": None})
    assert sets_calls == ["1"]  # cached


def test_api_mediux_without_a_key_and_a_failing_source(engine, monkeypatch):  # noqa: F811
    api, _ = engine
    monkeypatch.setattr(mediux.MediuxClient, "sets",
                        lambda self, kind, tmdb_id: [_set(1, 1, "ann", movie={"poster": _mx("p1")})])
    images = api.call("tmdb.images", {"id": "1"})["images"]  # no TMDB key needed
    assert [i["creator"] for i in images["poster"]] == ["ann"]

    api.ctx.config["tmdb_api_key"] = "k"
    monkeypatch.setattr(tmdb.TmdbClient, "_get", lambda self, path, **p: (_ for _ in ()).throw(
        tmdb.TmdbError("TMDB is down")))
    images = api.call("tmdb.images", {"id": "2"})["images"]  # MediUX still shows
    assert len(images["poster"]) == 1
    monkeypatch.setattr(mediux.MediuxClient, "sets", lambda *a: (_ for _ in ()).throw(
        mediux.MediuxError("MediUX is down")))
    api._mediux_cache.clear()
    with pytest.raises(Exception, match="MediUX is down.*TMDB is down"):
        api.call("tmdb.images", {"id": "0"})


class Resp:
    """A streamed requests response."""

    def __init__(self, content, content_type="image/jpeg"):
        self.content = content
        self.headers = {"Content-Type": content_type, "Content-Length": str(len(content))}

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        pass

    def raise_for_status(self):
        pass

    def iter_content(self, size):
        for i in range(0, len(self.content), size):
            yield self.content[i:i + size]


def test_api_use_image_needs_a_web_link(engine):  # noqa: F811
    api, _ = engine
    for url in ("", "file:///C:/secret.jpg", r"C:\pics\poster.jpg"):
        with pytest.raises(Exception, match="http:// or https://"):
            api.call("assets.use_image", {"id": "1", "kind": "poster", "url": url})


def test_api_use_image_saves_a_pasted_link(engine, monkeypatch, make_image):  # noqa: F811
    api, _ = engine
    monkeypatch.setattr(posters.requests, "get", lambda url, **kw: Resp(make_image("PNG"), "image/png"))
    url = "https://example.com/art/my-poster.png"
    job = _job(engine, api.call("assets.use_image", {"id": "1", "kind": "background", "url": f"  {url} "}))
    assert job.status == "done", list(job.logs)
    assert api.ctx.db.item_assets("plex", "1")["background"]["url"] == url


def test_api_use_image_explains_a_web_page_link(engine, monkeypatch):  # noqa: F811
    api, _ = engine
    poster = api._item("0").path + "/poster.jpg"
    monkeypatch.setattr(posters.requests, "get", lambda url, **kw: Resp(b"<html></html>", "text/html"))
    job = _job(engine, api.call("assets.use_image", {"id": "0", "kind": "poster", "url": "https://example.com/page"}))
    assert job.status == "failed" and "copy the image address" in job.error
    assert open(poster, "rb").read() == b"x"  # the existing poster is untouched


def test_api_use_image_refuses_huge_downloads(engine, monkeypatch):  # noqa: F811
    api, _ = engine
    big = Resp(b"")
    big.headers["Content-Length"] = str(posters.MAX_IMAGE_BYTES + 1)
    monkeypatch.setattr(posters.requests, "get", lambda url, **kw: big)
    job = _job(engine, api.call("assets.use_image", {"id": "1", "kind": "poster", "url": "https://example.com/x.jpg"}))
    assert job.status == "failed" and "MB" in job.error


def test_api_use_image_saves_without_server_credentials(engine, monkeypatch, make_image):  # noqa: F811
    api, events = engine
    sent = {}

    def fake_get(url, **kwargs):
        sent["url"], sent["kwargs"] = url, kwargs
        return Resp(make_image("PNG"), "image/png")

    monkeypatch.setattr(posters.requests, "get", fake_get)
    url = tmdb.image_url("/abc.png")
    job = _job(engine, api.call("assets.use_image", {"id": "1", "kind": "poster", "url": url}))
    assert job.status == "done", list(job.logs)
    headers = sent["kwargs"].get("headers") or {}
    assert not any("token" in k.lower() for k in headers)  # never the server's credentials
    assert "Mozilla" in headers["User-Agent"]  # Cloudflare-fronted hosts 403 python-requests
    assert api.ctx.db.item_assets("plex", "1")["poster"]["url"] == url
    assert ("library", {"server": "plex"}) in events

    detail = api.call("item.get", {"id": "1", "refresh": False})
    assert detail["files"]["poster"].endswith("poster.jpg")  # converted to the configured format


def test_rescan_keeps_recorded_source_until_the_file_changes(index, movie_dir, make_image):
    item = MediaItem("7", "Movie", "movie", path=str(movie_dir))
    poster = movie_dir / "poster.jpg"
    poster.write_bytes(make_image())
    index.record_asset(item, "poster", str(poster), url="https://image.tmdb.org/t/p/original/a.jpg")
    before = index._asset("7", "poster")

    index.observe_asset(item, "poster", str(poster))  # what item.get / a scan do
    after = index._asset("7", "poster")
    assert after["url"] == before["url"] and after["updated_at"] == before["updated_at"]

    poster.write_bytes(make_image(size=(8, 12)))  # replaced outside the app, maybe at the same size
    import os, time
    later = time.time() + 5
    os.utime(poster, (later, later))
    index.observe_asset(item, "poster", str(poster))
    assert index._asset("7", "poster")["url"] is None


def test_season_images_and_language_preference(monkeypatch):
    client = tmdb.TmdbClient("k", language="FR")
    seen = []

    def fake_get(path, **params):
        seen.append(path)
        return {"posters": [_img("/en.jpg", "en", 9), _img("/fr.jpg", "fr", 1)]}

    monkeypatch.setattr(client, "_get", fake_get)
    images = client.season_images("55", 2)
    assert seen == ["/tv/55/season/2/images"]
    assert [i["language"] for i in images["poster"]] == ["fr", "en"]
    assert images["background"] == [] and images["logo"] == []


def test_api_use_image_saves_season_poster_in_season_folder(engine, monkeypatch, make_image):  # noqa: F811
    api, _ = engine
    season_dir = api._item("1").path + "/Season 2"
    import os
    os.makedirs(season_dir)

    monkeypatch.setattr(posters.requests, "get", lambda url, **kw: Resp(make_image()))
    with pytest.raises(Exception, match="which season"):
        api.call("assets.use_image", {"id": "1", "kind": "season", "url": tmdb.image_url("/s.jpg")})
    job = _job(engine, api.call("assets.use_image", {"id": "1", "kind": "season", "season": 2,
                                                     "url": tmdb.image_url("/s.jpg")}))
    assert job.status == "done", list(job.logs)
    assert os.path.exists(os.path.join(season_dir, "Season 02.jpg"))
    assert api.ctx.db.item_assets("plex", "1")["season02"]["url"] == tmdb.image_url("/s.jpg")
