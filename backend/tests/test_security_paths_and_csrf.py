"""Task 1 安全基线测试：安全路径解析、散题集防穿越、Host/Origin/CSRF 防护与 XML/XSLT 安全解析。"""
from concurrent.futures import ThreadPoolExecutor
import io
from pathlib import Path

from docx import Document
from fastapi.testclient import TestClient
from lxml import etree
import pytest

from paper_splitter.db import session_scope
from paper_splitter.exporters.docx import render_docx
from paper_splitter.main import create_app
from paper_splitter.models.paper import Paper
from paper_splitter.routers.papers import get_engine
from paper_splitter.services.mathml2omml import mathml_to_omml
from paper_splitter.services.mtef_to_mathml import xslt as mtef_xslt
from paper_splitter.services.omml2mathml import omml_to_mathml
from paper_splitter.services.paths import (
    UnsafePathError,
    paper_dir,
    paper_dir_path,
    resolve_media_path,
    safe_subpath,
    validate_safe_id,
)


_ONE_PX_PNG = bytes.fromhex(
    "89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c489"
    "0000000d49444154789c63f8ffffff3f0005fe02fee20a4d640000000049454e44ae426082"
)


# ---------------------------------------------------------------------------
# 0. paths.py 安全路径解析基础单测
# ---------------------------------------------------------------------------


def test_validate_safe_id_accepts_valid_and_rejects_unsafe():
    assert validate_safe_id("01HX9ABCDEF123456") == "01HX9ABCDEF123456"
    assert validate_safe_id("scratchpad") == "scratchpad"

    unsafe_ids = [
        "",
        ".",
        "..",
        "../papers",
        "..\\papers",
        "a/b",
        "a\\b",
        "C:evil",
        "id\x00null",
        "id\nnewline",
        "foo..bar",
    ]
    for bad in unsafe_ids:
        with pytest.raises(UnsafePathError):
            validate_safe_id(bad)


def test_safe_subpath_blocks_traversal_and_absolute_paths(tmp_path):
    root = tmp_path / "root"
    root.mkdir()
    outside = tmp_path / "outside"
    outside.mkdir()

    ok = safe_subpath(root, "sub/img_0.png")
    assert ok == (root / "sub" / "img_0.png").resolve()

    bad_rels = [
        "",
        ".",
        "..",
        "../outside",
        "..\\outside",
        "sub/../../outside",
        str(outside),
        "/etc/passwd",
        "\\Windows\\System32",
        "C:/Windows/System32",
        "C:relative_drive",
    ]
    for bad in bad_rels:
        with pytest.raises(UnsafePathError):
            safe_subpath(root, bad)


def test_safe_subpath_blocks_backslash_traversal_under_posix_semantics(tmp_path, monkeypatch):
    """回归测试：Linux PosixPath 不把 '\\' 当作分隔符，safe_subpath 必须先将 '\\' 归一化为 '/'。"""
    import paper_splitter.services.paths as paths_mod

    root = tmp_path / "root"
    root.mkdir()
    real_path = Path

    def posix_like_path(arg):
        s = str(arg)
        # 模拟 PosixPath：若调用方未先将相对路径中的 '\' 归一化为 '/'，则 '\' 只会作为普通文件名字符
        if "\\" in s and not real_path(s).is_absolute():
            return real_path(s.replace("\\", "_LITERAL_BACKSLASH_"))
        return real_path(s)

    monkeypatch.setattr(paths_mod, "Path", posix_like_path)

    assert safe_subpath(root, "sub\\img_0.png") == (root / "sub" / "img_0.png").resolve()
    for bad in ("..\\outside", "sub\\..\\..\\outside"):
        with pytest.raises(UnsafePathError):
            safe_subpath(root, bad)


