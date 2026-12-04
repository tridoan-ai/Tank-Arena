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


def test_diagonal_move_keeps_normal_speed() -> None:
    sim = setup_simulation()
    sim.apply_action("a", Action(move=Vec2(1, 1), aim=Vec2(1, 0), fire=False), 0)
    for _ in range(30):
        sim.step(1 / 30)
    tank = sim.snapshot().tank("a")
    assert tank.position.x == pytest.approx(3.5 + 2 / 2**0.5, abs=0.02)
    assert tank.position.y == pytest.approx(3.5 + 2 / 2**0.5, abs=0.02)


def test_tank_cannot_cross_fence() -> None:
    sim = setup_simulation(first=Vec2(11.5, 7.5), second=Vec2(30.5, 7.5))
    sim.apply_action("a", Action(move=Vec2(0, 1), aim=Vec2(1, 0), fire=False), 0)
    for _ in range(90):
        sim.step(1 / 30)
    # The fence begins at y=9.42; the tank radius is 0.38.
    assert sim.snapshot().tank("a").position.y < 9.04


def test_tank_cannot_cross_vertical_fence_with_large_step() -> None:
    sim = setup_simulation(first=Vec2(19.5, 11.5), second=Vec2(30.5, 4.5))
    sim.apply_action("a", Action(Vec2(1, 0), Vec2(1, 0), False), 0)
    sim.step(3.0)
    assert sim.snapshot().tank("a").position.x < 21.04


def test_fire_uses_position_when_response_arrives() -> None:
    sim = setup_simulation()
    sim.apply_action("a", Action(move=Vec2(1, 0), aim=Vec2(1, 0), fire=False), 0)
    for _ in range(30):
        sim.step(1 / 30)
    sim.apply_action("a", Action(move=Vec2(0, 0), aim=Vec2(1, 0), fire=True), 1000)
    bullet = sim.snapshot().bullets[0]
    assert bullet.position.x > 5.5
    assert bullet.velocity.x == pytest.approx(8)


@pytest.mark.parametrize("aim,velocity", [
    (Vec2(1, 0), Vec2(8, 0)),
    (Vec2(-1, 0), Vec2(-8, 0)),
    (Vec2(0, 1), Vec2(0, 8)),
    (Vec2(0, -1), Vec2(0, -8)),
])
def test_fire_supports_all_cardinal_directions(aim: Vec2, velocity: Vec2) -> None:
    sim = setup_simulation()
    sim.apply_action("a", Action(Vec2(0, 0), aim, True), 0)
    assert sim.snapshot().bullets[0].velocity == velocity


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


def test_cooldown_prevents_immediate_second_shot() -> None:
    sim = setup_simulation()
    assert sim.apply_action("a", Action(Vec2(0, 0), Vec2(1, 0), True), 0).fired
    assert not sim.apply_action("a", Action(Vec2(0, 0), Vec2(1, 0), True), 0).fired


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


def test_bullet_flies_straight_and_disappears_outside_map() -> None:
    sim = setup_simulation(first=Vec2(45.5, 16.5), second=Vec2(20.5, 3.5))
    sim.apply_action("a", Action(Vec2(0, 0), Vec2(1, 0), True), 0)
    bullet = sim.snapshot().bullets[0]
    sim.step(0.1)
    moved = sim.snapshot().bullets[0]
    assert moved.position.y == bullet.position.y
    assert moved.position.x == pytest.approx(bullet.position.x + 0.8)
    sim.step(0.3)
    assert not sim.snapshot().bullets
    assert any(event.type == "bullet_destroyed" and event.details["reason"] == "map_edge" for event in sim.events)


def test_match_ends_after_exactly_thirty_ticks_for_one_second_limit() -> None:
    sim = setup_simulation()
    sim.config = replace(sim.config, match_duration_s=1.0)
    for _ in range(30):
        sim.step(1 / 30)
    assert sim.finished
    assert sim.t_ms == 1000
