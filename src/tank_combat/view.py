from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Collection

from .combat_effects import CombatEffects
from .match import MatchStatus
from .models import GameEvent, Vec2, WorldState
from .results import MatchSummary, rank_agents


# Ursina's OBJ importer mirrors the X coordinates in the source map mesh.
MAP_MESH_X_OFFSET = 0.0
MAP_MESH_X_SCALE = -1.0


def world_to_render(position: Vec2) -> tuple[float, float, float]:
    return (position.x, 0.0, -position.y)


def heading_degrees(direction: Vec2) -> float:
    if direction.length() == 0:
        return 180.0
    # Ursina's OBJ importer mirrors X, so an unrotated barrel points toward -X.
    return (math.degrees(math.atan2(direction.y, direction.x)) + 180) % 360


def final_result_lines(summary: MatchSummary, alive_ids: Collection[str], model_names: dict[str, str]) -> tuple[str, tuple[str, ...]]:
    title = f"VICTORY: {summary.winner_id}" if summary.winner_id else "DRAW"
    rows = tuple(
        f"{place}. {agent_id}  {model_names.get(agent_id, 'FAKE').rsplit('/', 1)[-1][:19]}  "
        f"{summary.survival_ms[agent_id] / 1000:.1f}s  {summary.kills.get(agent_id, 0)} kills  {summary.damage_dealt.get(agent_id, 0)} dmg"
        for place, agent_id in enumerate(rank_agents(summary, alive_ids), 1)
    )
    return title, rows