def test_safe_subpath_disallow_symlinks_and_avoids_path_resolve(tmp_path, monkeypatch):
    """回归测试：safe_subpath 支持 allow_symlinks=False 拦截符号链接，且不触发 Path.resolve Sink。"""
    import os as _os

    root = tmp_path / "root"
    root.mkdir()
    real_file = root / "real.png"
    real_file.write_bytes(_ONE_PX_PNG)

    def _forbid_resolve(self, *args, **kwargs):
        raise AssertionError("safe_subpath 不应调用 Path.resolve() 以满足 CodeQL 静态分析")

    monkeypatch.setattr(Path, "resolve", _forbid_resolve)

    # 正常文件在 allow_symlinks=False 下通过，且全程未调 Path.resolve()
    checked = safe_subpath(root, "real.png", allow_symlinks=False)
    assert _os.path.normcase(str(checked)) == _os.path.normcase(_os.path.realpath(str(real_file)))

    # 模拟该路径为符号链接时，allow_symlinks=False 必须拒绝
    monkeypatch.setattr(_os.path, "islink", lambda p: str(p).endswith("link.png"))
    with pytest.raises(UnsafePathError):
        safe_subpath(root, "link.png", allow_symlinks=False)


def test_paper_dir_path_is_readonly_and_resolve_media_path_works(tmp_path, monkeypatch):
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("PAPER_SPLITTER_HOME", str(home))

    p_readonly = paper_dir_path("01HX_READONLY")
    assert not p_readonly.exists()

    p_created = paper_dir("01HX_CREATED")
    assert p_created.is_dir()

    with pytest.raises(UnsafePathError):
        paper_dir_path("../outside")
    with pytest.raises(UnsafePathError):
        paper_dir("../outside")

    # 兼容历史存量绝对路径
    legacy_abs = tmp_path / "legacy_dir" / "pic.png"
    assert resolve_media_path(str(legacy_abs)) == legacy_abs

    # 合法相对路径解析到 data_home() 下
    rel_resolved = resolve_media_path("papers/01HX_CREATED/blocks/b1.png")
    assert rel_resolved == (home / "papers" / "01HX_CREATED" / "blocks" / "b1.png").resolve()

    # 越界相对路径抛 UnsafePathError
    with pytest.raises(UnsafePathError):
        resolve_media_path("../secret.png")


# ---------------------------------------------------------------------------
# 1. paste /confirm 非法 preview_id 防任意目录删除 (P0-1)
# ---------------------------------------------------------------------------


def test_paste_confirm_rejects_traversal_and_absolute_preview_id_preserving_files(
    tmp_path_factory, monkeypatch
):
    home = tmp_path_factory.mktemp("ps_home")
    outside_dir = tmp_path_factory.mktemp("outside_victim")
    outside_file = outside_dir / "important.txt"
    outside_file.write_text("DO_NOT_DELETE", encoding="utf-8")

    monkeypatch.setenv("PAPER_SPLITTER_HOME", str(home))
    papers_victim = home / "papers" / "01HX_PAPER"
    papers_victim.mkdir(parents=True)
    paper_doc = papers_victim / "original.docx"
    paper_doc.write_bytes(b"DOCX_CONTENT")

    home_marker = home / "keep_in_home.txt"
    home_marker.write_text("HOME_ALIVE", encoding="utf-8")

    with TestClient(create_app()) as client:
        malicious_ids = [
            "../papers",
            "..\\papers",
            "..",
            ".",
            str(outside_dir),
            "/tmp/outside_posix_path",
        ]
        for bad_pid in malicious_ids:
            resp = client.post(
                "/api/papers/scratchpad/paste/confirm",
                json={
                    "preview_id": bad_pid,
                    "drafts": [],
                    "selected_blocks": [],
                },
            )
            assert resp.status_code == 400, f"preview_id={bad_pid!r} should return 400, got {resp.status_code}"

    # 验证外部目录、papers 目录与 home 下文件均完好无损，未被 rmtree 删除
    assert outside_dir.is_dir()
    assert outside_file.read_text(encoding="utf-8") == "DO_NOT_DELETE"
    assert paper_doc.read_bytes() == b"DOCX_CONTENT"
    assert home_marker.read_text(encoding="utf-8") == "HOME_ALIVE"


# ---------------------------------------------------------------------------
# 2. paste /confirm 篡改 image_paths 防任意文件移动 (P0-1)
# ---------------------------------------------------------------------------


