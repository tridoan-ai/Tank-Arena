from types import SimpleNamespace

from panda3d.core import NodePath
from ursina import Entity, color, destroy, scene

from tank_combat.combat_effects import CombatEffects
from tank_combat.match import MatchStatus
from tank_combat.models import BulletState, TankState, Vec2, WorldState
from tank_combat.view import GameView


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
