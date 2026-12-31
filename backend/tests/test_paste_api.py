import io
import json
import threading
from concurrent.futures import ThreadPoolExecutor

from docx import Document
from docx.shared import Inches
from fastapi.testclient import TestClient
from lxml import etree
from PIL import Image

from paper_splitter.db import get_or_create_engine, session_scope
from paper_splitter.exporters.pdf import _render_html
from paper_splitter.main import create_app
from paper_splitter.models.block import Block
from paper_splitter.services.block_image_display import build_image_display_meta
from paper_splitter.services.media_status import (
    compute_media_status,
    first_usable_displayable,
)
from paper_splitter.services.scratch_tmp import tmp_dir_path


def _make_png(width: int = 220, height: int = 160, color=(20, 110, 220)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (width, height), color).save(buf, format="PNG")
    return buf.getvalue()


def _make_docx_with_images_and_omml() -> bytes:
    doc = Document()
    p = doc.add_paragraph("2. 求解 ")
    omath = etree.fromstring(
        '<m:oMath xmlns:m="http://schemas.openxmlformats.org/officeDocument/2006/math">'
        '<m:r><m:t>a+b=c</m:t></m:r>'
        '</m:oMath>'
    )
    p._p.append(omath)
    p.add_run(" 的值")

    p_img = doc.add_paragraph()
    p_img.add_run().add_picture(io.BytesIO(_make_png(200, 150, (210, 50, 50))), width=Inches(1.8))
    p_img.add_run().add_picture(io.BytesIO(_make_png(240, 160, (50, 180, 90))), width=Inches(1.8))

    tbl = doc.add_table(rows=2, cols=2)
    tbl.cell(0, 0).text = "A"
    tbl.cell(0, 1).text = "B"
    tbl.cell(1, 0).text = "1"
    tbl.cell(1, 1).text = "2"

    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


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


def test_scratchpad_image_end_to_end_from_other_cwd(tmp_path, monkeypatch):
    """在非 PAPER_SPLITTER_HOME 的 CWD 下，散题图片看图、元数据、媒体状态与导出必须全链路打通。"""
    home = tmp_path / "data_home"
    other_cwd = tmp_path / "other_cwd"
    home.mkdir()
    other_cwd.mkdir()
    monkeypatch.setenv("PAPER_SPLITTER_HOME", str(home))
    monkeypatch.chdir(other_cwd)

    png_bytes = _make_png(220, 160)
    with TestClient(create_app()) as c:
        prev = c.post(
            "/api/papers/scratchpad/paste/preview",
            data={"mode": "paste", "text": "1. 带图散题 A. 1 B. 2 C. 3 D. 4"},
            files=[("images", ("fig.png", io.BytesIO(png_bytes), "image/png"))],
        )
        assert prev.status_code == 200
        body = prev.json()
        assert body["failed"] is False
        confirm = c.post(
            "/api/papers/scratchpad/paste/confirm",
            json={
                "preview_id": body["preview_id"],
                "drafts": body["blocks"],
                "selected_blocks": [{
                    "draft_index": 0,
                    "type": body["blocks"][0]["type"],
                    "content_text": body["blocks"][0]["content_text"],
                    "keep_image_indices": [0],
                    "force_unknown": False,
                }],
            },
        )
        assert confirm.status_code == 200
        bid = confirm.json()["created_block_ids"][0]

        # 1. 验证 DB image_meta 已生成并包含像素尺寸与显示宽度
        engine = get_or_create_engine(home / "paper_splitter.db")
        with session_scope(engine) as s:
            block = s.get(Block, bid)
            assert block is not None
            assert block.image_path is not None
            assert block.image_meta is not None
            meta = json.loads(block.image_meta)
            assert len(meta) == 1
            assert meta[0]["width_px"] == 220
            assert meta[0]["height_px"] == 160
            assert meta[0]["display_width_pct"] > 0
            rel_img = block.image_path

        # 2. 验证看图接口在非 PAPER_SPLITTER_HOME CWD 下均返回 200 且为 PNG
        for url in (f"/api/blocks/{bid}/image", f"/api/blocks/{bid}/images/1"):
            r_img = c.get(url)
            assert r_img.status_code == 200, f"{url} returned {r_img.status_code}"
            assert r_img.content.startswith(b"\x89PNG\r\n\x1a\n")

        # 3. 验证 media_status / first_usable_displayable / build_image_display_meta 支持相对路径
        ms = compute_media_status(image_path=rel_img, formulas=[])
        assert ms.media_status == "ready"
        assert ms.missing_media_count == 0
        dummy_block = type("B", (), {
            "region": "question",
            "type": "choice",
            "media_status": "ready",
            "image_path": rel_img,
            "formulas": None,
        })()
        assert first_usable_displayable([dummy_block], limit=1) is True
        recomputed = build_image_display_meta(rel_img)
        assert recomputed[0]["width_px"] == 220

        # 4. 加入项目并导出 docx，验证图片真实嵌入
        p_resp = c.post("/api/projects", json={"name": "散题测试卷"})
        assert p_resp.status_code == 201
        pid = p_resp.json()["id"]
        add_resp = c.post(f"/api/projects/{pid}/blocks", json={"block_id": bid})
        assert add_resp.status_code == 201
        exp = c.post(f"/api/projects/{pid}/export?format=docx")
        assert exp.status_code == 200
        out_doc = Document(io.BytesIO(exp.content))
        assert len(out_doc.inline_shapes) >= 1

        # 5. 验证 PDF HTML 渲染使用合法 file:// 绝对 URI
        html = _render_html(
            {"name": "散题测试卷"},
            [{
                "slot": "question",
                "display_number": 1,
                "is_big_question": False,
                "block": {
                    "type": "choice",
                    "content_text": "带图散题",
                    "image_path": rel_img,
                    "image_meta": json.dumps(meta),
                    "source_label": "",
                    "formulas": None,
                    "tables": None,
                },
            }],
            effective_mode="per_question",
        )
        expected_uri = (home / rel_img).resolve().as_uri()
        assert expected_uri in html, f"HTML 未含合法绝对 URI {expected_uri!r}: {html}"