def test_paste_confirm_rejects_tampered_image_paths_without_moving_targets(
    tmp_path_factory, monkeypatch
):
    home = tmp_path_factory.mktemp("ps_home_img")
    outside_dir = tmp_path_factory.mktemp("outside_img")
    outside_secret = outside_dir / "outside_secret.png"
    outside_secret.write_bytes(_ONE_PX_PNG)

    # 在 home 的父级侧向相对位置放一个 "../other_file.png" 目标（位于 home.parent 下）
    sibling_target = home.parent / f"other_file_{home.name}.png"
    sibling_target.write_bytes(_ONE_PX_PNG)

    monkeypatch.setenv("PAPER_SPLITTER_HOME", str(home))

    with TestClient(create_app()) as client:
        # 先验证合法图片 preview -> confirm 正常工作
        ok_prev = client.post(
            "/api/papers/scratchpad/paste/preview",
            data={"mode": "paste", "text": "1. 合法带图题 A. 1 B. 2 C. 3 D. 4"},
            files=[("images", ("ok.png", io.BytesIO(_ONE_PX_PNG), "image/png"))],
        )
        assert ok_prev.status_code == 200
        ok_data = ok_prev.json()
        ok_confirm = client.post(
            "/api/papers/scratchpad/paste/confirm",
            json={
                "preview_id": ok_data["preview_id"],
                "drafts": ok_data["blocks"],
                "selected_blocks": [{
                    "draft_index": 0,
                    "type": "choice",
                    "content_text": ok_data["blocks"][0]["content_text"],
                    "keep_image_indices": [0],
                    "force_unknown": False,
                }],
            },
        )
        assert ok_confirm.status_code == 200

        # 创建另一个合法 preview，测试跨 preview_id 窃取图片也被拦截
        other_prev = client.post(
            "/api/papers/scratchpad/paste/preview",
            data={"mode": "paste", "text": "2. 另一预览题 A. 1 B. 2 C. 3 D. 4"},
            files=[("images", ("other.png", io.BytesIO(_ONE_PX_PNG), "image/png"))],
        ).json()
        other_img_rel = other_prev["blocks"][0]["image_paths"][0]
        other_img_abs = home / other_img_rel
        assert other_img_abs.exists()

        db_file = home / "paper_splitter.db"
        assert db_file.exists()

        tampered_targets = [
            "paper_splitter.db",
            f"../{sibling_target.name}",
            str(outside_secret),
            other_img_rel,
        ]

        for tampered_path in tampered_targets:
            prev = client.post(
                "/api/papers/scratchpad/paste/preview",
                data={"mode": "paste", "text": "5. 恶意题 A. 1 B. 2 C. 3 D. 4"},
            ).json()
            pid = prev["preview_id"]
            tampered_draft = {
                **prev["blocks"][0],
                "image_paths": [tampered_path],
            }
            resp = client.post(
                "/api/papers/scratchpad/paste/confirm",
                json={
                    "preview_id": pid,
                    "drafts": [tampered_draft],
                    "selected_blocks": [{
                        "draft_index": 0,
                        "type": "choice",
                        "content_text": tampered_draft["content_text"],
                        "keep_image_indices": [0],
                        "force_unknown": False,
                    }],
                },
            )
            assert resp.status_code == 400, f"tampered={tampered_path!r} should return 400, got {resp.status_code}"

    # 验证所有目标文件都完好留在原处，未被移走
    assert db_file.exists()
    assert sibling_target.exists()
    assert outside_secret.exists()
    assert other_img_abs.exists()


# ---------------------------------------------------------------------------
# 3. DELETE /api/papers/scratchpad/paste/preview/.. 防误删 scratch_tmp 根目录
# ---------------------------------------------------------------------------


