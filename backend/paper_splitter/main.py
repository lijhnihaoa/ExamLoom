from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import urlsplit
import asyncio
import os
import time
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from paper_splitter.config import load_config
from paper_splitter.routers import health, papers
from paper_splitter.routers import projects
from paper_splitter.routers import blocks
from paper_splitter.routers import paste
from paper_splitter.routers.papers import get_engine
from paper_splitter.services.paths import UnsafePathError, data_home, resolve_media_path
from paper_splitter.services.formula_preview import CONCURRENCY, _SOFFICE_BATCH_SIZE
from paper_splitter.services.parse_queue import ParseQueue
from paper_splitter.services.scratch_tmp import cleanup_expired
from paper_splitter.db import dispose_engine, session_scope
from paper_splitter.models.block import Block
from paper_splitter.models.paper import Paper


_DEFAULT_ALLOWED_HOSTS = frozenset({
    "127.0.0.1",
    "localhost",
    "::1",
    "[::1]",
    "testserver",
})
_UNSAFE_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})


def _extract_host(raw_host: str) -> str | None:
    """从 Host 头提取去端口后的小写主机名（兼容 IPv6 方括号语法）。"""
    host = raw_host.strip().lower()
    if not host or any(ch in host for ch in ("/", "\\", "@", " ", "\t", ",")):
        return None
    if host.startswith("["):
        end = host.find("]")
        if end == -1:
            return None
        ipv6 = host[1:end]
        rest = host[end + 1:]
        if rest:
            if not rest.startswith(":") or not rest[1:].isdigit():
                return None
        return ipv6
    if host.count(":") > 1:
        return host
    if ":" in host:
        name, port = host.split(":", 1)
        if not name or not port.isdigit():
            return None
        return name
    return host


def _allowed_hosts() -> set[str]:
    allowed = set(_DEFAULT_ALLOWED_HOSTS)
    for raw in (os.environ.get("PAPER_SPLITTER_HOST"),):
        host = (raw or "").strip()
        if host and host != "*":
            parsed = _extract_host(host)
            if parsed and parsed not in {"0.0.0.0", "::"}:
                allowed.add(parsed)
    try:
        cfg_host = (load_config().server.host or "").strip()
    except Exception:
        cfg_host = ""
    if cfg_host and cfg_host != "*":
        parsed = _extract_host(cfg_host)
        if parsed and parsed not in {"0.0.0.0", "::"}:
            allowed.add(parsed)
    return allowed


def _is_allowed_origin(raw_origin: str, allowed_hosts: set[str]) -> bool:
    """校验 Origin 头是否属于允许的本地源。"""
    origin = raw_origin.strip()
    if not origin or origin.lower() == "null":
        return False
    if origin.lower() == "testserver":
        return True
    try:
        parts = urlsplit(origin)
        _ = parts.port  # 触发非法端口 ValueError
    except ValueError:
        return False
    if parts.scheme.lower() not in {"http", "https"}:
        return False
    if parts.username or parts.password or parts.path or parts.query or parts.fragment:
        return False
    hostname = (parts.hostname or "").lower()
    if not hostname or hostname in {"0.0.0.0", "::"}:
        return False
    return hostname in allowed_hosts


def _frontend_dist() -> Path:
    """前端静态资源目录。PAPER_SPLITTER_FRONTEND_DIST 优先（打包/冻结用），
    否则回落源码树 backend/../frontend/dist。"""
    env = os.environ.get("PAPER_SPLITTER_FRONTEND_DIST")
    if env:
        return Path(env)
    return Path(__file__).resolve().parents[2] / "frontend" / "dist"


def _ensure_scratchpad(engine) -> None:
    with session_scope(engine) as s:
        if s.get(Paper, "scratchpad") is None:
            now = int(time.time())
            s.add(Paper(
                id="scratchpad",
                filename="散题集",
                file_path="",
                file_type="scratchpad",
                status="ready",
                progress=100,
                created_at=now,
                updated_at=now,
            ))


_TERMINAL_PAPER_STATES = ("done", "failed", "ready")
_STRUCTURE_STORED_STATES = ("structure_ready", "preview_ready", "partial_ready", "media_ready")