def test_docx_upload_preview_confirm_preserves_images_and_formulas_e2e(tmp_path, monkeypatch):
    """docx_upload 预览并确认后，多图、OMML 公式、表格都完整保留，且孤立占位符被降级。"""
    home = tmp_path / "data_home"
    other_cwd = tmp_path / "other_cwd"
    home.mkdir()
    other_cwd.mkdir()
    monkeypatch.setenv("PAPER_SPLITTER_HOME", str(home))
    monkeypatch.chdir(other_cwd)

    with TestClient(create_app()) as c:
        prev = c.post(
            "/api/papers/scratchpad/paste/preview",
            data={"mode": "docx_upload"},
            files=[(
                "file",
                ("single.docx", io.BytesIO(_make_docx_with_images_and_omml()),
                 "application/vnd.openxmlformats-officedocument.wordprocessingml.document"),
            )],
        )
        assert prev.status_code == 200
        body = prev.json()
        assert body["failed"] is False
        draft = body["blocks"][0]
        assert len(draft["image_paths"]) == 2
        assert len(draft["formulas"]) == 1
        assert draft["formulas"][0].get("mathml")

        # 故意附加越界孤立占位符 ⟦F9⟧ 与 ⟦T9⟧，确认时应降级而非保留死字面量
        edited_text = draft["content_text"] + " ⟦F9⟧ ⟦T9⟧"
        confirm = c.post(
            "/api/papers/scratchpad/paste/confirm",
            json={
                "preview_id": body["preview_id"],
                "drafts": body["blocks"],
                "selected_blocks": [{
                    "draft_index": 0,
                    "type": draft["type"],
                    "content_text": edited_text,
                    "keep_image_indices": [0, 1],
                    "force_unknown": False,
                }],
            },
        )
        assert confirm.status_code == 200
        bid = confirm.json()["created_block_ids"][0]

        assert c.get(f"/api/blocks/{bid}/images/1").status_code == 200
        assert c.get(f"/api/blocks/{bid}/images/2").status_code == 200

        blocks = c.get("/api/papers/scratchpad/blocks").json()
        saved = next(x for x in blocks if x["id"] == bid)
        assert len(saved["formulas_meta"]) == 1
        assert saved["formulas_meta"][0].get("mathml")
        assert len(saved["tables_meta"]) == 1
        assert "⟦F9⟧" not in saved["content_text"]
        assert "⟦T9⟧" not in saved["content_text"]
        assert "[公式]" in saved["content_text"]
        assert "[表格]" in saved["content_text"]