def test_delete_preview_rejects_traversal_and_preserves_scratch_tmp(tmp_path, monkeypatch):
    monkeypatch.setenv("PAPER_SPLITTER_HOME", str(tmp_path))
    papers_keep = tmp_path / "papers" / "p1"
    papers_keep.mkdir(parents=True)
    (papers_keep / "keep.txt").write_text("KEEP", encoding="utf-8")

    with TestClient(create_app()) as client:
        legit = client.post(
            "/api/papers/scratchpad/paste/preview",
            data={"mode": "paste", "text": "5. 正常暂存题 A. 1 B. 2 C. 3 D. 4"},
            files=[("images", ("a.png", io.BytesIO(_ONE_PX_PNG), "image/png"))],
        ).json()
        legit_dir = tmp_path / "scratch_tmp" / legit["preview_id"]
        assert legit_dir.is_dir()

        # URL 编码的 .. / . / ..\papers 会绕过客户端 URL 归一化直达路由参数
        for bad_segment in ("%2e%2e", "%2e", "..%5cpapers", "foo..bar"):
            r = client.delete(f"/api/papers/scratchpad/paste/preview/{bad_segment}")
            assert r.status_code == 400, f"segment={bad_segment!r} expected 400, got {r.status_code}"

        # 未编码的 /preview/.. 也必须被拒绝 (>=400)
        r_raw = client.delete("/api/papers/scratchpad/paste/preview/..")
        assert r_raw.status_code >= 400

        # 顺带验证 DELETE /api/papers/{pid} 非法 pid 被拒绝且不建目录、不删目录
        r_paper_bad = client.delete("/api/papers/..%5cscratch_tmp")
        assert r_paper_bad.status_code in (400, 404)

    assert (tmp_path / "scratch_tmp").is_dir()
    assert legit_dir.is_dir()
    assert (papers_keep / "keep.txt").read_text(encoding="utf-8") == "KEEP"


# ---------------------------------------------------------------------------
# 4. Host 头白名单校验（防御 DNS Rebinding）
# ---------------------------------------------------------------------------


def test_host_header_whitelist_blocks_dns_rebinding(tmp_path, monkeypatch):
    monkeypatch.setenv("PAPER_SPLITTER_HOME", str(tmp_path))

    with TestClient(create_app()) as client:
        r_get = client.get("/api/papers", headers={"Host": "evil.attacker.com:4100"})
        assert r_get.status_code == 403
        assert r_get.json() == {"detail": "Forbidden host"}

        files = {"file": ("x.docx", io.BytesIO(b"PK\x03\x04fake"), "application/octet-stream")}
        r_post = client.post("/api/papers", files=files, headers={"Host": "evil.attacker.com:4100"})
        assert r_post.status_code == 403
        assert r_post.json() == {"detail": "Forbidden host"}

        # 合法本地 Host 全部放行
        for valid_host in ("127.0.0.1:4100", "localhost:4100", "[::1]:4100", "::1", "testserver"):
            ok = client.get("/api/papers", headers={"Host": valid_host})
            assert ok.status_code == 200, f"Host={valid_host!r} should be allowed"

        # 显式配置 PAPER_SPLITTER_HOST 局域网 IP 时动态放行
        monkeypatch.setenv("PAPER_SPLITTER_HOST", "192.168.10.25")
        ok_lan = client.get("/api/papers", headers={"Host": "192.168.10.25:4100"})
        assert ok_lan.status_code == 200


# ---------------------------------------------------------------------------
# 5. 状态变更请求 Origin / Sec-Fetch-Site 校验（防御跨站简单请求 CSRF）
# ---------------------------------------------------------------------------


