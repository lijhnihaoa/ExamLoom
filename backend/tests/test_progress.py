import asyncio
import pytest
from paper_splitter.services.progress import ProgressBus


async def test_bus_multi_subscriber():
    bus = ProgressBus()
    q1 = bus.subscribe("paper1")
    q2 = bus.subscribe("paper1")
    await bus.publish("paper1", {"stage": "splitting", "progress": 10})
    e1 = await asyncio.wait_for(q1.get(), 1)
    e2 = await asyncio.wait_for(q2.get(), 1)
    assert e1 == e2 == {"stage": "splitting", "progress": 10}
