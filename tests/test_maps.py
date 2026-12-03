from __future__ import annotations

import json
import math
from pathlib import Path
import re

import pytest

from tank_combat.config import load_config
from tank_combat.maps import choose_spawns, load_map


ROOT = Path(__file__).resolve().parents[1]


def test_config_has_five_distinct_agent_visuals() -> None:
    config = load_config(ROOT / "config.yaml")
    assert len(config.agents) == 5
    assert len({agent.id for agent in config.agents}) == 5
    assert len({agent.visual_id for agent in config.agents}) == 5
    assert all(agent.model for agent in config.agents)
    assert config.physics_hz == 30


@pytest.mark.parametrize("path", sorted((ROOT / "assets/maps").glob("*.json")))
def test_each_map_has_ten_separated_connected_spawn_zones(path: Path) -> None:
    arena = load_map(path)
    assert (arena.width, arena.height) == (48, 32)
    assert len(arena.spawn_zones) == 10
    first = choose_spawns(arena, seed=17)
    assert first == choose_spawns(arena, seed=17)
    assert len(first) == 10
    assert all(math.dist(a.as_tuple(), b.as_tuple()) >= 9 for i, a in enumerate(first.values()) for b in list(first.values())[i + 1 :])


def test_map_rejects_spawn_on_fence(tmp_path: Path) -> None:
    source = json.loads((ROOT / "assets/maps/open_triangle.json").read_text())
    source["spawn_zones"][0]["center"] = [12, 9]
    path = tmp_path / "bad.json"
    path.write_text(json.dumps(source))
    with pytest.raises(ValueError, match="spawn"):
        load_map(path)


@pytest.mark.parametrize("field,value", [
    ("physics_hz", "0.5"),
    ("tank_hp", "0.5"),
    ("tank_speed", ".nan"),
    ("bullet_speed", ".inf"),
])
def test_config_rejects_non_integral_or_non_finite_physics_values(tmp_path: Path, field: str, value: str) -> None:
    text = (ROOT / "config.yaml").read_text()
    text = re.sub(rf"^{field}: .*?$", f"{field}: {value}", text, flags=re.MULTILINE)
    path = tmp_path / "config.yaml"
    path.write_text(text)
    with pytest.raises(ValueError, match=field):
        load_config(path)
