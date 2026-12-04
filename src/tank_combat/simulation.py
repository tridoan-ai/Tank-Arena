from __future__ import annotations

from dataclasses import dataclass, replace
import math

from .maps import MapDefinition, Rect
from .models import Action, ActionEvent, BulletState, GameConfig, GameEvent, TankState, Vec2, WorldState


@dataclass(slots=True)
class PendingBurst:
    remaining: int
    next_time_s: float
    interval_s: float
    aim: Vec2


def _circle_overlaps_rect(point: Vec2, radius: float, rect: Rect) -> bool:
    closest_x = min(max(point.x, rect.left), rect.right)
    closest_y = min(max(point.y, rect.top), rect.bottom)
    return (point.x - closest_x) ** 2 + (point.y - closest_y) ** 2 < radius**2


def _segment_aabb_hit(start: Vec2, end: Vec2, rect: Rect) -> float | None:
    dx, dy = end.x - start.x, end.y - start.y
    entry, exit = 0.0, 1.0
    for origin, velocity, low, high in ((start.x, dx, rect.left, rect.right), (start.y, dy, rect.top, rect.bottom)):
        if abs(velocity) < 1e-12:
            if not low <= origin <= high:
                return None
            continue
        near, far = (low - origin) / velocity, (high - origin) / velocity
        if near > far:
            near, far = far, near
        entry, exit = max(entry, near), min(exit, far)
        if entry > exit:
            return None
    return entry if 0 <= entry <= 1 else None


def _segment_circle_hit(start: Vec2, end: Vec2, center: Vec2, radius: float) -> float | None:
    direction = end - start
    offset = start - center
    a = direction.x**2 + direction.y**2
    c = offset.x**2 + offset.y**2 - radius**2
    if c <= 0:
        return 0.0
    if a == 0:
        return None
    b = 2 * (offset.x * direction.x + offset.y * direction.y)
    discriminant = b * b - 4 * a * c
    if discriminant < 0:
        return None
    hit = (-b - math.sqrt(discriminant)) / (2 * a)
    return hit if 0 <= hit <= 1 else None


def _segment_rect_hit(start: Vec2, end: Vec2, rect: Rect, radius: float) -> float | None:
    # Sweeping a circle against a rectangle gives straight sides and four
    # rounded corners. An expanded AABB alone also fills the empty corners.
    sides = (
        Rect(rect.left - radius, rect.top, rect.right + radius, rect.bottom),
        Rect(rect.left, rect.top - radius, rect.right, rect.bottom + radius),
    )
    hits = [_segment_aabb_hit(start, end, side) for side in sides]
    hits.extend(
        _segment_circle_hit(start, end, Vec2(x, y), radius)
        for x in (rect.left, rect.right) for y in (rect.top, rect.bottom)
    )
    return min((hit for hit in hits if hit is not None), default=None)


