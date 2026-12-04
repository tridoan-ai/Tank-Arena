from __future__ import annotations

from dataclasses import dataclass, field
import math


@dataclass(frozen=True, slots=True)
class Vec2:
    x: float
    y: float

    def __add__(self, other: Vec2) -> Vec2:
        return Vec2(self.x + other.x, self.y + other.y)

    def __sub__(self, other: Vec2) -> Vec2:
        return Vec2(self.x - other.x, self.y - other.y)

    def __mul__(self, scalar: float) -> Vec2:
        return Vec2(self.x * scalar, self.y * scalar)

    def length(self) -> float:
        return math.hypot(self.x, self.y)

    def normalized(self) -> Vec2:
        length = self.length()
        return Vec2(0.0, 0.0) if length == 0 else Vec2(self.x / length, self.y / length)

    def as_tuple(self) -> tuple[float, float]:
        return (self.x, self.y)

    def as_list(self) -> list[float]:
        return [self.x, self.y]


@dataclass(frozen=True, slots=True)
class AgentConfig:
    id: str
    visual_id: str
    model: str | None


@dataclass(frozen=True, slots=True)
class FeatureFlag:
    name: str
    enabled: bool
    prompt_enabled: str
    prompt_disabled: str


DEFAULT_REWARDS = (
    FeatureFlag("live", True, "Prioritize staying alive.", "Survival does not affect ranking."),
    FeatureFlag("kill", True, "Among equally surviving agents, kills rank higher.", "Kills do not affect ranking."),
)


@dataclass(frozen=True, slots=True)
class GameConfig:
    physics_hz: int
    tank_speed: float
    bullet_speed: float
    tank_radius: float
    bullet_radius: float
    tank_hp: int
    fire_cooldown_s: float
    match_duration_s: float
    request_timeout_s: float
    agents: tuple[AgentConfig, ...]
    plan_steps: int = 15
    step_duration_s: float = 0.1
    rewards: tuple[FeatureFlag, ...] = DEFAULT_REWARDS
    requirements: tuple[FeatureFlag, ...] = ()
    max_shots_per_step: int = 3


@dataclass(frozen=True, slots=True)
class Action:
    move: Vec2
    aim: Vec2
    fire: bool
    shots: int = 0


@dataclass(frozen=True, slots=True)
class TankState:
    id: str
    position: Vec2
    velocity: Vec2
    aim: Vec2
    hp: int
    next_fire_ms: int = 0
    alive: bool = True


@dataclass(frozen=True, slots=True)
class BulletState:
    id: str
    owner_id: str
    position: Vec2
    velocity: Vec2
    radius: float
    spawn_ms: int


@dataclass(frozen=True, slots=True)
class WorldState:
    t_ms: int
    tanks: tuple[TankState, ...]
    bullets: tuple[BulletState, ...]
    finished: bool = False
    winner_id: str | None = None

    def tank(self, tank_id: str) -> TankState:
        return next(tank for tank in self.tanks if tank.id == tank_id)


@dataclass(frozen=True, slots=True)
class GameEvent:
    type: str
    t_ms: int
    actor_id: str | None = None
    target_id: str | None = None
    details: dict[str, object] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class ActionEvent:
    tank_id: str
    received_ms: int
    accepted: bool
    fired: bool
    reason: str | None = None
