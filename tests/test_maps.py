from __future__ import annotations

from pathlib import Path

from tank_combat.config import load_config

ROOT = Path(__file__).resolve().parents[1]


def test_config_has_five_distinct_agent_visuals() -> None:
    config = load_config(ROOT / "config.yaml")
    assert len(config.agents) == 5
    assert len({agent.id for agent in config.agents}) == 5
    assert len({agent.visual_id for agent in config.agents}) == 5
    assert all(agent.model for agent in config.agents)
    assert config.physics_hz == 30
    assert config.plan_steps == 15
    assert config.step_duration_s == 0.1
    assert [(flag.name, flag.enabled) for flag in config.rewards] == [("live", True), ("kill", True)]
