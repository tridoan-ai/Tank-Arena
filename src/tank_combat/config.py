from __future__ import annotations

import json
import math
from pathlib import Path

import yaml

from .models import AgentConfig, GameConfig


def load_config(path: Path) -> GameConfig:
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("config must be a mapping")
    agents_data = data.get("agents")
    if not isinstance(agents_data, list) or not 2 <= len(agents_data) <= 10:
        raise ValueError("config must define 2 to 10 agents")
    agents = tuple(AgentConfig(str(a["id"]), str(a["visual_id"]), a.get("model")) for a in agents_data)
    if len({a.id for a in agents}) != len(agents) or len({a.visual_id for a in agents}) != len(agents):
        raise ValueError("agent IDs and visual IDs must be unique")
    manifest_path = path.parent / "assets" / "manifest.json"
    if manifest_path.exists():
        visuals = {item["id"] for item in json.loads(manifest_path.read_text())["tank_models"]}
        if any(a.visual_id not in visuals for a in agents):
            raise ValueError("unknown visual ID in config")
    integer_fields = ("physics_hz", "tank_hp")
    float_fields = ("tank_speed", "bullet_speed", "tank_radius", "bullet_radius", "fire_cooldown_s", "match_duration_s", "request_timeout_s")
    for field in integer_fields:
        value = data.get(field)
        if type(value) is not int or value <= 0:
            raise ValueError(f"{field} must be a positive integer")
    for field in float_fields:
        value = data.get(field)
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value <= 0:
            raise ValueError(f"{field} must be a finite positive number")
    return GameConfig(
        physics_hz=int(data["physics_hz"]),
        tank_speed=float(data["tank_speed"]),
        bullet_speed=float(data["bullet_speed"]),
        tank_radius=float(data["tank_radius"]),
        bullet_radius=float(data["bullet_radius"]),
        tank_hp=int(data["tank_hp"]),
        fire_cooldown_s=float(data["fire_cooldown_s"]),
        match_duration_s=float(data["match_duration_s"]),
        request_timeout_s=float(data["request_timeout_s"]),
        agents=agents,
    )
