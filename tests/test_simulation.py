from __future__ import annotations
from dataclasses import replace
import math
from pathlib import Path
import pytest
from tank_combat.config import load_config
from tank_combat.maps import load_map
from tank_combat.models import Action, Vec2
from tank_combat.simulation import Simulation

ROOT = Path(__file__).resolve().parents[1]


def setup_simulation(*, first: Vec2 = Vec2(3.5, 3.5), second: Vec2 = Vec2(20.5, 3.5)) -> Simulation:
    config = load_config(ROOT / "config.yaml")
    arena = load_map(ROOT / "assets/maps/open_triangle.json")
    return Simulation(config, arena, {"a": first, "b": second})


def test_tank_cannot_cross_vertical_fence_with_large_step() -> None:
    sim = setup_simulation(first=Vec2(19.5, 11.5), second=Vec2(30.5, 4.5))
    sim.apply_action("a", Action(Vec2(1, 0), Vec2(1, 0), False), 0)
    sim.step(3.0)
    assert sim.snapshot().tank("a").position.x < 21.04


def test_bullet_hits_tank_and_deals_one_damage() -> None:
    sim = setup_simulation(first=Vec2(3.5, 3.5), second=Vec2(8.5, 3.5))
    sim.apply_action("a", Action(move=Vec2(0, 0), aim=Vec2(1, 0), fire=True), 0)
    for _ in range(30):
        sim.step(1 / 30)
    assert sim.snapshot().tank("b").hp == 2
    assert not sim.snapshot().bullets
    assert any(event.type == "bullet_destroyed" and event.details["reason"] == "tank" and event.target_id == "b" for event in sim.events)
    assert next(event for event in sim.events if event.type == "hit").details["position"] == [8.5, 3.5]


def test_destroyed_tank_still_blocks_movement() -> None:
    sim = setup_simulation(first=Vec2(3.5, 3.5), second=Vec2(5.5, 3.5))
    sim.tanks["b"] = replace(sim.tanks["b"], hp=0, alive=False)
    sim.apply_action("a", Action(Vec2(1, 0), Vec2(1, 0), False), 0)
    sim.step(2.0)
    assert sim.snapshot().tank("a").position.x <= 5.5 - 2 * sim.config.tank_radius


def test_bullet_hits_wreck_without_dealing_damage() -> None:
    sim = setup_simulation(first=Vec2(3.5, 3.5), second=Vec2(8.5, 3.5))
    sim.tanks["b"] = replace(sim.tanks["b"], hp=0, alive=False)
    sim.apply_action("a", Action(Vec2(0, 0), Vec2(1, 0), True), 0)
    events = sim.step(1.0)
    assert not sim.snapshot().bullets
    assert sim.snapshot().tank("b").hp == 0
    assert not any(event.type == "hit" for event in events)
    assert any(event.type == "bullet_destroyed" and event.details["reason"] == "wreck" for event in events)


def test_second_bullet_in_same_tick_hits_new_wreck_without_extra_damage() -> None:
    sim = setup_simulation(first=Vec2(3.5, 3.5), second=Vec2(8.5, 3.5))
    sim.tanks["b"] = replace(sim.tanks["b"], hp=1)
    sim.apply_action("a", Action(Vec2(0, 0), Vec2(1, 0), True), 0)
    first = sim.snapshot().bullets[0]
    sim.bullets["bullet_2"] = replace(first, id="bullet_2")
    events = sim.step(1.0)
    assert [event.type for event in events].count("hit") == 1
    assert sim.snapshot().tank("b").hp == 0
    assert [event.details["reason"] for event in events if event.type == "bullet_destroyed"] == ["tank", "wreck"]


def test_destroyed_tank_still_blocks_movement() -> None:
    sim = setup_simulation(first=Vec2(3.5, 3.5), second=Vec2(5.5, 3.5))
    sim.tanks["b"] = replace(sim.tanks["b"], hp=0, alive=False)
    sim.apply_action("a", Action(Vec2(1, 0), Vec2(1, 0), False), 0)

    sim.step(2.0)

    assert sim.snapshot().tank("a").position.x <= 5.5 - 2 * sim.config.tank_radius


def test_bullet_hits_wreck_without_dealing_damage() -> None:
    sim = setup_simulation(first=Vec2(3.5, 3.5), second=Vec2(8.5, 3.5))
    sim.tanks["b"] = replace(sim.tanks["b"], hp=0, alive=False)
    sim.apply_action("a", Action(Vec2(0, 0), Vec2(1, 0), True), 0)

    events = sim.step(1.0)

    assert not sim.snapshot().bullets
    assert sim.snapshot().tank("b").hp == 0
    assert not any(event.type == "hit" for event in events)
    assert any(event.type == "bullet_destroyed" and event.details["reason"] == "wreck" for event in events)


def test_second_bullet_in_same_tick_hits_new_wreck_without_extra_damage() -> None:
    sim = setup_simulation(first=Vec2(3.5, 3.5), second=Vec2(8.5, 3.5))
    sim.tanks["b"] = replace(sim.tanks["b"], hp=1)
    sim.apply_action("a", Action(Vec2(0, 0), Vec2(1, 0), True), 0)
    first = sim.snapshot().bullets[0]
    sim.bullets["bullet_2"] = replace(first, id="bullet_2")

    events = sim.step(1.0)

    assert [event.type for event in events].count("hit") == 1
    assert sim.snapshot().tank("b").hp == 0
    assert [event.details["reason"] for event in events if event.type == "bullet_destroyed"] == ["tank", "wreck"]


def test_bullet_stops_at_fence_even_with_large_tick() -> None:
    sim = setup_simulation(first=Vec2(8.5, 9.5), second=Vec2(20.5, 9.5))
    sim.apply_action("a", Action(Vec2(0, 0), Vec2(1, 0), True), 0)
    sim.step(1)
    assert sim.snapshot().tank("b").hp == 3
    assert not sim.snapshot().bullets
    assert any(event.type == "bullet_destroyed" and event.details["reason"] == "wall" for event in sim.events)


def test_bullet_passes_clear_of_rounded_fence_corner() -> None:
    # The path crosses the corner of the wall's expanded bounding box, but
    # stays more than one bullet radius from the actual rectangular fence.
    offset = 0.52 / math.sqrt(2)
    sim = setup_simulation(first=Vec2(9.6 - offset, 9.6 + offset))
    sim.apply_action("a", Action(Vec2(0, 0), Vec2(1, -1), True), 0)

    sim.step(0.4 * math.sqrt(2) / 8)

    bullets = sim.snapshot().bullets
    assert len(bullets) == 1
    assert bullets[0].position.x == pytest.approx(10.0)
    assert bullets[0].position.y == pytest.approx(9.2)
    assert not any(event.type == "bullet_destroyed" for event in sim.events)
