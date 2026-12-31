import asyncio
from pathlib import Path
from typing import Callable

from paper_splitter.parsers.pipeline import parse_and_store, resume_media_and_finalize


class ParseQueue:
    """进程内异步解析队列。由 FastAPI lifespan 拉起 / 关闭。"""

    def __init__(self, engine_factory: Callable, concurrency: int = 2):
        self._q: asyncio.Queue = asyncio.Queue()
        self._engine_factory = engine_factory
        self._concurrency = concurrency
        self._workers: list[asyncio.Task] = []
        self._cancelled: set[str] = set()
        self._tracked: set[str] = set()

    def start(self) -> None:
        for _ in range(self._concurrency):
            self._workers.append(asyncio.create_task(self._worker()))

    async def stop(self) -> None:
        for w in self._workers:
            w.cancel()
        # 等待 cancel 完成，避免 event loop 关闭时 warning
        for w in self._workers:
            try:
                await w
            except (asyncio.CancelledError, Exception):
                pass
        self._workers.clear()

    def cancel(self, paper_id: str) -> None:
        """标记指定试卷已取消，排队中任务直接跳过，执行中任务在阶段边界中止。"""
        self._cancelled.add(paper_id)

    def is_cancelled(self, paper_id: str) -> bool:
        return paper_id in self._cancelled

    async def enqueue(self, paper_id: str, path: Path) -> bool:
        if paper_id in self._tracked:
            return False
        self._cancelled.discard(paper_id)
        self._tracked.add(paper_id)
        await self._q.put(("full", paper_id, path))
        return True

    async def enqueue_media_resume(self, paper_id: str) -> bool:
        """仅补跑媒体预览收尾阶段（保留已入库 Block 及画布引用）。"""
        if paper_id in self._tracked:
            return False
        self._cancelled.discard(paper_id)
        self._tracked.add(paper_id)
        await self._q.put(("media_only", paper_id, None))
        return True

    async def join(self) -> None:
        """测试辅助：等待队列清空。"""
        await self._q.join()

    async def _worker(self) -> None:
        while True:
            mode, pid, path = await self._q.get()
            try:
                if self.is_cancelled(pid):
                    continue
                cancel_cb = lambda p=pid: self.is_cancelled(p)
                if mode == "media_only":
                    await resume_media_and_finalize(
                        self._engine_factory(),
                        pid,
                        should_cancel=cancel_cb,
                    )
                else:
                    await parse_and_store(
                        self._engine_factory(),
                        pid,
                        path,
                        should_cancel=cancel_cb,
                    )
            except Exception as e:
                # 兜底打印，避免吞掉；parse_and_store 已处理业务异常
                print("parse worker error:", e)
            finally:
                self._tracked.discard(pid)
                self._cancelled.discard(pid)
                self._q.task_done()
