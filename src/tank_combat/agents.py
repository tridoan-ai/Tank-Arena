from __future__ import annotations

import asyncio
from concurrent.futures import Future
from dataclasses import dataclass, field
import json
import math
import os
from threading import Event, Lock, Thread
import time
from typing import Protocol


@dataclass(frozen=True, slots=True)
class AgentReply:
    agent_id: str
    observation_ms: int
    sent_at: float
    received_at: float
    raw: str | None
    error: str | None = None
    usage: dict[str, int | float] = field(default_factory=dict)

    @property
    def latency_ms(self) -> int:
        return round((self.received_at - self.sent_at) * 1000)


class AgentClient(Protocol):
    id: str

    def decide(self, system_prompt: str, observation: dict) -> AgentReply: ...


class FakeAgent:
    def __init__(self, agent_id: str, delay_s: float = 0.15, plan_steps: int = 15) -> None:
        self.id = agent_id
        self.delay_s = delay_s
        self.plan_steps = plan_steps
        self._cancel = Event()

    def decide(self, system_prompt: str, observation: dict) -> AgentReply:
        sent = time.monotonic()
        if self._cancel.wait(self.delay_s):
            return AgentReply(self.id, observation["observed_at_ms"], sent, time.monotonic(), None, error="cancelled")
        me = observation["self"]["position"]
        enemies = [enemy for enemy in observation["enemies"] if enemy["alive"]]
        if enemies:
            target = min(enemies, key=lambda enemy: (enemy["position"][0] - me[0]) ** 2 + (enemy["position"][1] - me[1]) ** 2)
            aim = [target["position"][0] - me[0], target["position"][1] - me[1]]
            distance_sq = aim[0] ** 2 + aim[1] ** 2
            move = aim if distance_sq > 36 else [-aim[1], aim[0]]
            fire = True
        else:
            aim, move, fire = [1, 0], [0, 0], False
        raw = json.dumps([{"move": move, "aim": aim, "fire": fire, "shots": 1 if fire else 0}] * self.plan_steps)
        return AgentReply(self.id, observation["observed_at_ms"], sent, time.monotonic(), raw)

    def close(self) -> None:
        self._cancel.set()


class OpenRouterAgent:
    def __init__(self, agent_id: str, model: str, timeout_s: float, plan_steps: int = 15) -> None:
        if not model:
            raise ValueError(f"model slug missing for {agent_id}; set it in config.yaml")
        key = os.environ.get("OPENROUTER_API_KEY")
        if not key:
            raise ValueError("OPENROUTER_API_KEY is required for live mode")
        from openai import AsyncOpenAI

        self.id = agent_id
        self.model = model
        self.plan_steps = plan_steps
        self.client = AsyncOpenAI(api_key=key, base_url="https://openrouter.ai/api/v1", timeout=timeout_s, max_retries=0)
        self._loop = asyncio.new_event_loop()
        self._lock = Lock()
        self._pending: set[Future] = set()
        self._closed = False
        self._thread = Thread(target=self._run_loop, name=f"openrouter-{agent_id}", daemon=True)
        self._thread.start()

    def _run_loop(self) -> None:
        asyncio.set_event_loop(self._loop)
        self._loop.run_forever()
        self._loop.close()

    async def _request(self, system_prompt: str, observation: dict) -> tuple[str, dict[str, int | float]]:
        response = await self.client.chat.completions.create(
            model=self.model,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": json.dumps(observation, separators=(",", ":"))},
            ],
            max_tokens=max(160, self.plan_steps * 80),
            temperature=0,
            extra_body={"usage": {"include": True}},
        )
        raw = response.choices[0].message.content
        if not isinstance(raw, str):
            choice = response.choices[0]
            finish_reason = getattr(choice, "finish_reason", None)
            completion_tokens = getattr(response.usage, "completion_tokens", None) if response.usage else None
            raise ValueError(f"model returned no text action (finish_reason={finish_reason}, completion_tokens={completion_tokens})")
        usage = {}
        if response.usage is not None:
            usage = {key: int(value) for key in ("prompt_tokens", "completion_tokens", "total_tokens")
                     if (value := getattr(response.usage, key, None)) is not None}
            cost = getattr(response.usage, "cost", None)
            if cost is None:
                cost = (getattr(response.usage, "model_extra", None) or {}).get("cost")
            if isinstance(cost, (int, float)) and math.isfinite(cost):
                usage["cost"] = float(cost)
        return raw, usage

    def decide(self, system_prompt: str, observation: dict) -> AgentReply:
        sent = time.monotonic()
        try:
            with self._lock:
                if self._closed:
                    raise RuntimeError("agent closed")
                future = asyncio.run_coroutine_threadsafe(self._request(system_prompt, observation), self._loop)
                self._pending.add(future)
            try:
                raw, usage = future.result()
            finally:
                with self._lock:
                    self._pending.discard(future)
            return AgentReply(self.id, observation["observed_at_ms"], sent, time.monotonic(), raw, usage=usage)
        except Exception as exc:
            return AgentReply(self.id, observation["observed_at_ms"], sent, time.monotonic(), None, error=f"{type(exc).__name__}: {exc}")

    def close(self) -> None:
        with self._lock:
            if self._closed:
                return
            self._closed = True
            pending = tuple(self._pending)
        for future in pending:
            future.cancel()

        async def shutdown() -> None:
            current = asyncio.current_task()
            tasks = [task for task in asyncio.all_tasks() if task is not current]
            for task in tasks:
                task.cancel()
            if tasks:
                await asyncio.gather(*tasks, return_exceptions=True)
            await self.client.close()

        completion = asyncio.run_coroutine_threadsafe(shutdown(), self._loop)
        completion.add_done_callback(lambda _future: self._loop.call_soon_threadsafe(self._loop.stop))
