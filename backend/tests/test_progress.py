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


def test_bus_unsubscribe_removes_empty_paper_key():
    bus = ProgressBus()
    q1 = bus.subscribe("paper_x")
    q2 = bus.subscribe("paper_x")

    bus.unsubscribe("paper_x", q1)
    assert "paper_x" in bus._subs
    assert len(bus._subs["paper_x"]) == 1

    bus.unsubscribe("paper_x", q2)
    assert "paper_x" not in bus._subs

    # 重复取消或取消不存在的 paper_id 不应残留空键
    bus.unsubscribe("paper_x", q2)
    bus.unsubscribe("never_seen", q1)
    assert "paper_x" not in bus._subs
    assert "never_seen" not in bus._subs


async def test_progress_endpoint_unsubscribes_if_stream_never_started(tmp_path, monkeypatch):
    """progress 端点在响应流尚未迭代前，不应提前挂载泄漏订阅。"""
    from paper_splitter.routers.papers import progress
    from paper_splitter.services.progress import bus

    bus._subs.pop("p_unstarted", None)
    resp = await progress("p_unstarted", engine=None)
    assert resp is not None
    assert "p_unstarted" not in bus._subs
