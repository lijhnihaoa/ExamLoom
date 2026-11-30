import asyncio
from collections import defaultdict


class ProgressBus:
    def __init__(self):
        self._subs: dict[str, list[asyncio.Queue]] = defaultdict(list)

    def subscribe(self, paper_id: str) -> asyncio.Queue:
        q: asyncio.Queue = asyncio.Queue(maxsize=256)
        self._subs[paper_id].append(q)
        return q

    def unsubscribe(self, paper_id: str, q: asyncio.Queue) -> None:
        if q in self._subs[paper_id]:
            self._subs[paper_id].remove(q)

    async def publish(self, paper_id: str, event: dict) -> None:
        for q in list(self._subs.get(paper_id, [])):
            try:
                q.put_nowait(event)
            except asyncio.QueueFull:
                pass


bus = ProgressBus()
