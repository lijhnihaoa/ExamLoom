import asyncio
from pathlib import Path
from typing import Callable

from paper_splitter.parsers.pipeline import parse_and_store


class ParseQueue:
    """进程内异步解析队列。由 FastAPI lifespan 拉起 / 关闭。"""

    def __init__(self, engine_factory: Callable, concurrency: int = 2):
        self._q: asyncio.Queue = asyncio.Queue()
        self._engine_factory = engine_factory
        self._concurrency = concurrency
        self._workers: list[asyncio.Task] = []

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

    async def enqueue(self, paper_id: str, path: Path) -> None:
        await self._q.put((paper_id, path))

    async def join(self) -> None:
        """测试辅助：等待队列清空。"""
        await self._q.join()

    async def _worker(self) -> None:
        while True:
            pid, path = await self._q.get()
            try:
                await parse_and_store(self._engine_factory(), pid, path)
            except Exception as e:
                # 兜底打印，避免吞掉；parse_and_store 已处理业务异常
                print("parse worker error:", e)
            finally:
                self._q.task_done()