def _scan_and_reset_incomplete_papers(engine) -> list[tuple[str, Path, bool]]:
    """启动自愈：扫描残留非终态试卷。

    - 原文件存在且处于结构已入库态（structure_ready/preview_ready/partial_ready/media_ready）
      且库内已有 Block 记录：绝不删既有 Block（防止 ON DELETE CASCADE 抹掉用户已排入
      ProjectBlock 画布的题目引用），仅补跑媒体预览收尾阶段；
    - 原文件存在但尚未完成结构入库（或尚无 Block 记录）：清理半成品 Block，重置待全量续跑；
    - 原文件缺失或路径非法：标记 failed，允许用户重新上传同 Hash 文件。
    """
    to_requeue: list[tuple[str, Path, bool]] = []
    now = int(time.time())
    with session_scope(engine) as s:
        rows = (
            s.query(Paper)
            .filter(Paper.id != "scratchpad", Paper.status.notin_(_TERMINAL_PAPER_STATES))
            .all()
        )
        for p in rows:
            src: Path | None = None
            try:
                candidate = resolve_media_path(p.file_path)
                if candidate.is_file():
                    src = candidate
            except UnsafePathError:
                src = None

            if src is not None:
                has_blocks = s.query(Block).filter_by(paper_id=p.id).count() > 0
                if p.status in _STRUCTURE_STORED_STATES and has_blocks:
                    to_requeue.append((p.id, src, True))
                    continue

                # 尚未进入结构已入库态（或尚无 Block），清理半成品块避免重跑翻倍
                s.query(Block).filter_by(paper_id=p.id).update(
                    {Block.paired_block_id: None}, synchronize_session=False,
                )
                s.query(Block).filter_by(paper_id=p.id).delete(synchronize_session=False)
                p.status = "queued"
                p.progress = 0
                p.stage_message = "queued"
                p.error_message = None
                p.updated_at = now
                to_requeue.append((p.id, src, False))
            else:
                p.status = "failed"
                p.stage_message = "failed"
                p.error_message = "服务重启时原卷文件缺失，请重新上传"
                p.updated_at = now
    return to_requeue


async def _recover_incomplete_papers(engine, queue: ParseQueue) -> None:
    to_requeue = await asyncio.to_thread(_scan_and_reset_incomplete_papers, engine)
    for pid, src, media_only in to_requeue:
        if media_only:
            await queue.enqueue_media_resume(pid)
        else:
            await queue.enqueue(pid, src)


def create_app() -> FastAPI:
    print(
        f"[paper_splitter] soffice concurrency={CONCURRENCY} "
        f"batch_size={_SOFFICE_BATCH_SIZE} "
        f"(override env: PAPER_SPLITTER_CONCURRENCY)",
        flush=True,
    )
    app_db_path = data_home() / "paper_splitter.db"
    queue = ParseQueue(get_engine, concurrency=CONCURRENCY)

    async def _scratch_cleanup_loop():
        while True:
            try:
                await asyncio.sleep(10 * 60)
                cleanup_expired(max_age_seconds=30 * 60)
            except asyncio.CancelledError:
                break
            except Exception as e:
                print(f"[scratch_cleanup] error: {e}", flush=True)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        await _recover_incomplete_papers(get_engine(), queue)
        queue.start()
        cleanup_task = asyncio.create_task(_scratch_cleanup_loop())
        try:
            yield
        finally:
            cleanup_task.cancel()
            try:
                await cleanup_task
            except asyncio.CancelledError:
                pass
            await queue.stop()
            dispose_engine(data_home() / "paper_splitter.db")
            dispose_engine(app_db_path)

    app = FastAPI(title="织卷 ExamLoom", lifespan=lifespan)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.middleware("http")
    async def local_security_middleware(request: Request, call_next):
        allowed = _allowed_hosts()
        host_headers = request.headers.getlist("host")
        if len(host_headers) != 1:
            return JSONResponse({"detail": "Forbidden host"}, status_code=403)
        req_host = _extract_host(host_headers[0])
        if not req_host or req_host not in allowed:
            return JSONResponse({"detail": "Forbidden host"}, status_code=403)

        if request.method.upper() in _UNSAFE_METHODS:
            origin_headers = request.headers.getlist("origin")
            if origin_headers:
                if len(origin_headers) != 1 or not _is_allowed_origin(origin_headers[0], allowed):
                    return JSONResponse({"detail": "Forbidden origin"}, status_code=403)
            else:
                sec_fetch_site = request.headers.get("sec-fetch-site", "").strip().lower()
                if sec_fetch_site == "cross-site":
                    return JSONResponse({"detail": "Forbidden origin"}, status_code=403)

        return await call_next(request)

    app.include_router(health.router)
    app.include_router(papers.router)
    app.include_router(projects.router)
    app.include_router(blocks.router)
    app.include_router(paste.router)
    app.state.parse_queue = queue

    # 散题集虚拟卷：生产由 alembic migration 写入；dev/测试用 create_all 不跑 migration，
    # 这里幂等兜底，确保 confirm endpoint 永远能找到 scratchpad paper。
    _ensure_scratchpad(get_engine())

    # 将构建好的前端资源挂到根路径；/api/* 由上面的 router 优先处理
    scratch_tmp_dir = data_home() / "scratch_tmp"
    scratch_tmp_dir.mkdir(parents=True, exist_ok=True)
    app.mount("/media/scratch_tmp", StaticFiles(directory=str(scratch_tmp_dir)), name="scratch_tmp")

    frontend_dist = _frontend_dist()
    if frontend_dist.exists():
        app.mount("/", StaticFiles(directory=str(frontend_dist), html=True), name="frontend")

    return app
