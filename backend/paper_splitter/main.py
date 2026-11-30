from contextlib import asynccontextmanager
from pathlib import Path
import asyncio
import os
import time
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from paper_splitter.routers import health, papers
from paper_splitter.routers import projects
from paper_splitter.routers import blocks
from paper_splitter.routers import paste
from paper_splitter.routers.papers import get_engine
from paper_splitter.services.paths import data_home
from paper_splitter.services.formula_preview import CONCURRENCY, _SOFFICE_BATCH_SIZE
from paper_splitter.services.parse_queue import ParseQueue
from paper_splitter.services.scratch_tmp import cleanup_expired
from paper_splitter.db import session_scope
from paper_splitter.models.paper import Paper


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


def create_app() -> FastAPI:
    print(
        f"[paper_splitter] soffice concurrency={CONCURRENCY} "
        f"batch_size={_SOFFICE_BATCH_SIZE} "
        f"(override env: PAPER_SPLITTER_CONCURRENCY)",
        flush=True,
    )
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

    app = FastAPI(title="Paper Splitter", lifespan=lifespan)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["http://localhost:5173"],
        allow_methods=["*"],
        allow_headers=["*"],
    )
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