def test_csrf_origin_and_sec_fetch_site_protection(tmp_path, monkeypatch):
    monkeypatch.setenv("PAPER_SPLITTER_HOME", str(tmp_path))
    app = create_app()
    engine = get_engine()

    # 预先插入一份待保护试卷用于测试跨站 DELETE 不会误删数据
    with session_scope(engine) as s:
        s.add(Paper(
            id="01HX_EXISTING_PAPER",
            filename="keep.docx",
            file_path="papers/01HX_EXISTING_PAPER/original.docx",
            file_type="docx",
            status="done",
            content_hash="hash_keep",
        ))

    malicious_headers_list = [
        {"Origin": "https://evil.example"},
        {"Origin": "http://attacker.com"},
        {"Origin": "null"},
        {"Sec-Fetch-Site": "cross-site"},
    ]

    with TestClient(app) as client:
        before_papers = client.get("/api/papers").json()

        for bad_headers in malicious_headers_list:
            r_upload = client.post(
                "/api/papers",
                files={"file": ("csrf.docx", io.BytesIO(b"PK\x03\x04fake"), "application/octet-stream")},
                headers=bad_headers,
            )
            assert r_upload.status_code == 403, f"headers={bad_headers} upload expected 403"

            r_paste = client.post(
                "/api/papers/scratchpad/paste/preview",
                data={"mode": "paste", "text": "5. 跨站题 A. 1 B. 2 C. 3 D. 4"},
                headers=bad_headers,
            )
            assert r_paste.status_code == 403, f"headers={bad_headers} paste expected 403"

            r_del = client.delete(
                "/api/papers/01HX_EXISTING_PAPER",
                headers=bad_headers,
            )
            assert r_del.status_code == 403, f"headers={bad_headers} delete expected 403"

        # 确认跨站请求未创建任何新试卷，也未删除已有试卷
        after_papers = client.get("/api/papers").json()
        assert {p["id"] for p in after_papers} == {p["id"] for p in before_papers}
        assert "01HX_EXISTING_PAPER" in {p["id"] for p in after_papers}

        # 合法本地 Origin 与无 Origin 的 TestClient 正常成功
        for ok_headers in (
            {"Origin": "http://127.0.0.1:4100"},
            {"Origin": "http://localhost:5173"},
            {"Origin": "http://[::1]:4100"},
            {},
        ):
            r_ok_paste = client.post(
                "/api/papers/scratchpad/paste/preview",
                data={"mode": "paste", "text": "5. 本地合法题 A. 1 B. 2 C. 3 D. 4"},
                headers=ok_headers,
            )
            assert r_ok_paste.status_code == 200, f"headers={ok_headers} expected 200"

        r_ok_upload = client.post(
            "/api/papers",
            files={"file": ("legit.docx", io.BytesIO(b"PK\x03\x04legit"), "application/octet-stream")},
            headers={"Origin": "http://127.0.0.1:4100"},
        )
        assert r_ok_upload.status_code == 201

        r_ok_del = client.delete(
            "/api/papers/01HX_EXISTING_PAPER",
            headers={"Origin": "http://localhost:5173"},
        )
        assert r_ok_del.status_code == 204


# ---------------------------------------------------------------------------
# 6. XML / XSLT 安全解析纵深防御（禁 XXE / 禁实体展开 / XSLT 并发安全）
# ---------------------------------------------------------------------------


def test_xml_parsers_block_xxe_and_entity_expansion_without_crashing(tmp_path):
    secret_file = tmp_path / "xxe_secret.txt"
    secret_token = "TOP_SECRET_XXE_TOKEN_9912"
    secret_file.write_text(secret_token, encoding="utf-8")
    secret_uri = secret_file.resolve().as_uri()
    internal_token = "EXPANDED_INTERNAL_ENTITY_7731"

    omml_xxe = (
        f'<!DOCTYPE foo [<!ENTITY xxe SYSTEM "{secret_uri}">]>'
        '<m:oMath xmlns:m="http://schemas.openxmlformats.org/officeDocument/2006/math">'
        "<m:r><m:t>&xxe;</m:t></m:r></m:oMath>"
    )
    omml_internal_entity = (
        f'<!DOCTYPE foo [<!ENTITY ent "{internal_token}">]>'
        '<m:oMath xmlns:m="http://schemas.openxmlformats.org/officeDocument/2006/math">'
        "<m:r><m:t>&ent;</m:t></m:r></m:oMath>"
    )

    # 1) omml_to_mathml
    res_omml_xxe = omml_to_mathml(omml_xxe)
    assert res_omml_xxe is None or secret_token not in res_omml_xxe
    res_omml_ent = omml_to_mathml(omml_internal_entity)
    assert res_omml_ent is None or internal_token not in res_omml_ent

    # 2) mathml_to_omml
    mathml_xxe = (
        f'<!DOCTYPE foo [<!ENTITY xxe SYSTEM "{secret_uri}">]>'
        '<math xmlns="http://www.w3.org/1998/Math/MathML"><mi>&xxe;</mi></math>'
    )
    mathml_internal_entity = (
        f'<!DOCTYPE foo [<!ENTITY ent "{internal_token}">]>'
        '<math xmlns="http://www.w3.org/1998/Math/MathML"><mi>&ent;</mi></math>'
    )
    res_m2o_xxe = mathml_to_omml(mathml_xxe)
    if res_m2o_xxe is not None:
        assert secret_token not in etree.tostring(res_m2o_xxe, encoding="unicode")
    res_m2o_ent = mathml_to_omml(mathml_internal_entity)
    if res_m2o_ent is not None:
        assert internal_token not in etree.tostring(res_m2o_ent, encoding="unicode")

    # 3) render_docx 导出不读取外部实体、不展开自定义实体、不生成损坏的 docx XML
    for payload_xml in (omml_xxe, omml_internal_entity):
        rows = [{
            "slot": "question",
            "display_number": 1,
            "block": {
                "id": "b1",
                "paper_id": "p1",
                "type": "essay",
                "original_number": 1,
                "content_text": "求值：⟦F1⟧",
                "formulas": [{"placeholder": "⟦F1⟧", "kind": "omml", "xml": payload_xml}],
                "tables": [],
            },
        }]
        docx_bytes = render_docx({"title": "安全测试", "answer_display_mode": "per_question"}, rows)
        doc = Document(io.BytesIO(docx_bytes))
        full_text = "\n".join(p.text for p in doc.paragraphs)
        raw_doc_xml = etree.tostring(doc.element, encoding="unicode")
        assert secret_token not in full_text and secret_token not in raw_doc_xml
        assert internal_token not in full_text and internal_token not in raw_doc_xml


