from __future__ import annotations

from types import SimpleNamespace

from tank_combat.agents import OpenRouterAgent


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
