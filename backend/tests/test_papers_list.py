import io
from fastapi.testclient import TestClient
from paper_splitter.main import create_app


def _upload(client, name="a.docx"):
    return client.post(
        "/api/papers",
        files={"file": (name, io.BytesIO(b"fake"), "application/octet-stream")},
    ).json()


def test_list_and_get(tmp_path, monkeypatch):
    monkeypatch.setenv("PAPER_SPLITTER_HOME", str(tmp_path))
    c = TestClient(create_app())
    p1 = _upload(c, "a.docx")
    p2 = _upload(c, "b.docx")
    lst = c.get("/api/papers").json()
    ids = {x["id"] for x in lst if x["id"] != "scratchpad"}
    assert ids == {p1["id"], p2["id"]}
    detail = c.get(f"/api/papers/{p1['id']}").json()
    assert detail["filename"] == "a.docx"


def test_delete(tmp_path, monkeypatch):
    monkeypatch.setenv("PAPER_SPLITTER_HOME", str(tmp_path))
    c = TestClient(create_app())
    pid = _upload(c)["id"]
    r = c.delete(f"/api/papers/{pid}")
    assert r.status_code == 204
    assert c.get(f"/api/papers/{pid}").status_code == 404
