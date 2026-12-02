from fastapi import FastAPI
from fastapi.testclient import TestClient

from dotanalyst.api import Frontend


def test_the_page_is_asked_for_again_each_time_while_hashed_assets_may_stay_cached(tmp_path):
    """The app's window keeps its HTTP cache between starts: an index.html it reused after an update would load the
    old version's scripts, still in that cache."""
    (tmp_path / "assets").mkdir()
    (tmp_path / "index.html").write_text("<script src='/assets/index-abc.js'></script>")
    (tmp_path / "assets" / "index-abc.js").write_text("1")
    site = FastAPI()
    site.mount("/", Frontend(directory=tmp_path, html=True))
    client = TestClient(site)
    assert client.get("/").headers["cache-control"] == "no-cache"
    assert client.get("/index.html").headers["cache-control"] == "no-cache"
    assert "cache-control" not in client.get("/assets/index-abc.js").headers
