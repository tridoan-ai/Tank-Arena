from __future__ import annotations
from pathlib import Path
from tank_combat.config import load_config
from tank_combat.results import ResultRecorder, build_schedule, rank_agents, summarize_match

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


def test_live_ranks_before_kill_and_kill_breaks_survival_tie() -> None:
    summary = summarize_match([
        {"kind": "start", "agents": [{"id": x} for x in ("a", "b", "c")]},
        {"kind": "death", "actor_id": "c", "killer_id": "b", "t_ms": 2000},
        {"kind": "death", "actor_id": "b", "killer_id": "c", "t_ms": 3000},
        {"kind": "finish", "winner_id": "a", "t_ms": 3000},
    ])
    assert summary.kills == {"a": 0, "b": 1, "c": 1}
    assert rank_agents(summary, {"a"}) == ("a", "b", "c")
