import asyncio


class ProgressBus:
    def __init__(self):
        self._subs: dict[str, list[asyncio.Queue]] = {}

    def subscribe(self, paper_id: str) -> asyncio.Queue:
        q: asyncio.Queue = asyncio.Queue(maxsize=256)
        self._subs.setdefault(paper_id, []).append(q)
        return q

    def unsubscribe(self, paper_id: str, q: asyncio.Queue) -> None:
        subs = self._subs.get(paper_id)
        if not subs:
            return
        if q in subs:
            subs.remove(q)
        if not subs:
            self._subs.pop(paper_id, None)

    async def publish(self, paper_id: str, event: dict) -> None:
        for q in list(self._subs.get(paper_id, [])):
            try:
                q.put_nowait(event)
            except asyncio.QueueFull:
                pass


bus = ProgressBus()
