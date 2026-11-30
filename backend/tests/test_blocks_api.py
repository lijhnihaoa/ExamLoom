import io
import time
from pathlib import Path
from fastapi.testclient import TestClient

from paper_splitter.main import create_app

FIX = Path(__file__).parent / "fixtures" / "papers"


def test_list_blocks(tmp_path, monkeypatch):
    monkeypatch.setenv("PAPER_SPLITTER_HOME", str(tmp_path))
    c = TestClient(create_app())
    with c:
        data = (FIX / "sample.docx").read_bytes()
        pid = c.post(
            "/api/papers",
            files={"file": ("x.docx", io.BytesIO(data), "application/octet-stream")},
        ).json()["id"]

        for _ in range(40):
            time.sleep(0.25)
            if c.get(f"/api/papers/{pid}").json()["status"] == "done":
                break

        qs = c.get(f"/api/papers/{pid}/blocks?region=question").json()
        ans = c.get(f"/api/papers/{pid}/blocks?region=answer").json()
        # sample.docx 现在含 2 个 section_header，只断言 structured 题块数量
        qs_struct = [q for q in qs if q.get("type") == "structured"]
        assert len(qs_struct) == 3, qs_struct
        assert len(ans) == 3, ans
        # 字段完整性（取第一个 structured 块验证）
        assert set(qs_struct[0].keys()) >= {
            "id", "paper_id", "region", "type",
            "original_number", "order_in_region",
            "content_text", "confidence",
        }
        # order_in_region 升序
        assert qs_struct[0]["order_in_region"] < qs_struct[1]["order_in_region"]

        # 不带 region 应返回 8 条（2 section_header + 3 题 + 3 答）
        all_blocks = c.get(f"/api/papers/{pid}/blocks").json()
        assert len(all_blocks) == 8