def test_xslt_concurrent_thread_safety_and_access_control():
    import paper_splitter.services.omml2mathml as omml_mod

    valid_omml = (
        '<m:oMath xmlns:m="http://schemas.openxmlformats.org/officeDocument/2006/math">'
        "<m:r><m:t>x+1</m:t></m:r></m:oMath>"
    )
    mtef_ast = etree.fromstring(
        "<root><mtef><equation_options>inline</equation_options>"
        "<slot><char><mt_code_value>x</mt_code_value><typeface>variable</typeface></char></slot>"
        "</mtef></root>"
    )

    def _run_once(_: int) -> tuple[str | None, str]:
        return omml_to_mathml(valid_omml), mtef_xslt.transform(mtef_ast)

    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(_run_once, range(32)))

    assert all(r[0] is not None and "<mi>x</mi>" in r[0] for r in results)
    assert all("<math>" in r[1] for r in results)

    # 确认两个 XSLT 模块均使用模块级 Lock 保护
    assert hasattr(omml_mod, "_XSLT_LOCK") and hasattr(omml_mod._XSLT_LOCK, "acquire")
    assert hasattr(mtef_xslt, "_XSLT_LOCK") and hasattr(mtef_xslt._XSLT_LOCK, "acquire")


# ---------------------------------------------------------------------------
# 7. config.yaml server.host 联动白名单、127.0.0.1:5173 CORS 与 delete_block ID 校验
# ---------------------------------------------------------------------------


def test_config_yaml_server_host_allowed_and_cors_127_5173(tmp_path, monkeypatch):
    monkeypatch.setenv("PAPER_SPLITTER_HOME", str(tmp_path))
    monkeypatch.delenv("PAPER_SPLITTER_HOST", raising=False)
    (tmp_path / "config.yaml").write_text(
        'server:\n  host: "192.168.10.88"\n  port: 4100\n',
        encoding="utf-8",
    )

    with TestClient(create_app()) as client:
        r_get = client.get(
            "/api/papers",
            headers={"Host": "192.168.10.88:4100"},
        )
        assert r_get.status_code == 200

        r_post = client.post(
            "/api/projects",
            json={"name": "LAN项目"},
            headers={
                "Host": "192.168.10.88:4100",
                "Origin": "http://192.168.10.88:4100",
            },
        )
        assert r_post.status_code == 201

        r_evil = client.get(
            "/api/papers",
            headers={"Host": "evil.attacker.com"},
        )
        assert r_evil.status_code == 403

        r_cors = client.options(
            "/api/papers",
            headers={
                "Host": "127.0.0.1:4100",
                "Origin": "http://127.0.0.1:5173",
                "Access-Control-Request-Method": "GET",
            },
        )
        assert r_cors.status_code == 200
        assert r_cors.headers.get("access-control-allow-origin") == "http://127.0.0.1:5173"


def test_delete_block_rejects_unsafe_id(tmp_path, monkeypatch):
    monkeypatch.setenv("PAPER_SPLITTER_HOME", str(tmp_path))
    with TestClient(create_app()) as client:
        for bad_id in ("%2e%2e", "..%5cpapers", "foo..bar"):
            r = client.delete(f"/api/blocks/{bad_id}")
            assert r.status_code == 400, f"bid={bad_id!r} expected 400, got {r.status_code}"

