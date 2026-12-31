"""The web app served by the API in a one-container deployment (docs/DECISIONS.md #173). No database needed."""
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.web_dist import mount_web


@pytest.fixture()
def client(tmp_path):
    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text("<html>the app</html>", encoding="utf-8")
    (dist / "assets" / "index-abc123.js").write_text("console.log(1)", encoding="utf-8")
    (dist / "favicon.svg").write_text("<svg/>", encoding="utf-8")
    (tmp_path / "secret.txt").write_text("not for the web", encoding="utf-8")
    app = FastAPI()

    @app.get("/api/meta/health")
    def health():
        return {"status": "ok"}

    mount_web(app, dist)
    return TestClient(app)


def test_pages_of_the_app_get_the_index(client):
    for path in ("/", "/citizen", "/officer/queue", "/public", "/kiosk"):
        r = client.get(path)
        assert r.status_code == 200 and "the app" in r.text, path
        assert r.headers["cache-control"] == "no-cache"


def test_built_files_are_sent_and_hashed_ones_may_be_kept(client):
    r = client.get("/assets/index-abc123.js")
    assert r.status_code == 200 and "console.log" in r.text
    assert "immutable" in r.headers["cache-control"]
    assert client.get("/favicon.svg").headers["cache-control"] == "no-cache"


def test_the_api_still_answers_and_an_unknown_api_path_is_not_a_page(client):
    assert client.get("/api/meta/health").json() == {"status": "ok"}
    for path in ("/api/nope", "/api", "/open311/v2/nope", "/openapi.json/x"):
        r = client.get(path)
        assert r.status_code == 404 and "the app" not in r.text, path


def test_nothing_outside_the_folder_is_sent(client):
    for path in ("/../secret.txt", "/assets/../../secret.txt", "/%2e%2e/secret.txt", "/assets/..%2f..%2fsecret.txt"):
        assert "not for the web" not in client.get(path).text, path


def test_a_folder_without_a_build_is_refused(tmp_path):
    with pytest.raises(RuntimeError):
        mount_web(FastAPI(), tmp_path)
