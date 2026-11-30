import io
import time
from pathlib import Path
from fastapi.testclient import TestClient

from paper_splitter.main import create_app

FIX = Path(__file__).parent / "fixtures" / "papers"


def test_upload_parse_end_to_end(tmp_path, monkeypatch):
    monkeypatch.setenv("PAPER_SPLITTER_HOME", str(tmp_path))
    c = TestClient(create_app())
    with c:  # 让 lifespan（startup/shutdown）生效，拉起 ParseQueue worker
        data = (FIX / "sample.docx").read_bytes()
        r = c.post(
            "/api/papers",
            files={"file": ("sample.docx", io.BytesIO(data), "application/octet-stream")},
        )
        assert r.status_code == 201
        pid = r.json()["id"]
        assert r.json()["status"] == "queued"

        # 轮询直到 done 或 failed
        final = None
        for _ in range(40):
            time.sleep(0.25)
            final = c.get(f"/api/papers/{pid}").json()["status"]
            if final in ("done", "failed"):
                break
        assert final == "done", f"status={final}"
