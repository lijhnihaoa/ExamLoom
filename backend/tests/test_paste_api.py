from fastapi.testclient import TestClient

from paper_splitter.main import create_app


def test_delete_scratchpad_forbidden(tmp_path, monkeypatch):
    monkeypatch.setenv("PAPER_SPLITTER_HOME", str(tmp_path))
    c = TestClient(create_app())
    with c:
        r = c.delete("/api/papers/scratchpad")
        assert r.status_code == 400
        assert "scratchpad" in r.text.lower() or "散题集" in r.text


def test_paste_text_preview_then_confirm(tmp_path, monkeypatch):
    monkeypatch.setenv("PAPER_SPLITTER_HOME", str(tmp_path))
    c = TestClient(create_app())
    with c:
        r = c.post(
            "/api/papers/scratchpad/paste/preview",
            data={"mode": "paste", "text": "5. 小题 A. 1 B. 2 C. 3 D. 4"},
        )
        assert r.status_code == 200
        body = r.json()
        assert body["failed"] is False
        assert len(body["blocks"]) == 1
        preview_id = body["preview_id"]

        confirm_body = {
            "preview_id": preview_id,
            "drafts": body["blocks"],
            "selected_blocks": [{
                "draft_index": 0,
                "type": body["blocks"][0]["type"],
                "content_text": body["blocks"][0]["content_text"],
                "keep_image_indices": [],
                "force_unknown": False,
            }],
        }
        r2 = c.post("/api/papers/scratchpad/paste/confirm", json=confirm_body)
        assert r2.status_code == 200
        assert len(r2.json()["created_block_ids"]) == 1


def test_paste_delete_preview(tmp_path, monkeypatch):
    monkeypatch.setenv("PAPER_SPLITTER_HOME", str(tmp_path))
    c = TestClient(create_app())
    with c:
        r = c.post(
            "/api/papers/scratchpad/paste/preview",
            data={"mode": "paste", "text": "5. 小题 A. 1 B. 2 C. 3 D. 4"},
        )
        pid = r.json()["preview_id"]
        r2 = c.delete(f"/api/papers/scratchpad/paste/preview/{pid}")
        assert r2.status_code == 204


def test_paste_failed_empty(tmp_path, monkeypatch):
    monkeypatch.setenv("PAPER_SPLITTER_HOME", str(tmp_path))
    c = TestClient(create_app())
    with c:
        r = c.post(
            "/api/papers/scratchpad/paste/preview",
            data={"mode": "paste", "text": ""},
        )
        assert r.json()["failed"] is True


def test_confirm_with_invalid_preview_id(tmp_path, monkeypatch):
    monkeypatch.setenv("PAPER_SPLITTER_HOME", str(tmp_path))
    c = TestClient(create_app())
    with c:
        r = c.post("/api/papers/scratchpad/paste/confirm", json={
            "preview_id": "INVALID_ID",
            "drafts": [],
            "selected_blocks": [],
        })
        assert r.status_code == 400