def test_formula_inline_img_preview_from_other_cwd(tmp_path, monkeypatch):
    """散题 formulas 中的 inline_img 预览图在 confirm 时迁入正式目录且在非 home CWD 下返回 200。"""
    home = tmp_path / "data_home"
    other_cwd = tmp_path / "other_cwd"
    home.mkdir()
    other_cwd.mkdir()
    monkeypatch.setenv("PAPER_SPLITTER_HOME", str(home))
    monkeypatch.chdir(other_cwd)

    with TestClient(create_app()) as c:
        prev = c.post(
            "/api/papers/scratchpad/paste/preview",
            data={"mode": "paste", "text": "1. 含行内图公式题 ⟦F1⟧"},
        )
        assert prev.status_code == 200
        body = prev.json()
        pid = body["preview_id"]
        tmp_dir = tmp_dir_path(pid)
        formula_stage = tmp_dir / "formulas"
        formula_stage.mkdir(parents=True, exist_ok=True)
        inline_png = formula_stage / "inline_01.png"
        inline_png.write_bytes(_make_png(48, 24, (10, 10, 10)))
        rel_inline = str(inline_png.relative_to(home))

        draft = {
            **body["blocks"][0],
            "formulas": [{
                "kind": "inline_img",
                "placeholder": "⟦F1⟧",
                "preview_png_path": rel_inline,
                "media": [],
            }],
        }
        confirm = c.post(
            "/api/papers/scratchpad/paste/confirm",
            json={
                "preview_id": pid,
                "drafts": [draft],
                "selected_blocks": [{
                    "draft_index": 0,
                    "type": draft["type"],
                    "content_text": draft["content_text"],
                    "keep_image_indices": [],
                    "force_unknown": False,
                }],
            },
        )
        assert confirm.status_code == 200
        bid = confirm.json()["created_block_ids"][0]
        r_prev = c.get(f"/api/blocks/{bid}/formulas/1/preview")
        assert r_prev.status_code == 200
        assert r_prev.content.startswith(b"\x89PNG\r\n\x1a\n")


def test_confirm_same_preview_id_twice_and_concurrent(tmp_path, monkeypatch):
    """同一 preview_id 顺序或并发重复 confirm 时，仅 1 次成功(200)，另 1 次返回 400 且只新增 1 道题。"""
    monkeypatch.setenv("PAPER_SPLITTER_HOME", str(tmp_path))
    with TestClient(create_app()) as c:
        # 顺序重复
        prev = c.post(
            "/api/papers/scratchpad/paste/preview",
            data={"mode": "paste", "text": "1. 幂等顺序测试题 A. 1 B. 2 C. 3 D. 4"},
            files=[("images", ("a.png", io.BytesIO(_make_png()), "image/png"))],
        ).json()
        payload = {
            "preview_id": prev["preview_id"],
            "drafts": prev["blocks"],
            "selected_blocks": [{
                "draft_index": 0,
                "type": prev["blocks"][0]["type"],
                "content_text": prev["blocks"][0]["content_text"],
                "keep_image_indices": [0],
                "force_unknown": False,
            }],
        }
        r1 = c.post("/api/papers/scratchpad/paste/confirm", json=payload)
        r2 = c.post("/api/papers/scratchpad/paste/confirm", json=payload)
        assert r1.status_code == 200
        assert r2.status_code == 400
        assert len(c.get("/api/papers/scratchpad/blocks").json()) == 1

        # 并发重复
        prev2 = c.post(
            "/api/papers/scratchpad/paste/preview",
            data={"mode": "paste", "text": "2. 幂等并发测试题 A. 1 B. 2 C. 3 D. 4"},
            files=[("images", ("b.png", io.BytesIO(_make_png()), "image/png"))],
        ).json()
        payload2 = {
            "preview_id": prev2["preview_id"],
            "drafts": prev2["blocks"],
            "selected_blocks": [{
                "draft_index": 0,
                "type": prev2["blocks"][0]["type"],
                "content_text": prev2["blocks"][0]["content_text"],
                "keep_image_indices": [0],
                "force_unknown": False,
            }],
        }
        barrier = threading.Barrier(2)

        def _do_confirm():
            barrier.wait()
            return c.post("/api/papers/scratchpad/paste/confirm", json=payload2)

        with ThreadPoolExecutor(max_workers=2) as pool:
            res = list(pool.map(lambda _: _do_confirm(), range(2)))
        statuses = sorted(r.status_code for r in res)
        assert statuses == [200, 400], f"期望 [200, 400]，实际: {statuses}"
        assert len(c.get("/api/papers/scratchpad/blocks").json()) == 2


