from __future__ import annotations

from collections import deque
from dataclasses import dataclass
import json
import math
from pathlib import Path
import random

from .models import Vec2


@dataclass(frozen=True, slots=True)
class Rect:
    left: float
    top: float
    right: float
    bottom: float


@dataclass(frozen=True, slots=True)
class SpawnZone:
    id: str
    center: tuple[int, int]
    radius_cells: int
    candidates: tuple[tuple[int, int], ...]


@dataclass(frozen=True, slots=True)
class MapDefinition:
    id: str
    width: int
    height: int
    fence_segments: tuple[tuple[tuple[int, int], tuple[int, int]], ...]
    fences: tuple[Rect, ...]
    spawn_zones: tuple[SpawnZone, ...]


def _blocked_cells(segments: tuple[tuple[tuple[int, int], tuple[int, int]], ...]) -> set[tuple[int, int]]:
    blocked: set[tuple[int, int]] = set()
    for (x0, y0), (x1, y1) in segments:
        if x0 == x1:
            blocked.update((x0, y) for y in range(min(y0, y1), max(y0, y1) + 1))
        else:
            blocked.update((x, y0) for x in range(min(x0, x1), max(x0, x1) + 1))
    return blocked


def load_map(path: Path) -> MapDefinition:
    data = json.loads(path.read_text(encoding="utf-8"))
    width, height = map(int, data["grid_size"])
    if (width, height) != (48, 32):
        raise ValueError(f"map {data.get('id')} must be 48x32")
    segments = tuple((tuple(item["from"]), tuple(item["to"])) for item in data["fences"])
    fences: list[Rect] = []
    for (x0, y0), (x1, y1) in segments:
        if not (0 <= x0 < width and 0 <= x1 < width and 0 <= y0 < height and 0 <= y1 < height) or (x0 != x1 and y0 != y1):
            raise ValueError(f"map {data['id']} has invalid fence")
        if y0 == y1:
            fences.append(Rect(min(x0, x1), y0 + 0.42, max(x0, x1) + 1, y0 + 0.58))
        else:
            fences.append(Rect(x0 + 0.42, min(y0, y1), x0 + 0.58, max(y0, y1) + 1))
    blocked = _blocked_cells(segments)
    zones: list[SpawnZone] = []
    for raw in data["spawn_zones"]:
        cx, cy = map(int, raw["center"])
        radius = int(raw["radius_cells"])
        choices = tuple((x, y) for x in range(cx - radius, cx + radius + 1) for y in range(cy - radius, cy + radius + 1)
                        if 0 <= x < width and 0 <= y < height and (x, y) not in blocked
                        and all(math.dist((x, y), fence_cell) >= 1.5 for fence_cell in blocked))
        if len(choices) < 4:
            raise ValueError(f"map {data['id']} spawn zone {raw['id']} has insufficient clearance")
        zones.append(SpawnZone(str(raw["id"]), (cx, cy), radius, choices))
    if len(zones) != 10 or [z.id for z in zones] != list("ABCDEFGHIJ"):
        raise ValueError(f"map {data['id']} must have spawn zones A-J")
    for i, first in enumerate(zones):
        for second in zones[i + 1:]:
            if min(math.dist(a, b) for a in first.candidates for b in second.candidates) < 9:
                raise ValueError(f"map {data['id']} spawn zones too close")
    start = zones[0].candidates[0]
    seen = {start}
    queue = deque([start])
    while queue:
        x, y = queue.popleft()
        for neighbor in ((x - 1, y), (x + 1, y), (x, y - 1), (x, y + 1)):
            if 0 <= neighbor[0] < width and 0 <= neighbor[1] < height and neighbor not in blocked and neighbor not in seen:
                seen.add(neighbor)
                queue.append(neighbor)
    if any(cell not in seen for zone in zones for cell in zone.candidates):
        raise ValueError(f"map {data['id']} spawn zones are disconnected")
    return MapDefinition(str(data["id"]), width, height, segments, tuple(fences), tuple(zones))


def choose_spawns(map_def: MapDefinition, seed: int) -> dict[str, Vec2]:
    rng = random.Random(seed)
    return {zone.id: Vec2(*(coordinate + 0.5 for coordinate in rng.choice(zone.candidates))) for zone in map_def.spawn_zones}
