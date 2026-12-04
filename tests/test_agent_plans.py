from dataclasses import replace
import json
from pathlib import Path
import time

import pytest

from tank_combat.agents import AgentReply
from tank_combat.config import load_config
from tank_combat.maps import load_map
from tank_combat.match import MatchController
from tank_combat.models import FeatureFlag, Vec2
from tank_combat.protocol import build_system_prompt
from tank_combat.results import ResultRecorder, rank_agents, replay_match, summarize_match
from tank_combat.simulation import Simulation


ROOT = Path(__file__).resolve().parents[1]


def test_plan_actions_start_at_configured_intervals_and_replay(tmp_path: Path) -> None:
    config = replace(load_config(ROOT / "config.yaml"), plan_steps=3, step_duration_s=0.1, fire_cooldown_s=0.01)
    arena = load_map(ROOT / "assets/maps/open_triangle.json")
    spawns = {"a": Vec2(3.5, 3.5), "b": Vec2(30.5, 20.5)}
    sim = Simulation(config, arena, spawns)
    path = tmp_path / "plan.jsonl"
    actions = [
        {"move": [1, 0], "aim": [1, 0], "fire": True},
        {"move": [0, 1], "aim": [0, 1], "fire": False},
        {"move": [-1, 0], "aim": [-1, 0], "fire": False},
    ]
    with ResultRecorder(path) as recorder:
        match = MatchController(sim, {}, "prompt", recorder)
        now = time.monotonic()
        match._consume(AgentReply("a", 0, now, now, json.dumps(actions)), 7)
        for _ in range(3):
            match.update(1 / 30)
        assert sim.t_ms == 100
        assert sim.tanks["a"].velocity == Vec2(2, 0)
        match.update(1 / 30)
        assert sim.tanks["a"].velocity == Vec2(0, 2)
        for _ in range(5):
            match.update(1 / 30)
        match.update(1 / 30)
        assert sim.tanks["a"].velocity == Vec2(-2, 0)
        assert len(sim.bullets) == 1
        match.close()
    events = ResultRecorder.read(path)
    applied = [event for event in events if event["kind"] == "action"]
    assert [(event["step_index"], event["t_ms"]) for event in applied] == [(0, 0), (1, 100), (2, 200)]
    assert replay_match(config, arena, spawns, events).snapshot() == sim.snapshot()


def test_early_reply_waits_until_all_previous_steps_finish() -> None:
    config = replace(load_config(ROOT / "config.yaml"), plan_steps=3, step_duration_s=0.1)
    arena = load_map(ROOT / "assets/maps/open_triangle.json")
    sim = Simulation(config, arena, {"a": Vec2(3.5, 3.5), "b": Vec2(30.5, 20.5)})
    match = MatchController(sim, {}, "prompt")
    now = time.monotonic()
    first = json.dumps([{"move": [1, 0], "aim": [1, 0], "fire": False}] * 3)
    second = json.dumps([{"move": [0, 1], "aim": [0, 1], "fire": False}] * 3)
    try:
        match._consume(AgentReply("a", 0, now, now, first), 1)
        match._consume(AgentReply("a", 0, now, now, second), 2)
        for _ in range(9):
            match.update(1 / 30)
        assert sim.t_ms == 300
        assert sim.tanks["a"].velocity == Vec2(2, 0)
        match.update(1 / 30)
        assert sim.tanks["a"].velocity == Vec2(0, 2)
    finally:
        match.close()


def test_prompts_follow_enabled_flags_and_disabled_rewards_do_not_rank() -> None:
    config = load_config(ROOT / "config.yaml")
    config = replace(config, rewards=(
        FeatureFlag("live", False, "LIVE ON", "LIVE OFF"),
        FeatureFlag("kill", True, "KILL ON", "KILL OFF"),
    ), requirements=(FeatureFlag("avoid_wall", False, "WALL ON", "WALL OFF"),))
    prompt = build_system_prompt(config, load_map(ROOT / "assets/maps/open_triangle.json"))
    assert "LIVE OFF" in prompt and "KILL ON" in prompt and "WALL OFF" in prompt
    assert "LIVE ON" not in prompt and "KILL OFF" not in prompt and "WALL ON" not in prompt
    summary = summarize_match([
        {"kind": "start", "agents": [{"id": "a"}, {"id": "b"}, {"id": "c"}], "config": {
            "rewards": [{"name": "live", "enabled": False}, {"name": "kill", "enabled": True}],
        }},
        {"kind": "death", "actor_id": "c", "killer_id": "b", "t_ms": 1000},
        {"kind": "death", "actor_id": "b", "killer_id": "c", "t_ms": 1500},
        {"kind": "finish", "winner_id": "a", "t_ms": 2000},
    ])
    assert rank_agents(summary, {"a"}) == ("b", "c", "a")


def test_config_rejects_step_duration_not_aligned_to_physics_tick(tmp_path: Path) -> None:
    text = (ROOT / "config.yaml").read_text().replace("step_duration_s: 0.1", "step_duration_s: 0.11")
    path = tmp_path / "config.yaml"
    path.write_text(text)
    with pytest.raises(ValueError, match="step_duration_s"):
        load_config(path)


def test_actual_kill_event_counts_toward_ranking(tmp_path: Path) -> None:
    from tank_combat.models import Action

    config = replace(load_config(ROOT / "config.yaml"), tank_hp=1)
    arena = load_map(ROOT / "assets/maps/open_triangle.json")
    sim = Simulation(config, arena, {"a": Vec2(3.5, 3.5), "b": Vec2(8.5, 3.5)})
    path = tmp_path / "kill.jsonl"
    with ResultRecorder(path) as recorder:
        recorder.record_event({"kind": "start", "agents": [{"id": "a"}, {"id": "b"}]})
        match = MatchController(sim, {}, "prompt", recorder)
        sim.apply_action("a", Action(Vec2(0, 0), Vec2(1, 0), True), 0)
        while not sim.finished:
            match.update(1 / 30)
        match.close()
    summary = summarize_match(ResultRecorder.read(path))
    assert summary.kills == {"a": 1, "b": 0}
    assert summary.winner_id == "a"