def test_confirm_rejects_tampered_formula_media_path(tmp_path, monkeypatch):
    """篡改 draft.formulas 内的媒体路径试图越界读取/移动文件时必须返回 400。"""
    home = tmp_path / "home"
    outside = tmp_path / "outside"
    home.mkdir()
    outside.mkdir()
    secret = outside / "secret.png"
    secret.write_bytes(_make_png(20, 20))
    monkeypatch.setenv("PAPER_SPLITTER_HOME", str(home))

    with TestClient(create_app()) as c:
        prev = c.post(
            "/api/papers/scratchpad/paste/preview",
            data={"mode": "paste", "text": "1. 公式安全校验题"},
        ).json()
        db_file = home / "paper_splitter.db"
        assert db_file.exists()

        for bad_path in ("paper_splitter.db", str(secret), "../outside/secret.png"):
            tampered_draft = {
                **prev["blocks"][0],
                "formulas": [{
                    "kind": "inline_img",
                    "placeholder": "⟦F1⟧",
                    "preview_png_path": bad_path,
                    "media": [{"rid": "rId1", "role": "image", "path": bad_path}],
                }],
            }
            r = c.post(
                "/api/papers/scratchpad/paste/confirm",
                json={
                    "preview_id": prev["preview_id"],
                    "drafts": [tampered_draft],
                    "selected_blocks": [{
                        "draft_index": 0,
                        "type": tampered_draft["type"],
                        "content_text": tampered_draft["content_text"],
                        "keep_image_indices": [],
                        "force_unknown": False,
                    }],
                },
            )
            assert r.status_code == 400, f"bad_path={bad_path!r} returned {r.status_code}"

    assert db_file.exists()
    assert secret.exists()


def test_paste_failed_short_text_can_force_unknown_confirm(tmp_path, monkeypatch):
    """内容过短触发 failed=True 后，点击「强行作为单个题块」按前端载荷 confirm 必须返回 200 并入库 unknown 块。"""
    monkeypatch.setenv("PAPER_SPLITTER_HOME", str(tmp_path))
    with TestClient(create_app()) as c:
        prev = c.post(
            "/api/papers/scratchpad/paste/preview",
            data={"mode": "paste", "text": "1+1"},
        )
        assert prev.status_code == 200
        body = prev.json()
        assert body["failed"] is True
        pid = body["preview_id"]
        tmp_dir = tmp_dir_path(pid)
        assert tmp_dir.is_dir(), "failed=True 时应保留空 tmp_dir 以支持后续强行入库或显式取消"
        assert list(tmp_dir.iterdir()) == [], "failed=True 时应清理暂存目录内的残留子文件"

        # 与 PasteQuestionPreview.vue 的 onForceUnknown + onConfirm 载荷结构完全一致
        confirm_body = {
            "preview_id": pid,
            "drafts": [{
                "draft_index": 0,
                "type": "unknown",
                "content_text": "1+1",
                "image_paths": [],
                "stripped_number": None,
            }],
            "selected_blocks": [{
                "draft_index": 0,
                "type": "unknown",
                "content_text": "1+1",
                "keep_image_indices": [],
                "force_unknown": True,
            }],
        }
        r2 = c.post("/api/papers/scratchpad/paste/confirm", json=confirm_body)
        assert r2.status_code == 200, f"expected 200, got {r2.status_code}: {r2.text}"
        created_ids = r2.json()["created_block_ids"]
        assert len(created_ids) == 1

        blocks = c.get("/api/papers/scratchpad/blocks").json()
        saved = next(b for b in blocks if b["id"] == created_ids[0])
        assert saved["type"] == "unknown"
        assert saved["content_text"] == "1+1"
        assert not tmp_dir.exists()


