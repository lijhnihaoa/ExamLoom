import io
from fastapi.testclient import TestClient
from paper_splitter.main import create_app


def test_upload_docx(tmp_path, monkeypatch):
    monkeypatch.setenv("PAPER_SPLITTER_HOME", str(tmp_path))
    client = TestClient(create_app())
    files = {"file": ("x.docx", io.BytesIO(b"PK\x03\x04fake"), "application/octet-stream")}
    r = client.post("/api/papers", files=files)
    assert r.status_code == 201
    body = r.json()
    assert body["filename"] == "x.docx"
    assert body["status"] == "queued"
    assert (tmp_path / "papers" / body["id"] / "original.docx").exists()


def test_upload_rejects_txt(tmp_path, monkeypatch):
    monkeypatch.setenv("PAPER_SPLITTER_HOME", str(tmp_path))
    client = TestClient(create_app())
    files = {"file": ("x.txt", io.BytesIO(b"hi"), "text/plain")}
    r = client.post("/api/papers", files=files)
    assert r.status_code == 400


def test_upload_rejects_pdf_with_docx_hint(tmp_path, monkeypatch):
    """PDF 收口：入口直接友好失败,提示转 docx,不写盘、不入队。

    返回给用户的错误需要说明可以另存为 .docx 后重新上传。
    """
    monkeypatch.setenv("PAPER_SPLITTER_HOME", str(tmp_path))
    client = TestClient(create_app())
    files = {"file": ("卷子.pdf", io.BytesIO(b"%PDF-1.7 fake"), "application/pdf")}
    r = client.post("/api/papers", files=files)
    assert r.status_code == 400
    assert "docx" in r.json()["detail"].lower()
    # 不留下任何落盘痕迹
    assert not (tmp_path / "papers").exists() or not any((tmp_path / "papers").iterdir())
