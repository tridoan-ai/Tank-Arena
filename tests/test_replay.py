from dataclasses import asdict, replace
from pathlib import Path

import pytest

from tank_combat.config import load_config
from tank_combat.models import Vec2
from tank_combat.results import ResultRecorder
from tank_combat.replay import ReplayPlayer


ROOT = Path(__file__).resolve().parents[1]


def _trace(path: Path, *, recorded_config: dict | None = None) -> None:
    start = {
        "kind": "start", "map_id": "open_triangle",
        "spawns": {"agent_01": [3.5, 3.5], "agent_02": [20.5, 3.5]},
        "agents": [
            {"id": "agent_01", "visual_id": "agent_01", "model": "test/a"},
            {"id": "agent_02", "visual_id": "agent_02", "model": "test/b"},
        ],
    }
    if recorded_config is not None:
        start["config"] = recorded_config
    with ResultRecorder(path) as recorder:
        recorder.record_event(start)
        recorder.record_event({"kind": "action", "agent_id": "agent_01", "t_ms": 0,
                               "move": [1, 0], "aim": [0, 1], "fire": False})
        recorder.record_event({"kind": "tick", "dt_s": 0.5})
        recorder.record_event({"kind": "action", "agent_id": "agent_01", "t_ms": 500,
                               "move": [0, 1], "aim": [0, 1], "fire": False})
        recorder.record_event({"kind": "tick", "dt_s": 0.5})
        recorder.record_event({"kind": "finish", "t_ms": 1000, "winner_id": None})


def test_replay_advances_only_at_recorded_ticks_and_finishes(tmp_path: Path) -> None:
    path = tmp_path / "match.jsonl"
    _trace(path)
    player = ReplayPlayer.from_path(path, load_config(ROOT / "config.yaml"), ROOT / "assets/maps")
    assert player.simulation.snapshot().tank("agent_01").position == Vec2(3.5, 3.5)
    player.advance_to(0.49)
    assert player.simulation.snapshot().tank("agent_01").position == Vec2(3.5, 3.5)
    player.advance_to(0.5)
    assert player.simulation.snapshot().tank("agent_01").position.x > 3.5
    player.advance_to(1.0)
    assert player.simulation.snapshot().tank("agent_01").position.y > 3.5
    assert player.complete
    assert player.simulation.snapshot().finished
    assert player.summary.duration_ms == 1000


def test_replay_uses_rules_saved_in_trace(tmp_path: Path) -> None:
    path = tmp_path / "match.jsonl"
    config = load_config(ROOT / "config.yaml")
    _trace(path, recorded_config=asdict(replace(config, tank_speed=4.0)))
    player = ReplayPlayer.from_path(path, replace(config, tank_speed=1.0), ROOT / "assets/maps")
    assert player.simulation.config.tank_speed == 4.0
    player.advance_to(0.5)
    assert player.simulation.snapshot().tank("agent_01").position.x > 5.0


def test_replay_rejects_trace_without_start_or_ticks(tmp_path: Path) -> None:
    path = tmp_path / "bad.jsonl"
    path.write_text('{"kind":"tick","dt_s":0.1}\n')
    with pytest.raises(ValueError, match="start"):
        ReplayPlayer.from_path(path, load_config(ROOT / "config.yaml"), ROOT / "assets/maps")


def test_advance_returns_events_from_all_consumed_ticks(tmp_path: Path) -> None:
    trace = tmp_path / "hits.jsonl"
    with ResultRecorder(trace) as recorder:
        recorder.record_event({
            "kind": "start", "map_id": "open_triangle",
            "spawns": {"a": [3.5, 3.5], "b": [8.5, 3.5]},
            "agents": [
                {"id": "a", "visual_id": "agent_01"},
                {"id": "b", "visual_id": "agent_02"},
            ],
        })
        recorder.record_event({"kind": "action", "agent_id": "a", "t_ms": 0,
                               "move": [0, 0], "aim": [1, 0], "fire": True})
        recorder.record_event({"kind": "tick", "dt_s": 0.3})
        recorder.record_event({"kind": "tick", "dt_s": 0.3})
        recorder.record_event({"kind": "hit", "actor_id": "a", "target_id": "b", "damage": 1})
    player = ReplayPlayer.from_path(trace, load_config(ROOT / "config.yaml"), ROOT / "assets/maps")

    events = player.advance_to(0.6)

    assert [event.type for event in events].count("hit") == 1
    assert [event.type for event in events].count("bullet_destroyed") == 1
    assert player.advance_to(0.6) == []
