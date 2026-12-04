from __future__ import annotations

import json
import math
from pathlib import Path

import yaml

from .models import AgentConfig, DEFAULT_REWARDS, FeatureFlag, GameConfig


def parse_flags(raw: object, field: str) -> tuple[FeatureFlag, ...]:
    if not isinstance(raw, list):
        raise ValueError(f"{field} must be a list")
    flags: list[FeatureFlag] = []
    for item in raw:
        if not isinstance(item, dict) or not isinstance(item.get("name"), str) or not item["name"]:
            raise ValueError(f"{field} entries need a name")
        if type(item.get("enabled")) is not bool or any(not isinstance(item.get(key), str) or not item[key].strip() for key in ("prompt_enabled", "prompt_disabled")):
            raise ValueError(f"{field} entries need enabled and both prompts")
        flags.append(FeatureFlag(item["name"], item["enabled"], item["prompt_enabled"], item["prompt_disabled"]))
    if len({flag.name for flag in flags}) != len(flags):
        raise ValueError(f"{field} names must be unique")
    if field == "rewards" and ({flag.name for flag in flags} - {"live", "kill"}):
        raise ValueError("unsupported reward name")
    return tuple(flags)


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
    integer_fields = ("physics_hz", "tank_hp", "plan_steps", "max_shots_per_step")
    data.setdefault("max_shots_per_step", 3)
    float_fields = ("tank_speed", "bullet_speed", "tank_radius", "bullet_radius", "fire_cooldown_s", "match_duration_s", "request_timeout_s", "step_duration_s")
    for field in integer_fields:
        value = data.get(field)
        if type(value) is not int or value <= 0:
            raise ValueError(f"{field} must be a positive integer")
    for field in float_fields:
        value = data.get(field)
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value <= 0:
            raise ValueError(f"{field} must be a finite positive number")
    if not math.isclose(data["step_duration_s"] * data["physics_hz"], round(data["step_duration_s"] * data["physics_hz"]), abs_tol=1e-9):
        raise ValueError("step_duration_s must be a whole number of physics ticks")
    rewards = parse_flags(data["rewards"], "rewards") if "rewards" in data else DEFAULT_REWARDS
    requirements = parse_flags(data.get("requirements", []), "requirements")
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
        plan_steps=data["plan_steps"],
        step_duration_s=float(data["step_duration_s"]),
        rewards=rewards,
        requirements=requirements,
        max_shots_per_step=data["max_shots_per_step"],
    )