class Simulation:
    def __init__(self, config: GameConfig, map_def: MapDefinition, spawns: dict[str, Vec2]) -> None:
        self.config = config
        self.map = map_def
        self._time_s = 0.0
        self.tanks = {
            tank_id: TankState(tank_id, position, Vec2(0, 0), Vec2(1, 0), config.tank_hp)
            for tank_id, position in spawns.items()
        }
        self.bullets: dict[str, BulletState] = {}
        self.pending_bursts: dict[str, PendingBurst] = {}
        self.events: list[GameEvent] = []
        self._next_bullet = 1
        self.finished = False
        self.winner_id: str | None = None

    @property
    def t_ms(self) -> int:
        return round(self._time_s * 1000)

    def snapshot(self) -> WorldState:
        return WorldState(self.t_ms, tuple(self.tanks.values()), tuple(self.bullets.values()), self.finished, self.winner_id)

    def apply_action(self, tank_id: str, action: Action, received_ms: int) -> ActionEvent:
        tank = self.tanks.get(tank_id)
        if tank is None or not tank.alive or self.finished:
            return ActionEvent(tank_id, received_ms, False, False, "tank unavailable")
        shots = action.shots if action.shots else int(action.fire)
        if shots < 0 or shots > self.config.max_shots_per_step or (not action.fire and shots):
            return ActionEvent(tank_id, received_ms, False, False, "invalid shot count")
        move = action.move.normalized() * self.config.tank_speed
        aim = action.aim.normalized() if action.aim.length() else tank.aim
        fired = bool(shots and self.t_ms >= tank.next_fire_ms and aim.length())
        next_fire_ms = tank.next_fire_ms
        if fired:
            self._fire_bullet(tank_id, tank.position, aim)
            if shots > 1:
                interval_s = self.config.step_duration_s / shots
                self.pending_bursts[tank_id] = PendingBurst(shots - 1, self._time_s + interval_s, interval_s, aim)
            next_fire_ms = self.t_ms + round(self.config.fire_cooldown_s * 1000)
        self.tanks[tank_id] = replace(tank, velocity=move, aim=aim, next_fire_ms=next_fire_ms)
        return ActionEvent(tank_id, received_ms, True, fired)

    def _fire_bullet(self, tank_id: str, position: Vec2, aim: Vec2) -> None:
        bullet_id = f"bullet_{self._next_bullet}"
        self._next_bullet += 1
        muzzle = position + aim * (self.config.tank_radius + self.config.bullet_radius + 0.02)
        self.bullets[bullet_id] = BulletState(bullet_id, tank_id, muzzle, aim * self.config.bullet_speed, self.config.bullet_radius, self.t_ms)
        self.events.append(GameEvent("fire", self.t_ms, tank_id, details={"bullet_id": bullet_id}))

    def _continue_bursts(self) -> None:
        for tank_id, burst in tuple(self.pending_bursts.items()):
            tank = self.tanks[tank_id]
            if not tank.alive:
                del self.pending_bursts[tank_id]
                continue
            while burst.remaining and self._time_s + 1e-9 >= burst.next_time_s:
                self._fire_bullet(tank_id, tank.position, burst.aim)
                burst.remaining -= 1
                burst.next_time_s += burst.interval_s
            if burst.remaining == 0:
                del self.pending_bursts[tank_id]

    def _tank_position_valid(self, tank_id: str, position: Vec2) -> bool:
        r = self.config.tank_radius
        if not (r <= position.x <= self.map.width - r and r <= position.y <= self.map.height - r):
            return False
        if any(_circle_overlaps_rect(position, r, fence) for fence in self.map.fences):
            return False
        return all(
            other.id == tank_id or (other.position - position).length() >= 2 * r
            for other in self.tanks.values()
        )

    def _move_tanks(self, dt_s: float) -> None:
        increments = max(1, math.ceil(dt_s * self.config.tank_speed / 0.2))
        step_s = dt_s / increments
        for _ in range(increments):
            for tank_id, tank in tuple(self.tanks.items()):
                if not tank.alive or tank.velocity.length() == 0:
                    continue
                current = tank.position
                x_only = Vec2(current.x + tank.velocity.x * step_s, current.y)
                if self._tank_position_valid(tank_id, x_only):
                    current = x_only
                y_only = Vec2(current.x, current.y + tank.velocity.y * step_s)
                if self._tank_position_valid(tank_id, y_only):
                    current = y_only
                self.tanks[tank_id] = replace(tank, position=current)

    def _move_bullets(self, dt_s: float) -> list[GameEvent]:
        events: list[GameEvent] = []
        for bullet_id, bullet in tuple(self.bullets.items()):
            start = bullet.position
            end = start + bullet.velocity * dt_s
            first_hit = 2.0
            hit_tank: str | None = None
            for fence in self.map.fences:
                t = _segment_rect_hit(start, end, fence, bullet.radius)
                if t is not None and t < first_hit:
                    first_hit, hit_tank = t, None
            for tank in self.tanks.values():
                if tank.id == bullet.owner_id:
                    continue
                t = _segment_circle_hit(start, end, tank.position, self.config.tank_radius + bullet.radius)
                if t is not None and t < first_hit:
                    first_hit, hit_tank = t, tank.id
            if first_hit <= 1:
                del self.bullets[bullet_id]
                impact = start + (end - start) * first_hit
                reason = "wall" if hit_tank is None else "tank" if self.tanks[hit_tank].alive else "wreck"
                if reason == "tank":
                    assert hit_tank is not None
                    tank = self.tanks[hit_tank]
                    hp = max(0, tank.hp - 1)
                    self.tanks[hit_tank] = replace(tank, hp=hp, alive=hp > 0, velocity=tank.velocity if hp > 0 else Vec2(0, 0))
                    events.append(GameEvent("hit", self.t_ms, bullet.owner_id, hit_tank,
                                            {"damage": 1, "hp": hp, "position": tank.position.as_list()}))
                    if hp == 0:
                        events.append(GameEvent("death", self.t_ms, hit_tank, details={"killer_id": bullet.owner_id}))
                events.append(GameEvent(
                    "bullet_destroyed", self.t_ms, bullet.owner_id, hit_tank,
                    {"bullet_id": bullet_id, "reason": reason, "position": impact.as_list()},
                ))
            elif not (0 <= end.x <= self.map.width and 0 <= end.y <= self.map.height):
                del self.bullets[bullet_id]
                events.append(GameEvent(
                    "bullet_destroyed", self.t_ms, bullet.owner_id,
                    details={"bullet_id": bullet_id, "reason": "map_edge", "position": end.as_list()},
                ))
            else:
                self.bullets[bullet_id] = replace(bullet, position=end)
        return events

    def step(self, dt_s: float) -> list[GameEvent]:
        if dt_s < 0:
            raise ValueError("dt_s must be nonnegative")
        if self.finished or dt_s == 0:
            return []
        self._move_tanks(dt_s)
        self._time_s += dt_s
        events = self._move_bullets(dt_s)
        alive = [tank.id for tank in self.tanks.values() if tank.alive]
        # Repeated fixed steps can land a few floating-point ulps below the limit.
        if len(alive) <= 1 or self._time_s + 1e-9 >= self.config.match_duration_s:
            self.finished = True
            self.winner_id = alive[0] if len(alive) == 1 else None
            events.append(GameEvent("finish", self.t_ms, self.winner_id))
        if not self.finished:
            self._continue_bursts()
        self.events.extend(events)
        return events
