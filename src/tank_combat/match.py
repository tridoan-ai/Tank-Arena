from __future__ import annotations

from collections import deque
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass, field
import time

from .agents import AgentClient, AgentReply
from .models import Action, GameEvent, WorldState
from .protocol import ProtocolError, build_observation, parse_plan
from .results import ResultRecorder
from .simulation import Simulation


@dataclass(frozen=True, slots=True)
class MatchStatus:
    running: bool
    pending_ids: tuple[str, ...]
    last_latency_ms: dict[str, int] = field(default_factory=dict)
    errors: dict[str, str] = field(default_factory=dict)


@dataclass(slots=True)
class ActivePlan:
    actions: tuple[Action, ...]
    request_id: int
    start_ms: int
    next_step_ms: int
    index: int = 0


class MatchController:
    def __init__(self, simulation: Simulation, agents: dict[str, AgentClient], system_prompt: str, recorder: ResultRecorder | None = None) -> None:
        if not set(agents).issubset(simulation.tanks):
            raise ValueError("agent ID has no tank")
        self.simulation = simulation
        self.agents = agents
        self.system_prompt = system_prompt
        self.recorder = recorder
        self.executor = ThreadPoolExecutor(max_workers=max(1, len(agents)), thread_name_prefix="tank-agent")
        self.pending: dict[str, Future[AgentReply]] = {}
        self.pending_request_ids: dict[str, int] = {}
        self.next_request_id = 1
        self.history: deque[WorldState] = deque([simulation.snapshot()], maxlen=12)
        self.agent_events: list[dict] = []
        self.last_latency_ms: dict[str, int] = {}
        self.errors: dict[str, str] = {}
        self.plans: dict[str, ActivePlan] = {}
        self.queued_plans: dict[str, ActivePlan] = {}
        self._recorded_game_events = len(simulation.events)
        self.started = False
        self.closed = False

    def _submit(self, tank_id: str) -> None:
        if self.closed or self.simulation.finished or tank_id not in self.agents or not self.simulation.tanks[tank_id].alive or tank_id in self.pending or tank_id in self.queued_plans:
            return
        world = self.simulation.snapshot()
        observation = build_observation(world, tank_id, tuple(self.history))
        request_id = self.next_request_id
        self.next_request_id += 1
        self.pending[tank_id] = self.executor.submit(self.agents[tank_id].decide, self.system_prompt, observation)
        self.pending_request_ids[tank_id] = request_id
        if self.recorder is not None:
            self.recorder.record_event({
                "kind": "request", "request_id": request_id, "agent_id": tank_id,
                "observed_at_ms": world.t_ms, "observation": observation,
            })

    def start(self) -> None:
        if self.started:
            return
        self.started = True
        for tank_id in self.agents:
            self._submit(tank_id)

    def _consume(self, reply: AgentReply, request_id: int) -> None:
        tank_id = reply.agent_id
        self.last_latency_ms[tank_id] = reply.latency_ms
        event = {
            "kind": "reply",
            "agent_id": tank_id,
            "request_id": request_id,
            "observed_at_ms": reply.observation_ms,
            "applied_at_ms": self.simulation.t_ms,
            "latency_ms": reply.latency_ms,
            "raw": reply.raw,
            "usage": reply.usage,
        }
        if self.simulation.finished or not self.simulation.tanks[tank_id].alive:
            event["kind"] = "ignored_dead"
        elif reply.error is not None:
            event["kind"] = "api_error"
            event["error"] = reply.error
            self.errors[tank_id] = reply.error
        else:
            try:
                actions = parse_plan(reply.raw or "", self.simulation.config.plan_steps, self.simulation.config.max_shots_per_step)
                plan = ActivePlan(actions, request_id, self.simulation.t_ms, self.simulation.t_ms)
                current = self.plans.get(tank_id)
                if current is not None and (current.index < len(current.actions) or self.simulation.t_ms < current.next_step_ms):
                    self.queued_plans[tank_id] = plan
                else:
                    self.plans[tank_id] = plan
                event["plan_steps"] = len(actions)
                self.errors.pop(tank_id, None)
            except ProtocolError as exc:
                event["kind"] = "invalid_action"
                event["error"] = exc.code
                self.errors[tank_id] = exc.code
        self.agent_events.append(event)
        if self.recorder is not None:
            self.recorder.record_event(event)

    def _collect_completed(self) -> None:
        completed: list[tuple[str, int, AgentReply]] = []
        for tank_id, future in tuple(self.pending.items()):
            if not future.done():
                continue
            del self.pending[tank_id]
            request_id = self.pending_request_ids.pop(tank_id)
            try:
                reply = future.result()
            except Exception as exc:
                now = time.monotonic()
                reply = AgentReply(tank_id, self.simulation.t_ms, now, now, None, error=f"{type(exc).__name__}: {exc}")
            completed.append((tank_id, request_id, reply))
        for tank_id, request_id, reply in sorted(completed, key=lambda item: (item[2].received_at, item[0])):
            self._consume(reply, request_id)
            self._submit(tank_id)

    def _apply_plans(self) -> None:
        for tank_id, plan in tuple(self.plans.items()):
            if self.simulation.finished:
                continue
            if not self.simulation.tanks[tank_id].alive:
                del self.plans[tank_id]
                self.queued_plans.pop(tank_id, None)
                continue
            if plan.index >= len(plan.actions):
                if self.simulation.t_ms < plan.next_step_ms:
                    continue
                replacement = self.queued_plans.pop(tank_id, None)
                if replacement is None:
                    del self.plans[tank_id]
                    continue
                replacement.start_ms = self.simulation.t_ms
                replacement.next_step_ms = self.simulation.t_ms
                self.plans[tank_id] = replacement
                plan = replacement
                self._submit(tank_id)
            if self.simulation.t_ms < plan.next_step_ms:
                continue
            action = plan.actions[plan.index]
            result = self.simulation.apply_action(tank_id, action, self.simulation.t_ms)
            if self.recorder is not None:
                self.recorder.record_event({
                    "kind": "action", "request_id": plan.request_id, "agent_id": tank_id,
                    "step_index": plan.index, "t_ms": self.simulation.t_ms,
                    "move": action.move.as_list(), "aim": action.aim.as_list(), "fire": action.fire,
                    "shots": action.shots if action.shots else int(action.fire),
                    "fired": result.fired,
                })
            plan.index += 1
            plan.next_step_ms = plan.start_ms + round(plan.index * self.simulation.config.step_duration_s * 1000)

    def update(self, dt_s: float) -> list[GameEvent]:
        if not self.started:
            self.start()
        # Replies that arrived since the last frame act on the current state
        # before the next physics tick can kill a tank or end the match.
        self._collect_completed()
        self._apply_plans()
        if self.recorder is not None and dt_s > 0:
            self.recorder.record_event({"kind": "tick", "dt_s": dt_s})
        game_events = self.simulation.step(dt_s)
        if self.recorder is not None:
            for game_event in self.simulation.events[self._recorded_game_events:]:
                self.recorder.record_event({
                    "kind": game_event.type,
                    "t_ms": game_event.t_ms,
                    "actor_id": game_event.actor_id,
                    "target_id": game_event.target_id,
                    **game_event.details,
                    **({"winner_id": game_event.actor_id} if game_event.type == "finish" else {}),
                })
            self._recorded_game_events = len(self.simulation.events)
        if self.simulation.t_ms - self.history[-1].t_ms >= 200:
            self.history.append(self.simulation.snapshot())
        self._collect_completed()
        return game_events

    def status(self) -> MatchStatus:
        return MatchStatus(not self.simulation.finished and not self.closed, tuple(self.pending), dict(self.last_latency_ms), dict(self.errors))

    def close(self) -> None:
        if self.closed:
            return
        self.closed = True
        for tank_id, future in self.pending.items():
            if self.recorder is not None:
                self.recorder.record_event({
                    "kind": "request_cancelled", "request_id": self.pending_request_ids[tank_id],
                    "agent_id": tank_id, "t_ms": self.simulation.t_ms,
                })
            future.cancel()
        self.pending.clear()
        self.pending_request_ids.clear()
        self.executor.shutdown(wait=False, cancel_futures=True)
        for agent in self.agents.values():
            close = getattr(agent, "close", None)
            if callable(close):
                close()
