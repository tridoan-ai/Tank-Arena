from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Iterable

from .models import GameEvent, Vec2, WorldState


SPARK_LIFETIME_S = 0.3
POPUP_LIFETIME_S = 0.9


def hp_popup_height(age_s: float) -> float:
    progress = min(1.0, max(0.0, age_s / POPUP_LIFETIME_S))
    return 0.9 * math.sin(math.pi * progress) - 0.2 * progress


@dataclass
class SparkBurst:
    origin: Vec2
    born_s: float
    rays: list[object]


@dataclass
class HpPopup:
    origin: Vec2
    born_s: float
    entity: object
    number: object
    heart_parts: list[object]


class CombatEffects:
    def __init__(self, scene) -> None:
        self.scene = scene
        self.bursts: list[SparkBurst] = []
        self.popups: list[HpPopup] = []
        self.smoke: dict[str, list[object]] = {}

    def ingest(self, events: Iterable[GameEvent], world: WorldState, presentation_s: float) -> None:
        from ursina import Entity, Text, color

        tanks = {tank.id: tank for tank in world.tanks}
        for event in events:
            if event.type == "bullet_destroyed" and event.details.get("reason") in {"wall", "tank", "wreck"}:
                position = event.details.get("position")
                if not isinstance(position, list) or len(position) != 2:
                    continue
                origin = Vec2(float(position[0]), float(position[1]))
                rays = [Entity(parent=self.scene, model="cube", color=color.yellow,
                               scale=(0.06, 0.06, 0.26)) for _ in range(8)]
                self.bursts.append(SparkBurst(origin, event.t_ms / 1000, rays))
            elif event.type == "hit" and event.target_id in tanks:
                position = event.details.get("position")
                origin = Vec2(*position) if isinstance(position, list) and len(position) == 2 else tanks[event.target_id].position
                root = Entity(parent=self.scene, billboard=True)
                red = color.rgb32(255, 95, 110)
                heart_parts = [
                    Entity(parent=root, model="sphere", position=(-0.2, 0.12, 0), scale=(0.33, 0.33, 0.06), color=red),
                    Entity(parent=root, model="sphere", position=(0.08, 0.12, 0), scale=(0.33, 0.33, 0.06), color=red),
                    Entity(parent=root, model="cube", position=(-0.06, -0.09, 0), rotation_z=45,
                           scale=(0.36, 0.36, 0.05), color=red),
                ]
                number = Text(parent=root, text="-1", position=(0.32, 0.2, 0), scale=40, color=red)
                for node in number.text_nodes:
                    node.setShader(number.shader._shader, 101)
                self.popups.append(HpPopup(origin, event.t_ms / 1000, root, number, heart_parts))

    def update(self, presentation_s: float, world: WorldState) -> None:
        from ursina import Entity, color, destroy

        active_bursts: list[SparkBurst] = []
        for burst in self.bursts:
            progress = max(0.0, (presentation_s - burst.born_s) / SPARK_LIFETIME_S)
            if progress >= 1:
                for ray in burst.rays:
                    destroy(ray)
                continue
            for index, ray in enumerate(burst.rays):
                angle = 2 * math.pi * index / len(burst.rays)
                distance = 0.15 + 0.8 * progress
                ray.position = (burst.origin.x + math.cos(angle) * distance, 1.1,
                                -burst.origin.y + math.sin(angle) * distance)
                ray.rotation_y = 90 - math.degrees(angle)
                ray.scale = (0.06 * (1 - progress), 0.06 * (1 - progress), 0.27 * (1 - progress))
                ray.color = color.rgba32(255, 205, 65, round(255 * (1 - progress)))
            active_bursts.append(burst)
        self.bursts = active_bursts

        active_popups: list[HpPopup] = []
        for popup in self.popups:
            progress = max(0.0, (presentation_s - popup.born_s) / POPUP_LIFETIME_S)
            if progress >= 1:
                destroy(popup.number)
                for part in popup.heart_parts:
                    destroy(part)
                destroy(popup.entity)
                continue
            popup.entity.position = (popup.origin.x, 1.15 + hp_popup_height(presentation_s - popup.born_s), -popup.origin.y)
            fade = color.rgba32(255, 95, 110, round(255 * (1 - progress)))
            popup.number.color = fade
            for part in popup.heart_parts:
                part.color = fade
            active_popups.append(popup)
        self.popups = active_popups

        for tank in world.tanks:
            if tank.alive:
                continue
            if tank.id not in self.smoke:
                self.smoke[tank.id] = [Entity(parent=self.scene, model="sphere", color=color.rgba32(85, 90, 92, 95)) for _ in range(3)]
            for index, puff in enumerate(self.smoke[tank.id]):
                phase = (presentation_s * 0.55 + index / 3) % 1.0
                puff.position = (tank.position.x + 0.15 * math.sin(index * 2 + phase * 3),
                                 0.65 + 1.2 * phase,
                                 -tank.position.y + 0.12 * math.cos(index * 2 + phase * 3))
                size = 0.18 + 0.36 * phase
                puff.scale = (size, size, size)
                puff.color = color.rgba32(75, 80, 82, round(105 * (1 - phase)))

    def clear(self) -> None:
        from ursina import destroy

        for burst in self.bursts:
            for ray in burst.rays:
                destroy(ray)
        for popup in self.popups:
            destroy(popup.number)
            for part in popup.heart_parts:
                destroy(part)
            destroy(popup.entity)
        for puffs in self.smoke.values():
            for puff in puffs:
                destroy(puff)
        self.bursts.clear()
        self.popups.clear()
        self.smoke.clear()
