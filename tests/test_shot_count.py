from pathlib import Path

import pytest

from tank_combat.config import load_config
from tank_combat.maps import load_map
from tank_combat.models import Action, Vec2
from tank_combat.protocol import ProtocolError, parse_action
from tank_combat.simulation import Simulation
from tank_combat.match import MatchController
from tank_combat.results import ResultRecorder, replay_match


ROOT = Path(__file__).resolve().parents[1]


def test_config_defaults_to_three_shots_per_step() -> None:
    assert load_config(ROOT / "config.yaml").max_shots_per_step == 3


def test_action_parses_shot_count_with_configured_limit() -> None:
    raw = '{"move":[0,0],"aim":[1,0],"fire":true,"shots":3}'
    assert parse_action(raw, max_shots_per_step=3) == Action(Vec2(0, 0), Vec2(1, 0), True, 3)
    with pytest.raises(ProtocolError, match="shots"):
        parse_action(raw.replace('"shots":3', '"shots":4'), max_shots_per_step=3)
    with pytest.raises(ProtocolError, match="shots"):
        parse_action(raw.replace('"shots":3', '"shots":1.5'), max_shots_per_step=3)
    with pytest.raises(ProtocolError, match="shots"):
        parse_action(raw.replace('"fire":true', '"fire":false'), max_shots_per_step=3)


def test_config_rejects_non_positive_shot_limit(tmp_path: Path) -> None:
    text = (ROOT / "config.yaml").read_text().replace("max_shots_per_step: 3", "max_shots_per_step: 0")
    path = tmp_path / "config.yaml"
    path.write_text(text)
    with pytest.raises(ValueError, match="max_shots_per_step"):
        load_config(path)


def test_three_shot_burst_fires_across_one_step_with_cooldown_between_bursts() -> None:
    config = load_config(ROOT / "config.yaml")
    arena = load_map(ROOT / "assets/maps/open_triangle.json")
    sim = Simulation(config, arena, {"a": Vec2(3.5, 3.5), "b": Vec2(30.5, 20.5)})
    action = Action(Vec2(0, 0), Vec2(1, 0), True, 3)

    assert sim.apply_action("a", action, 0).fired
    assert len(sim.bullets) == 1
    sim.step(1 / 30)
    assert len(sim.bullets) == 2
    sim.step(1 / 30)
    assert len(sim.bullets) == 3
    assert len({bullet.position.x for bullet in sim.bullets.values()}) == 3

    sim.step(1 / 30)
    assert not sim.apply_action("a", action, sim.t_ms).fired
    assert len(sim.bullets) == 3
    while sim.t_ms < 1000:
        sim.step(1 / 30)
    assert sim.apply_action("a", action, sim.t_ms).fired
    assert len(sim.bullets) == 4


def test_replay_recreates_all_shots_in_burst() -> None:
    config = load_config(ROOT / "config.yaml")
    arena = load_map(ROOT / "assets/maps/open_triangle.json")
    spawns = {"a": Vec2(3.5, 3.5), "b": Vec2(30.5, 20.5)}
    sim = Simulation(config, arena, spawns)
    action = Action(Vec2(0, 0), Vec2(1, 0), True, 3)
    sim.apply_action("a", action, 0)
    for _ in range(3):
        sim.step(1 / 30)
    events = [
        {"kind": "action", "agent_id": "a", "t_ms": 0, "move": [0, 0], "aim": [1, 0], "fire": True, "shots": 3},
        *({"kind": "tick", "dt_s": 1 / 30} for _ in range(3)),
    ]
    assert replay_match(config, arena, spawns, events).snapshot() == sim.snapshot()


def test_trace_records_each_bullet_in_burst(tmp_path: Path) -> None:
    config = load_config(ROOT / "config.yaml")
    arena = load_map(ROOT / "assets/maps/open_triangle.json")
    sim = Simulation(config, arena, {"a": Vec2(3.5, 3.5), "b": Vec2(30.5, 20.5)})
    path = tmp_path / "burst.jsonl"
    with ResultRecorder(path) as recorder:
        match = MatchController(sim, {}, "prompt", recorder)
        sim.apply_action("a", Action(Vec2(0, 0), Vec2(1, 0), True, 3), 0)
        for _ in range(3):
            match.update(1 / 30)
        match.close()
    fire_events = [event for event in ResultRecorder.read(path) if event["kind"] == "fire"]
    assert [event["bullet_id"] for event in fire_events] == ["bullet_1", "bullet_2", "bullet_3"]
