from __future__ import annotations

import json
from pathlib import Path

import pytest

from tank_combat.config import load_config
from tank_combat.maps import load_map
from tank_combat.models import Action, Vec2
from tank_combat.protocol import ProtocolError, build_observation, build_system_prompt, parse_action
from tank_combat.simulation import Simulation


ROOT = Path(__file__).resolve().parents[1]


def test_system_prompt_contains_rules_and_static_map_without_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("OPENROUTER_API_KEY", "should-never-appear")
    config = load_config(ROOT / "config.yaml")
    arena = load_map(ROOT / "assets/maps/central_fortress.json")
    prompt = build_system_prompt(config, arena)
    assert "central_fortress" in prompt
    assert "fire_cooldown" in prompt
    assert "should-never-appear" not in prompt


def test_observation_contains_current_state_and_four_recent_position_samples() -> None:
    config = load_config(ROOT / "config.yaml")
    arena = load_map(ROOT / "assets/maps/open_triangle.json")
    sim = Simulation(config, arena, {"a": Vec2(3.5, 3.5), "b": Vec2(20.5, 3.5)})
    snapshots = [sim.snapshot()]
    sim.apply_action("a", Action(Vec2(1, 0), Vec2(1, 0), False), 0)
    for _ in range(5):
        sim.step(0.2)
        snapshots.append(sim.snapshot())
    observation = build_observation(snapshots[-1], "a", snapshots[:-1])
    assert observation["observed_at_ms"] == 1000
    assert observation["self"]["position"][0] == pytest.approx(5.5)
    assert observation["self"]["velocity"] == [2.0, 0.0]
    assert len(observation["enemies"]) == 1
    assert [sample["age_ms"] for sample in observation["recent_positions"]] == [800, 600, 400, 200]


def test_parse_action_accepts_json_vector() -> None:
    action = parse_action('{"move":[1,0],"aim":[0,-1],"fire":true}')
    assert action == Action(Vec2(1, 0), Vec2(0, -1), True)


def test_arbitrary_aim_vector_fires_at_its_angle_with_fixed_bullet_speed() -> None:
    config = load_config(ROOT / "config.yaml")
    arena = load_map(ROOT / "assets/maps/open_triangle.json")
    sim = Simulation(config, arena, {"a": Vec2(3.5, 3.5), "b": Vec2(20.5, 20.5)})
    action = parse_action('{"move":[0,0],"aim":[3,1],"fire":true}')

    assert sim.apply_action("a", action, 0).fired
    bullet = sim.snapshot().bullets[0]
    assert bullet.velocity.x == pytest.approx(8 * 3 / 10**0.5)
    assert bullet.velocity.y == pytest.approx(8 / 10**0.5)


def test_parse_action_accepts_json_code_fence_without_extra_prose() -> None:
    action = parse_action('```json\n{"move":[0,1],"aim":[0,-1],"fire":true}\n```')
    assert action == Action(Vec2(0, 1), Vec2(0, -1), True)


@pytest.mark.parametrize("payload", [
    "not json",
    '{"move":[1],"aim":[1,0],"fire":false}',
    '{"move":[NaN,0],"aim":[1,0],"fire":false}',
    '{"move":[0,0],"aim":[0,0],"fire":true}',
])
def test_parse_action_rejects_bad_or_unsafe_payload(payload: str) -> None:
    with pytest.raises(ProtocolError):
        parse_action(payload)