class GameView:
    def __init__(self, manifest_path: Path, map_id: str, visual_ids: dict[str, str], model_names: dict[str, str] | None = None) -> None:
        from direct.gui.OnscreenText import OnscreenText
        from panda3d.core import Shader
        from ursina import Entity, camera, color, load_model, scene, window

        self._Entity = Entity
        self._camera = camera
        self._color = color
        self._scene = scene
        self._load_model = load_model
        # The default Ursina shaders require GLSL 1.30/1.40, while some macOS
        # OpenGL contexts only expose 1.20. OBJ material colors are vertex colors.
        scene.setShader(
            Shader.make(
                Shader.SL_GLSL,
                vertex=(
                    "#version 120\n"
                    "varying vec4 vertex_color;\n"
                    "void main() { gl_Position = ftransform(); vertex_color = gl_Color; }"
                ),
                fragment=(
                    "#version 120\n"
                    "varying vec4 vertex_color; uniform vec4 p3d_ColorScale;\n"
                    "void main() { gl_FragColor = vertex_color * p3d_ColorScale; }"
                ),
            ),
            100,
        )
        self._asset_root = manifest_path.parent
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        map_data = next(entry for entry in manifest["maps"] if entry["id"] == map_id)
        self._arena_width, self._arena_height = manifest["arena_grid"]
        map_path = self._asset_root / map_data["mesh"]
        map_mesh = load_model(map_path.name, folder=map_path.parent, use_deepcopy=True)
        self.map_entity = Entity(parent=scene, model=map_mesh, x=MAP_MESH_X_OFFSET, scale_x=MAP_MESH_X_SCALE, rotation_x=-90, double_sided=True)
        self.visuals = {entry["id"]: entry for entry in manifest["tank_models"]}
        self.model_names = model_names or {}
        self.tanks: dict[str, tuple[object, object]] = {}
        self.tank_meshes: dict[str, tuple[object, object]] = {}
        self.bullets: dict[str, object] = {}
        self.effects = CombatEffects(scene)
        self.ui: list[object] = []
        self.result_frame: object | None = None
        for tank_id, visual_id in visual_ids.items():
            visual = self.visuals[visual_id]
            body_path = self._asset_root / visual["body"]
            turret_path = self._asset_root / visual["turret"]
            body_root = Entity(parent=scene)
            turret_root = Entity(parent=scene)
            body_mesh = Entity(parent=body_root, model=load_model(body_path.name, folder=body_path.parent), rotation_x=-90, double_sided=True)
            turret_mesh = Entity(parent=turret_root, model=load_model(turret_path.name, folder=turret_path.parent), rotation_x=-90, double_sided=True)
            self.tanks[tank_id] = (body_root, turret_root)
            self.tank_meshes[tank_id] = (body_mesh, turret_mesh)
        bullet_path = self._asset_root / manifest["props"]["bullet"]
        self.bullet_mesh = load_model(bullet_path.name, folder=bullet_path.parent)
        camera.orthographic = True
        camera.fov = 55
        camera.position = (self._arena_width / 2, 55, -self._arena_height / 2 + 22)
        camera.look_at((self._arena_width / 2, 0, -self._arena_height / 2))
        window.title = "Tank Combat — LLM Arena"
        window.color = color.rgb(12 / 255, 24 / 255, 26 / 255)
        self.title = OnscreenText(text="", pos=(-1.43, 0.91), align=0, scale=0.045, fg=(1, 1, 1, 1), mayChange=True)
        self.help = OnscreenText(text="P pause   R restart   1-5 map   Esc quit", pos=(-1.43, -0.91), align=0, scale=0.036, fg=(0.8, 0.85, 0.85, 1))
        self.ui.extend((self.title, self.help))
        self.rows: dict[str, object] = {}
        self.row_colors: dict[str, tuple[float, float, float, float]] = {}
        for index, (tank_id, visual_id) in enumerate(visual_ids.items()):
            hex_color = self.visuals[visual_id]["color"]
            rgb = tuple(int(hex_color[i : i + 2], 16) for i in (1, 3, 5))
            row = OnscreenText(text="", pos=(0.97, 0.79 - index * 0.145), align=0, scale=0.036, fg=(*[value / 255 for value in rgb], 1), mayChange=True)
            self.rows[tank_id] = row
            self.row_colors[tank_id] = (*[value / 255 for value in rgb], 1)
            self.ui.append(row)
        self.map_name = map_id

    def _show_final_result(self, world: WorldState, summary: MatchSummary) -> None:
        from direct.gui.DirectGui import DirectFrame
        from direct.gui.OnscreenText import OnscreenText
        from panda3d.core import TextNode

        title, rows = final_result_lines(summary, {tank.id for tank in world.tanks if tank.alive}, self.model_names)
        frame = DirectFrame(frameColor=(0.025, 0.065, 0.08, 0.96), frameSize=(-0.88, 0.88, -0.66, 0.66), sortOrder=10)
        self.result_frame = frame
        self.ui.append(frame)
        self.ui.append(OnscreenText(text=title, parent=frame, pos=(0, 0.48), align=TextNode.ACenter, scale=0.075, fg=(1, 0.83, 0.32, 1)))
        self.ui.append(OnscreenText(text="RANKING  •  Survival / Damage", parent=frame, pos=(0, 0.34), align=TextNode.ACenter, scale=0.046, fg=(0.72, 0.86, 0.87, 1)))
        for index, row in enumerate(rows):
            self.ui.append(OnscreenText(
                text=row, parent=frame, pos=(-0.77, 0.20 - index * 0.13),
                align=TextNode.ALeft, scale=0.048,
                fg=(1, 0.86, 0.38, 1) if index == 0 else (0.92, 0.96, 0.96, 1),
            ))
        self.ui.append(OnscreenText(text="R restart  •  Esc quit", parent=frame, pos=(0, -0.54), align=TextNode.ACenter, scale=0.044, fg=(0.7, 0.82, 0.84, 1)))

    def render(self, world: WorldState, match_status: MatchStatus, summary: MatchSummary | None = None,
               *, events: Collection[GameEvent] = (), presentation_s: float | None = None) -> None:
        from ursina import destroy

        effect_time = world.t_ms / 1000 if presentation_s is None else presentation_s
        remaining = sum(tank.alive for tank in world.tanks)
        headline = f"{self.map_name}   {world.t_ms / 1000:.1f}s   alive {remaining}/{len(world.tanks)}"
        if world.finished:
            headline += f"   Winner: {world.winner_id or 'draw'}"
        self.title.setText(headline)
        pending = set(match_status.pending_ids)
        for tank in world.tanks:
            body, turret = self.tanks[tank.id]
            body.enabled = turret.enabled = True
            body.position = world_to_render(tank.position)
            turret.position = world_to_render(tank.position)
            if tank.velocity.length():
                body.rotation_y = heading_degrees(tank.velocity)
            turret.rotation_y = heading_degrees(tank.aim)
            turret.rotation_z = 0 if tank.alive else 18
            body_mesh, turret_mesh = self.tank_meshes[tank.id]
            body_mesh.color = turret_mesh.color = self._color.white if tank.alive else self._color.rgba32(120, 120, 120, 255)
            latency = match_status.last_latency_ms.get(tank.id)
            latency_text = "..." if latency is None else f"{latency}ms"
            error = match_status.errors.get(tank.id)
            state = "DESTROYED" if not tank.alive else (f"ERR {error[:12]}" if error else ("THINK" if tank.id in pending else "READY"))
            model_label = self.model_names.get(tank.id, "FAKE").rsplit("/", 1)[-1][:19]
            self.rows[tank.id].setText(f"{tank.id[-2:]} {model_label}\n    HP {tank.hp}  {latency_text:>6}  {state}")
            self.rows[tank.id].setFg(self.row_colors[tank.id] if tank.alive else (0.55, 0.58, 0.60, 1))
        current_ids = {bullet.id for bullet in world.bullets}
        for bullet_id in set(self.bullets) - current_ids:
            destroy(self.bullets.pop(bullet_id))
        for bullet in world.bullets:
            entity = self.bullets.get(bullet.id)
            if entity is None:
                entity = self._Entity(parent=self._scene, model=self.bullet_mesh.copyTo(self._scene), rotation_x=-90, double_sided=True)
                self.bullets[bullet.id] = entity
            entity.position = (bullet.position.x, 0.22, -bullet.position.y)
        self.effects.ingest(events, world, effect_time)
        self.effects.update(effect_time, world)
        if world.finished and summary is not None and self.result_frame is None:
            self._show_final_result(world, summary)

    def destroy(self) -> None:
        from ursina import destroy

        destroy(self.map_entity)
        for body, turret in self.tanks.values():
            destroy(body)
            destroy(turret)
        for bullet in self.bullets.values():
            destroy(bullet)
        self.effects.clear()
        for item in reversed(self.ui):
            item.destroy()
