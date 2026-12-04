from __future__ import annotations

from dataclasses import fields, replace
from pathlib import Path

from .config import parse_flags
from .maps import load_map
from .match import MatchStatus
from .models import Action, AgentConfig, GameConfig, GameEvent, Vec2
from .results import MatchSummary, ResultRecorder, summarize_match
from .simulation import Simulation


class ReplayPlayer:
    """Advance a recorded match by trace time, without running any agents."""

    def __init__(self, config: GameConfig, map_id: str, maps_dir: Path, events: list[dict]) -> None:
        if not events or events[0].get("kind") != "start":
            raise ValueError("trace must begin with a start event")
        start = events[0]
        if map_id != start.get("map_id"):
            raise ValueError("trace map does not match requested map")
        try:
            spawns = {agent_id: Vec2(*point) for agent_id, point in start["spawns"].items()}
            agents = tuple(AgentConfig(agent["id"], agent["visual_id"], agent.get("model")) for agent in start["agents"])
        except (KeyError, TypeError, ValueError) as exc:
            raise ValueError("trace start is missing agents or spawns") from exc
        if not spawns or set(spawns) != {agent.id for agent in agents}:
            raise ValueError("trace agents and spawns do not match")
        if "config" in start:
            rules = start["config"]
            overrides = {field.name: rules[field.name] for field in fields(GameConfig) if field.name not in {"agents", "rewards", "requirements"} and field.name in rules}
            for field_name in ("rewards", "requirements"):
                if field_name in rules:
                    overrides[field_name] = parse_flags(rules[field_name], field_name)
            config = replace(config, agents=agents, **overrides)
        else:
            config = replace(config, agents=agents)
        self.simulation = Simulation(config, load_map(maps_dir / f"{map_id}.json"), spawns)
        self.map_id = map_id
        self.visuals = {agent.id: agent.visual_id for agent in agents}
        self.model_names = {agent.id: agent.model or "FAKE" for agent in agents}
        self.summary: MatchSummary = summarize_match(events)
        self._finish = next((event for event in events if event.get("kind") == "finish"), None)
        self._groups: list[tuple[float, list[dict]]] = []
        pending: list[dict] = []
        for event in events[1:]:
            pending.append(event)
            if event.get("kind") == "tick":
                dt_s = float(event["dt_s"])
                if dt_s <= 0:
                    raise ValueError("trace tick duration must be positive")
                self._groups.append((dt_s, pending))
                pending = []
        if not self._groups:
            raise ValueError("trace has no ticks to replay")
        self.duration_s = sum(dt for dt, _ in self._groups)
        self.elapsed_s = 0.0
        self._index = 0
        self.last_latency_ms: dict[str, int] = {}
        self.errors: dict[str, str] = {}

    @classmethod
    def from_path(cls, path: Path, fallback_config: GameConfig, maps_dir: Path) -> ReplayPlayer:
        events = ResultRecorder.read(path)
        if not events or events[0].get("kind") != "start":
            raise ValueError("trace must begin with a start event")
        return cls(fallback_config, events[0]["map_id"], maps_dir, events)

    @property
    def complete(self) -> bool:
        return self._index == len(self._groups)

    def advance_to(self, target_s: float) -> list[GameEvent]:
        if target_s < self.elapsed_s:
            raise ValueError("replay time cannot move backwards; create a new player to restart")
        generated: list[GameEvent] = []
        while self._index < len(self._groups):
            dt_s, events = self._groups[self._index]
            if self.elapsed_s + dt_s > target_s + 1e-9:
                break
            for event in events:
                kind = event.get("kind")
                if kind == "action":
                    action = Action(Vec2(*event["move"]), Vec2(*event["aim"]), bool(event["fire"]), int(event.get("shots", 0)))
                    self.simulation.apply_action(event["agent_id"], action, int(event["t_ms"]))
                elif kind == "tick":
                    generated.extend(self.simulation.step(float(event["dt_s"])))
                elif kind == "reply":
                    self.last_latency_ms[event["agent_id"]] = int(event["latency_ms"])
                    self.errors.pop(event["agent_id"], None)
                elif kind in {"api_error", "invalid_action"}:
                    self.errors[event["agent_id"]] = str(event.get("error", kind))
            self.elapsed_s += dt_s
            self._index += 1
        if self.complete and self._finish is not None:
            self.simulation.finished = True
            self.simulation.winner_id = self._finish.get("winner_id")
        return generated

    def status(self) -> MatchStatus:
        return MatchStatus(not self.complete, (), dict(self.last_latency_ms), dict(self.errors))
