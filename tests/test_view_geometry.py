from types import SimpleNamespace

from panda3d.core import NodePath
from ursina import Entity, destroy, scene

from tank_combat.match import MatchStatus
from tank_combat.models import BulletState, Vec2, WorldState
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
        view.bullet_mesh.removeNode()
