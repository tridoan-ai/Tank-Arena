from pathlib import Path
from types import SimpleNamespace

from panda3d.core import NodePath
from ursina import Entity, color, destroy, scene
from ursina.mesh_importer import obj_to_ursinamesh

from tank_combat.match import MatchStatus
from tank_combat.models import BulletState, TankState, Vec2, WorldState
from tank_combat.combat_effects import CombatEffects
from tank_combat.results import summarize_match
from tank_combat.view import GameView, MAP_MESH_X_OFFSET, MAP_MESH_X_SCALE, final_result_lines, heading_degrees, world_to_render


def test_world_coordinates_match_z_up_obj_after_import_transform() -> None:
    assert world_to_render(Vec2(3.5, 5.5)) == (3.5, 0.0, -5.5)
    assert heading_degrees(Vec2(1, 0)) == 180
    assert heading_degrees(Vec2(0, 1)) == 270
    assert heading_degrees(Vec2(-1, 0)) == 0


def test_rendered_vertical_wall_aligns_with_physics_coordinates() -> None:
    root = Path(__file__).resolve().parents[1]
    mesh = obj_to_ursinamesh(folder=root / "assets/maps", name="open_triangle", return_mesh=True)
    fence_color = (0.47, 0.53, 0.51, 1)
    wall_x = {
        round(MAP_MESH_X_OFFSET + MAP_MESH_X_SCALE * vertex[0], 2)
        for vertex, color in zip(mesh.vertices, mesh.colors)
        if color == fence_color and 10 <= vertex[1] <= 14
    }
    assert {21.44, 21.56}.issubset(wall_x)


def test_victory_screen_lists_survivor_and_ranks_every_agent() -> None:
    summary = summarize_match([
        {"kind": "start", "agents": [{"id": "agent_01"}, {"id": "agent_02"}]},
        {"kind": "hit", "actor_id": "agent_02", "damage": 1},
        {"kind": "death", "actor_id": "agent_02", "t_ms": 1200},
        {"kind": "finish", "winner_id": "agent_01", "t_ms": 2000},
    ])
    title, rows = final_result_lines(summary, {"agent_01"}, {"agent_01": "anthropic/claude-haiku-4.5", "agent_02": "deepseek/deepseek-chat-v3.1"})
    assert "agent_01" in title
    assert len(rows) == 2
    assert rows[0].startswith("1.") and "claude-haiku-4.5" in rows[0]
    assert rows[1].startswith("2.") and "agent_02" in rows[1] and "1.2s" in rows[1]


def test_firing_second_bullet_keeps_first_bullet_mesh_attached() -> None:
    view = GameView.__new__(GameView)
    view._Entity = Entity
    view._scene = scene
    view.bullet_mesh = NodePath("bullet mesh")
    view.bullets = {}
    view.tanks = {}
    view.rows = {}
    view.model_names = {}
    view.title = SimpleNamespace(setText=lambda _text: None)
    view.map_name = "test"
    view.result_frame = None
    view.effects = CombatEffects(scene)
    status = MatchStatus(True, ())
    first = BulletState("bullet_1", "a", Vec2(4, 4), Vec2(8, 0), 0.12, 0)
    second = BulletState("bullet_2", "a", Vec2(4, 4), Vec2(8, 0), 0.12, 1000)

    try:
        view.render(WorldState(0, (), (first,)), status)
        view.render(WorldState(1000, (), (first, second)), status)

        assert view.bullets["bullet_1"].model.getParent() == view.bullets["bullet_1"]
        assert view.bullets["bullet_2"].model.getParent() == view.bullets["bullet_2"]
    finally:
        for entity in view.bullets.values():
            destroy(entity)
        view.effects.clear()
        view.bullet_mesh.removeNode()


def test_destroyed_tank_stays_visible_with_smoke_and_gray_hud() -> None:
    view = GameView.__new__(GameView)
    view._Entity = Entity
    view._scene = scene
    view._color = color
    view.bullet_mesh = NodePath("bullet mesh")
    view.bullets = {}
    body, turret = Entity(parent=scene), Entity(parent=scene)
    body_visual, turret_visual = Entity(parent=body, model="cube"), Entity(parent=turret, model="cube")
    view.tanks = {"b": (body, turret)}
    view.tank_meshes = {"b": (body_visual, turret_visual)}
    row = SimpleNamespace(text="", fg=None, setText=lambda value: setattr(row, "text", value),
                          setFg=lambda value: setattr(row, "fg", value))
    view.rows = {"b": row}
    view.row_colors = {"b": (1, 1, 1, 1)}
    view.model_names = {}
    view.title = SimpleNamespace(setText=lambda _text: None)
    view.map_name = "test"
    view.result_frame = None
    view.effects = CombatEffects(scene)
    wreck = TankState("b", Vec2(8.5, 3.5), Vec2(0, 0), Vec2(1, 0), 0, alive=False)
    try:
        view.render(WorldState(1000, (wreck,), ()), MatchStatus(True, ()), presentation_s=1.0)
        assert body.enabled and turret.enabled
        assert body.position == (8.5, 0, -3.5)
        assert turret.rotation_z != 0
        assert body_visual.color[0] < 0.5 and turret_visual.color[0] < 0.5
        assert "DESTROYED" in row.text
        assert row.fg == (0.55, 0.58, 0.60, 1)
        assert "b" in view.effects.smoke
    finally:
        view.effects.clear()
        destroy(body)
        destroy(turret)
        view.bullet_mesh.removeNode()
