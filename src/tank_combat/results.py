from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
import json
import os
from pathlib import Path
import statistics
from typing import Collection, Iterable, Sequence

from .maps import MapDefinition
from .models import Action, AgentConfig, GameConfig, Vec2
from .simulation import Simulation


@dataclass(frozen=True, slots=True)
class MatchSpec:
    map_id: str
    seed: int
    assignments: dict[str, str]
    visuals: dict[str, str]


@dataclass(frozen=True, slots=True)
class MatchSummary:
    winner_id: str | None
    duration_ms: int
    survival_ms: dict[str, int]
    damage_dealt: dict[str, int]
    latency_median_ms: dict[str, float]
    latency_p95_ms: dict[str, float]
    calls: dict[str, int]
    errors: dict[str, int]
    total_tokens: dict[str, int]
    cost_credits: dict[str, float]
    kills: dict[str, int] = field(default_factory=dict)
    reward_order: tuple[str, ...] = ("live", "kill")


def build_schedule(map_ids: Sequence[str], agents: Sequence[AgentConfig], seed: int, full_rotation: bool) -> list[MatchSpec]:
    if not 2 <= len(agents) <= 10:
        raise ValueError("schedule requires 2 to 10 agents")
    zones = "ABCDEFGHIJ"
    specs: list[MatchSpec] = []
    for map_index, map_id in enumerate(map_ids):
        rotations = range(10) if full_rotation else (map_index % 10,)
        for rotation in rotations:
            specs.append(MatchSpec(
                map_id=map_id,
                seed=seed,
                assignments={agent.id: zones[(i + rotation) % 10] for i, agent in enumerate(agents)},
                visuals={agent.id: agent.visual_id for agent in agents},
            ))
    return specs


def _redact(value):
    secret = os.environ.get("OPENROUTER_API_KEY")
    if isinstance(value, dict):
        return {key: _redact(item) for key, item in value.items() if key.lower() not in {"api_key", "authorization"}}
    if isinstance(value, list):
        return [_redact(item) for item in value]
    if isinstance(value, str) and secret:
        return value.replace(secret, "[REDACTED]")
    return value


class ResultRecorder:
    def __init__(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        self.path = path
        self._file = path.open("w", encoding="utf-8")

    def record_event(self, event: dict) -> None:
        self._file.write(json.dumps(_redact(event), ensure_ascii=False, separators=(",", ":")) + "\n")
        self._file.flush()

    def close(self) -> None:
        self._file.close()

    def __enter__(self) -> ResultRecorder:
        return self

    def __exit__(self, *_exc) -> None:
        self.close()

    @staticmethod
    def read(path: Path) -> list[dict]:
        return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]


def _p95(values: list[int]) -> float:
    ordered = sorted(values)
    index = max(0, (95 * len(ordered) + 99) // 100 - 1)
    return float(ordered[index])


def summarize_match(events: Iterable[dict]) -> MatchSummary:
    participants: set[str] = set()
    survival: dict[str, int] = {}
    damage: dict[str, int] = defaultdict(int)
    kills: dict[str, int] = defaultdict(int)
    reward_order = ("live", "kill")
    latencies: dict[str, list[int]] = defaultdict(list)
    calls: dict[str, int] = defaultdict(int)
    errors: dict[str, int] = defaultdict(int)
    tokens: dict[str, int] = defaultdict(int)
    costs: dict[str, float] = defaultdict(float)
    winner: str | None = None
    duration_ms = 0
    for event in events:
        kind = event.get("kind")
        agent_id = event.get("agent_id")
        if kind == "start":
            participants.update(agent["id"] for agent in event.get("agents", []))
            configured = event.get("config", {}).get("rewards")
            if isinstance(configured, list):
                reward_order = tuple(flag["name"] for flag in configured if flag.get("enabled") and flag.get("name") in {"live", "kill"})
        elif kind == "death":
            survival[event["actor_id"]] = int(event["t_ms"])
            if event.get("killer_id"):
                kills[event["killer_id"]] += 1
        elif kind == "hit":
            damage[event["actor_id"]] += int(event["damage"])
        elif kind in {"reply", "invalid_action", "api_error", "ignored_dead"} and agent_id:
            calls[agent_id] += 1
            if "latency_ms" in event:
                latencies[agent_id].append(int(event["latency_ms"]))
            tokens[agent_id] += int(event.get("usage", {}).get("total_tokens", 0))
            costs[agent_id] += float(event.get("usage", {}).get("cost", 0))
            if kind in {"invalid_action", "api_error"}:
                errors[agent_id] += 1
        elif kind == "finish":
            winner = event.get("winner_id")
            duration_ms = int(event.get("t_ms", 0))
    for agent_id in sorted(participants):
        survival.setdefault(agent_id, duration_ms)
        damage.setdefault(agent_id, 0)
        kills.setdefault(agent_id, 0)
        calls.setdefault(agent_id, 0)
        errors.setdefault(agent_id, 0)
        tokens.setdefault(agent_id, 0)
        costs.setdefault(agent_id, 0.0)
    return MatchSummary(
        winner, duration_ms, survival, dict(damage),
        {key: statistics.median(values) for key, values in latencies.items()},
        {key: _p95(values) for key, values in latencies.items()},
        dict(calls), dict(errors), dict(tokens), dict(costs), dict(kills), reward_order,
    )


def rank_agents(summary: MatchSummary, alive_ids: Collection[str]) -> tuple[str, ...]:
    def key(agent_id: str) -> tuple:
        values = []
        for reward in summary.reward_order:
            if reward == "live":
                values.extend((-summary.survival_ms[agent_id], agent_id not in alive_ids))
            elif reward == "kill":
                values.append(-summary.kills.get(agent_id, 0))
        return (*values, -summary.damage_dealt.get(agent_id, 0), agent_id)

    return tuple(sorted(
        summary.survival_ms,
        key=key,
    ))


def replay_match(config: GameConfig, map_def: MapDefinition, spawns: dict[str, Vec2], events: Iterable[dict]) -> Simulation:
    simulation = Simulation(config, map_def, spawns)
    for event in events:
        if event.get("kind") == "tick":
            simulation.step(float(event["dt_s"]))
        elif event.get("kind") == "action":
            action = Action(Vec2(*event["move"]), Vec2(*event["aim"]), bool(event["fire"]), int(event.get("shots", 0)))
            simulation.apply_action(event["agent_id"], action, int(event["t_ms"]))
    return simulation
