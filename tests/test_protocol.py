from __future__ import annotations

from pathlib import Path

import pytest

from tank_combat.config import load_config
from tank_combat.maps import load_map
from tank_combat.models import Action, Vec2
from tank_combat.protocol import ProtocolError, build_system_prompt, parse_action

ROOT = Path(__file__).resolve().parents[1]


def test_system_prompt_contains_rules_and_static_map_without_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("OPENROUTER_API_KEY", "should-never-appear")
    config = load_config(ROOT / "config.yaml")
    arena = load_map(ROOT / "assets/maps/central_fortress.json")
    prompt = build_system_prompt(config, arena)
    assert "central_fortress" in prompt
    assert "fire_cooldown" in prompt
    assert "should-never-appear" not in prompt


def test_parse_plan_requires_exact_number_of_valid_steps() -> None:
    from tank_combat.protocol import parse_plan

    raw = '[{"move":[1,0],"aim":[0,1],"fire":true},{"move":[0,1],"aim":[1,0],"fire":false}]'
    assert parse_plan(raw, 2) == (
        Action(Vec2(1, 0), Vec2(0, 1), True),
        Action(Vec2(0, 1), Vec2(1, 0), False),
    )
    with pytest.raises(ProtocolError):
        parse_plan(raw, 3)
    with pytest.raises(ProtocolError):
        parse_plan('{"move":[1,0],"aim":[0,1],"fire":true}', 2)


@pytest.mark.parametrize("payload", [
    "not json",
    '{"move":[NaN,0],"aim":[1,0],"fire":false}',
])
def test_parse_action_rejects_bad_or_unsafe_payload(payload: str) -> None:
    with pytest.raises(ProtocolError):
        parse_action(payload)
