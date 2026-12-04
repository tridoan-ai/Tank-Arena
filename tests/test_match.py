from __future__ import annotations

from dataclasses import replace
from pathlib import Path
from threading import Event
import time

import pytest

from tank_combat.agents import AgentReply
from tank_combat.config import load_config
from tank_combat.maps import load_map
from tank_combat.match import MatchController
from tank_combat.models import Action, Vec2
from tank_combat.results import ResultRecorder, replay_match
from tank_combat.simulation import Simulation


ROOT = Path(__file__).resolve().parents[1]
FIRE = '{"move":[0,0],"aim":[1,0],"fire":true}'


class WaitingAgent:
    def __init__(self, agent_id: str, release: Event, raw: str = FIRE) -> None:
        self.id = agent_id
        self.release = release
        self.raw = raw
        self.calls = 0

    def decide(self, system_prompt: str, observation: dict) -> AgentReply:
        self.calls += 1
        sent = time.monotonic()
        self.release.wait(2)
        return AgentReply(self.id, observation["observed_at_ms"], sent, time.monotonic(), self.raw)


def make_match(release_a: Event, release_b: Event) -> tuple[MatchController, Simulation, WaitingAgent, WaitingAgent]:
    config = load_config(ROOT / "config.yaml")
    arena = load_map(ROOT / "assets/maps/open_triangle.json")
    sim = Simulation(config, arena, {"a": Vec2(3.5, 3.5), "b": Vec2(20.5, 3.5)})
    a, b = WaitingAgent("a", release_a), WaitingAgent("b", release_b)
    return MatchController(sim, {"a": a, "b": b}, "test prompt"), sim, a, b


def test_game_advances_while_agent_waits_and_action_uses_current_position() -> None:
    release_a, release_b = Event(), Event()
    match, sim, a, b = make_match(release_a, release_b)
    sim.apply_action("a", Action(Vec2(1, 0), Vec2(1, 0), False), 0)
    match.start()
    match.update(1.0)
    assert sim.t_ms == 1000
    assert sim.snapshot().tank("a").position.x == pytest.approx(5.5)
    assert a.calls == 1 and b.calls == 1
    release_a.set()
    for _ in range(100):
        match.update(0)
        if sim.bullets:
            break
        time.sleep(0.002)
    assert next(iter(sim.bullets.values())).position.x > 5.5
    assert b.calls == 1
    release_b.set()
    match.close()


def test_late_reply_for_dead_tank_is_ignored() -> None:
    release_a, release_b = Event(), Event()
    match, sim, _, _ = make_match(release_a, release_b)
    match.start()
    sim.tanks["a"] = replace(sim.tanks["a"], hp=0, alive=False)
    release_a.set()
    for _ in range(100):
        match.update(0)
        if any(event.get("kind") == "ignored_dead" for event in match.agent_events):
            break
        time.sleep(0.002)
    assert not sim.bullets
    assert any(event.get("kind") == "ignored_dead" for event in match.agent_events)
    release_b.set()
    match.close()


def test_bad_json_is_logged_and_does_not_mutate_tank() -> None:
    release_a, release_b = Event(), Event()
    match, sim, a, _ = make_match(release_a, release_b)
    a.raw = "not json"
    match.start()
    release_a.set()
    for _ in range(100):
        match.update(0)
        if any(event.get("kind") == "invalid_action" for event in match.agent_events):
            break
        time.sleep(0.002)
    assert not sim.bullets
    assert any(event.get("kind") == "invalid_action" for event in match.agent_events)
    release_b.set()
    match.close()


def test_controller_records_actions_and_ticks_for_replay(tmp_path: Path) -> None:
    release_a, release_b = Event(), Event()
    config = load_config(ROOT / "config.yaml")
    arena = load_map(ROOT / "assets/maps/open_triangle.json")
    spawns = {"a": Vec2(3.5, 3.5), "b": Vec2(20.5, 3.5)}
    sim = Simulation(config, arena, spawns)
    path = tmp_path / "match.jsonl"
    with ResultRecorder(path) as recorder:
        match = MatchController(sim, {"a": WaitingAgent("a", release_a), "b": WaitingAgent("b", release_b)}, "prompt", recorder=recorder)
        match.start()
        release_a.set()
        for _ in range(100):
            match.update(0)
            if any(event.get("kind") == "reply" for event in match.agent_events):
                break
            time.sleep(0.002)
        match.update(0.5)
        release_b.set()
        match.close()
    events = ResultRecorder.read(path)
    assert any(event["kind"] == "action" for event in events)
    assert any(event["kind"] == "tick" for event in events)
    request = next(event for event in events if event["kind"] == "request" and event["agent_id"] == "a")
    reply = next(event for event in events if event["kind"] == "reply" and event["agent_id"] == "a")
    assert request["observation"]["self"]["position"] == [3.5, 3.5]
    assert request["request_id"] == reply["request_id"]
    request_ids = {event["request_id"] for event in events if event["kind"] == "request"}
    terminal_ids = {event["request_id"] for event in events if event["kind"] in {"reply", "api_error", "invalid_action", "ignored_dead", "request_cancelled"}}
    assert request_ids == terminal_ids
    assert replay_match(config, arena, spawns, events).snapshot() == sim.snapshot()


def test_update_returns_impact_events_for_view() -> None:
    config = load_config(ROOT / "config.yaml")
    arena = load_map(ROOT / "assets/maps/open_triangle.json")
    sim = Simulation(config, arena, {"a": Vec2(3.5, 3.5), "b": Vec2(8.5, 3.5)})
    match = MatchController(sim, {}, "test")
    try:
        sim.apply_action("a", Action(Vec2(0, 0), Vec2(1, 0), True), 0)
        events = match.update(1.0)
        assert any(event.type == "hit" and event.target_id == "b" for event in events)
        assert any(event.type == "bullet_destroyed" for event in events)
    finally:
        match.close()


def test_controller_can_leave_one_tank_for_keyboard_control() -> None:
    config = load_config(ROOT / "config.yaml")
    arena = load_map(ROOT / "assets/maps/open_triangle.json")
    sim = Simulation(config, arena, {"human": Vec2(3.5, 3.5), "bot": Vec2(20.5, 3.5)})
    release = Event()
    match = MatchController(sim, {"bot": WaitingAgent("bot", release)}, "prompt")
    match.start()
    assert "human" not in match.pending
    release.set()
    match.close()


def test_completed_reply_is_applied_before_next_tick_ends_match() -> None:
    config = replace(load_config(ROOT / "config.yaml"), match_duration_s=0.01)
    arena = load_map(ROOT / "assets/maps/open_triangle.json")
    sim = Simulation(config, arena, {"a": Vec2(3.5, 3.5), "b": Vec2(20.5, 3.5)})
    release_a, release_b = Event(), Event()
    match = MatchController(sim, {"a": WaitingAgent("a", release_a), "b": WaitingAgent("b", release_b)}, "prompt")
    match.start()
    release_a.set()
    for _ in range(100):
        if match.pending["a"].done():
            break
        time.sleep(0.002)
    assert match.pending["a"].done()
    match.update(1 / 30)
    assert any(event["kind"] == "reply" and event["agent_id"] == "a" for event in match.agent_events)
    assert any(event.type == "fire" and event.actor_id == "a" for event in sim.events)
    release_b.set()
    match.close()
