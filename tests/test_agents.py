from __future__ import annotations

import asyncio
from threading import Event, Thread
from types import SimpleNamespace

from tank_combat.agents import FakeAgent, OpenRouterAgent


def test_closing_fake_agent_interrupts_simulated_delay() -> None:
    agent = FakeAgent("a", delay_s=10)
    replies = []
    worker = Thread(target=lambda: replies.append(agent.decide("rules", {"observed_at_ms": 0})))
    worker.start()
    agent.close()
    worker.join(1)
    assert not worker.is_alive()
    assert replies[0].error is not None


def test_closing_openrouter_agent_cancels_inflight_request(monkeypatch) -> None:
    started = Event()
    cancelled = Event()
    closed = Event()

    class FakeAsyncClient:
        def __init__(self, **_kwargs) -> None:
            self.chat = SimpleNamespace(completions=SimpleNamespace(create=self.create))

        async def create(self, **_kwargs):
            started.set()
            try:
                await asyncio.Event().wait()
            except asyncio.CancelledError:
                cancelled.set()
                raise

        async def close(self) -> None:
            closed.set()

    monkeypatch.setenv("OPENROUTER_API_KEY", "test-key")
    monkeypatch.setattr("openai.AsyncOpenAI", FakeAsyncClient)
    agent = OpenRouterAgent("a", "test/model", timeout_s=30)
    replies = []
    worker = Thread(target=lambda: replies.append(agent.decide("rules", {"observed_at_ms": 0})))
    worker.start()
    assert started.wait(1)
    agent.close()
    worker.join(1)
    assert not worker.is_alive()
    assert replies[0].error is not None
    assert cancelled.wait(1)
    assert closed.wait(1)
    agent._thread.join(1)
    assert not agent._thread.is_alive()


def test_openrouter_agent_requests_and_records_cost(monkeypatch) -> None:
    calls = []

    class FakeAsyncClient:
        def __init__(self, **_kwargs) -> None:
            self.chat = SimpleNamespace(completions=SimpleNamespace(create=self.create))

        async def create(self, **kwargs):
            calls.append(kwargs)
            return SimpleNamespace(
                choices=[SimpleNamespace(message=SimpleNamespace(content='{"move":[0,0],"aim":[1,0],"fire":false}'))],
                usage=SimpleNamespace(prompt_tokens=10, completion_tokens=5, total_tokens=15, cost=0.0025),
            )

        async def close(self) -> None:
            pass

    monkeypatch.setenv("OPENROUTER_API_KEY", "test-key")
    monkeypatch.setattr("openai.AsyncOpenAI", FakeAsyncClient)
    agent = OpenRouterAgent("a", "test/model", timeout_s=30)
    try:
        reply = agent.decide("rules", {"observed_at_ms": 0})
        assert reply.error is None
        assert reply.usage == {"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15, "cost": 0.0025}
        assert calls[0]["extra_body"] == {"usage": {"include": True}}
    finally:
        agent.close()
