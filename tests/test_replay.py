from pathlib import Path

from tank_combat.config import load_config
from tank_combat.models import Vec2
from tank_combat.results import ResultRecorder
from tank_combat.replay import ReplayPlayer

ROOT = Path(__file__).resolve().parents[1]


def _trace(path: Path) -> None:
    with ResultRecorder(path) as recorder:
        recorder.record_event({
            "kind": "start", "map_id": "open_triangle",
            "spawns": {"agent_01": [3.5, 3.5], "agent_02": [20.5, 3.5]},
            "agents": [
                {"id": "agent_01", "visual_id": "agent_01", "model": "test/a"},
                {"id": "agent_02", "visual_id": "agent_02", "model": "test/b"},
            ],
        })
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
