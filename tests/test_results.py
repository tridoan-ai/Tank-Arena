from __future__ import annotations

from pathlib import Path

from tank_combat.config import load_config
from tank_combat.maps import load_map
from tank_combat.models import Vec2
from tank_combat.results import ResultRecorder, build_schedule, rank_agents, replay_match, summarize_match
from tank_combat.simulation import Simulation


ROOT = Path(__file__).resolve().parents[1]


def test_full_schedule_rotates_every_agent_through_every_spawn_zone() -> None:
    config = load_config(ROOT / "config.yaml")
    map_ids = ["open_triangle", "central_fortress", "zigzag_lanes", "crossroads", "pinwheel"]
    quick = build_schedule(map_ids, config.agents, seed=42, full_rotation=False)
    full = build_schedule(map_ids, config.agents, seed=42, full_rotation=True)
    assert len(quick) == 5
    assert len(full) == 50
    for map_id in map_ids:
        matches = [match for match in full if match.map_id == map_id]
        for agent in config.agents:
            assert {match.assignments[agent.id] for match in matches} == set("ABCDEFGHIJ")
            assert {match.visuals[agent.id] for match in matches} == {agent.visual_id}


def test_recorder_writes_jsonl_and_summary_without_api_key(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("OPENROUTER_API_KEY", "secret-key")
    path = tmp_path / "match.jsonl"
    with ResultRecorder(path) as recorder:
        recorder.record_event({"kind": "start", "map_id": "open_triangle", "seed": 7})
        recorder.record_event({"kind": "reply", "agent_id": "agent_01", "latency_ms": 120, "usage": {"total_tokens": 34, "cost": 0.0025}})
        recorder.record_event({"kind": "hit", "actor_id": "agent_01", "target_id": "agent_02", "damage": 1})
        recorder.record_event({"kind": "finish", "winner_id": "agent_01", "t_ms": 5000})
    text = path.read_text()
    assert len(text.splitlines()) == 4
    assert "secret-key" not in text
    summary = summarize_match(ResultRecorder.read(path))
    assert summary.winner_id == "agent_01"
    assert summary.damage_dealt["agent_01"] == 1
    assert summary.latency_median_ms["agent_01"] == 120
    assert summary.cost_credits["agent_01"] == 0.0025


def test_replay_reproduces_final_positions_without_api(tmp_path: Path) -> None:
    config = load_config(ROOT / "config.yaml")
    arena = load_map(ROOT / "assets/maps/open_triangle.json")
    spawns = {"a": Vec2(3.5, 3.5), "b": Vec2(20.5, 3.5)}
    sim = Simulation(config, arena, spawns)
    events = [
        {"kind": "action", "agent_id": "a", "t_ms": 0, "move": [1, 0], "aim": [1, 0], "fire": False},
        {"kind": "tick", "dt_s": 0.5},
        {"kind": "action", "agent_id": "a", "t_ms": 500, "move": [0, 1], "aim": [1, 0], "fire": False},
        {"kind": "tick", "dt_s": 0.5},
    ]
    from tank_combat.models import Action

    sim.apply_action("a", Action(Vec2(1, 0), Vec2(1, 0), False), 0)
    sim.step(0.5)
    sim.apply_action("a", Action(Vec2(0, 1), Vec2(1, 0), False), 500)
    sim.step(0.5)
    replay = replay_match(config, arena, spawns, events)
    assert replay.snapshot() == sim.snapshot()


def test_summary_reports_survival_time_for_dead_and_surviving_tanks() -> None:
    summary = summarize_match([
        {"kind": "start", "agents": [{"id": "a"}, {"id": "b"}, {"id": "c"}]},
        {"kind": "death", "actor_id": "b", "t_ms": 1500},
        {"kind": "death", "actor_id": "c", "t_ms": 2500},
        {"kind": "finish", "winner_id": "a", "t_ms": 2500},
    ])
    assert summary.survival_ms == {"a": 2500, "b": 1500, "c": 2500}
    assert summary.calls == {"a": 0, "b": 0, "c": 0}
    assert summary.errors == {"a": 0, "b": 0, "c": 0}


def test_ranking_uses_survival_then_damage_and_keeps_last_survivor_first() -> None:
    summary = summarize_match([
        {"kind": "start", "agents": [{"id": "a"}, {"id": "b"}, {"id": "c"}, {"id": "d"}]},
        {"kind": "hit", "actor_id": "b", "damage": 2},
        {"kind": "hit", "actor_id": "c", "damage": 1},
        {"kind": "death", "actor_id": "d", "t_ms": 1000},
        {"kind": "death", "actor_id": "b", "t_ms": 3000},
        {"kind": "death", "actor_id": "c", "t_ms": 3000},
        {"kind": "finish", "winner_id": "a", "t_ms": 3000},
    ])
    assert rank_agents(summary, {"a"}) == ("a", "b", "c", "d")


def test_draw_ranking_uses_damage_to_break_survival_tie() -> None:
    summary = summarize_match([
        {"kind": "start", "agents": [{"id": "a"}, {"id": "b"}]},
        {"kind": "hit", "actor_id": "b", "damage": 1},
        {"kind": "finish", "winner_id": None, "t_ms": 3000},
    ])
    assert rank_agents(summary, {"a", "b"}) == ("b", "a")
