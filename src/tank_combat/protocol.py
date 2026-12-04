from __future__ import annotations

import json
import math
from typing import Sequence

from .maps import MapDefinition
from .models import Action, GameConfig, Vec2, WorldState


class ProtocolError(ValueError):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


def build_system_prompt(config: GameConfig, map_def: MapDefinition) -> str:
    rules = {
        "arena": {"width": map_def.width, "height": map_def.height, "map_id": map_def.id},
        "tank_speed": config.tank_speed,
        "bullet_speed": config.bullet_speed,
        "tank_radius": config.tank_radius,
        "bullet_radius": config.bullet_radius,
        "tank_hp": config.tank_hp,
        "fire_cooldown_s": config.fire_cooldown_s,
        "max_shots_per_step": config.max_shots_per_step,
        "match_duration_s": config.match_duration_s,
        "fences": [{"from": a, "to": b} for a, b in map_def.fence_segments],
        "plan_steps": config.plan_steps,
        "step_duration_s": config.step_duration_s,
    }
    feature_prompts = " ".join(
        flag.prompt_enabled if flag.enabled else flag.prompt_disabled
        for flag in (*config.rewards, *config.requirements)
    )
    return (
        "You control one tank in a real-time arena. Coordinates have +x right and +y down. "
        "You receive a timestamped observation; the world keeps moving while you think. "
        "Your plan begins when it arrives or after the previous plan finishes. "
        "Each step applies to the tank's then-current position; its movement vector stays active until the next step. "
        f"Return a JSON array of exactly {config.plan_steps} actions, each with move:[x,y], aim:[x,y], fire:boolean, shots:integer. "
        f"Each action lasts {config.step_duration_s} seconds. Set shots to 0 when fire is false, or 1 to {config.max_shots_per_step} when fire is true. "
        "A multi-shot burst is spread evenly over one step; fire cooldown applies between bursts, not between shots in the same burst. "
        "move and aim are direction vectors relative to your own tank, not map positions. "
        "To aim at a target, subtract your position from its position; lead moving targets using their velocity and bullet travel time. "
        "Aim is continuous, not limited to -1, 0, or 1: [3,1] fires about 18.4 degrees below +x. "
        "Vectors may contain any finite numbers; the game normalizes aim to unit length and multiplies it by bullet_speed. "
        "The game also normalizes move. "
        "A zero aim vector is invalid when firing. Do not add markdown or prose. "
        + feature_prompts + "\n"
        "Static game rules and map: " + json.dumps(rules, ensure_ascii=False, separators=(",", ":"))
    )


def _tank_payload(tank, *, current_ms: int) -> dict:
    return {
        "id": tank.id,
        "position": tank.position.as_list(),
        "velocity": tank.velocity.as_list(),
        "aim": tank.aim.as_list(),
        "hp": tank.hp,
        "alive": tank.alive,
        "can_fire": tank.alive and current_ms >= tank.next_fire_ms,
    }


def build_observation(world: WorldState, tank_id: str, history: Sequence[WorldState]) -> dict:
    me = world.tank(tank_id)
    recent: list[dict] = []
    for age_ms in (800, 600, 400, 200):
        target = world.t_ms - age_ms
        if target < 0:
            continue
        candidate = min(history, key=lambda state: abs(state.t_ms - target), default=None)
        if candidate is None or abs(candidate.t_ms - target) > 100:
            continue
        recent.append({
            "age_ms": world.t_ms - candidate.t_ms,
            "tanks": {tank.id: tank.position.as_list() for tank in candidate.tanks if tank.alive},
            "bullets": {bullet.id: bullet.position.as_list() for bullet in candidate.bullets},
        })
    return {
        "observed_at_ms": world.t_ms,
        "self": _tank_payload(me, current_ms=world.t_ms),
        "enemies": [_tank_payload(tank, current_ms=world.t_ms) for tank in world.tanks if tank.id != tank_id],
        "bullets": [{
            "id": bullet.id,
            "owner_id": bullet.owner_id,
            "position": bullet.position.as_list(),
            "velocity": bullet.velocity.as_list(),
        } for bullet in world.bullets],
        "recent_positions": recent,
    }


def _read_vector(value: object, name: str) -> Vec2:
    if not isinstance(value, list) or len(value) != 2:
        raise ProtocolError("bad_vector", f"{name} must be a two-number array")
    if any(isinstance(item, bool) or not isinstance(item, (int, float)) or not math.isfinite(item) for item in value):
        raise ProtocolError("bad_vector", f"{name} must contain finite numbers")
    return Vec2(float(value[0]), float(value[1]))


def _parse_json(text: str) -> object:
    stripped = text.strip() if isinstance(text, str) else text
    if isinstance(stripped, str):
        lines = stripped.splitlines()
        if len(lines) >= 3 and lines[0].lower() in {"```", "```json"} and lines[-1] == "```":
            text = "\n".join(lines[1:-1])
    try:
        return json.loads(text)
    except (json.JSONDecodeError, TypeError) as exc:
        raise ProtocolError("bad_json", "response is not valid JSON") from exc


def _parse_action_value(value: object, max_shots_per_step: int = 3) -> Action:
    if not isinstance(value, dict):
        raise ProtocolError("bad_json", "response must be a JSON object")
    move = _read_vector(value.get("move"), "move")
    aim = _read_vector(value.get("aim"), "aim")
    fire = value.get("fire")
    if not isinstance(fire, bool):
        raise ProtocolError("bad_fire", "fire must be boolean")
    shots = value.get("shots", 0)
    if type(shots) is not int or not 0 <= shots <= max_shots_per_step:
        raise ProtocolError("bad_shots", f"shots must be an integer from 0 to {max_shots_per_step}")
    if "shots" in value and fire != (shots > 0):
        raise ProtocolError("bad_shots", "fire must match whether shots is positive")
    if fire and aim.length() == 0:
        raise ProtocolError("bad_aim", "aim cannot be zero when firing")
    return Action(move, aim, fire, shots)


def parse_action(text: str, max_shots_per_step: int = 3) -> Action:
    return _parse_action_value(_parse_json(text), max_shots_per_step)


def parse_plan(text: str, steps: int, max_shots_per_step: int = 3) -> tuple[Action, ...]:
    value = _parse_json(text)
    if not isinstance(value, list) or len(value) != steps:
        raise ProtocolError("bad_plan", f"response must be an array of exactly {steps} actions")
    return tuple(_parse_action_value(item, max_shots_per_step) for item in value)
