import pytest
from panda3d.core import Shader, ShaderAttrib
from ursina import scene

from tank_combat.combat_effects import CombatEffects, hp_popup_height
from tank_combat.models import GameEvent, TankState, Vec2, WorldState


def test_hp_popup_jumps_then_drops() -> None:
    assert hp_popup_height(0.0) == 0.0
    assert hp_popup_height(0.4) > 0.5
    assert hp_popup_height(0.9) < hp_popup_height(0.4)


def test_impact_and_hp_effects_expire_but_wreck_smoke_persists() -> None:
    effects = CombatEffects(scene)
    alive = TankState("b", Vec2(8.5, 3.5), Vec2(0, 0), Vec2(1, 0), 1)
    world = WorldState(0, (alive,), ())
    events = (
        GameEvent("bullet_destroyed", 0, "a", "b", {"bullet_id": "bullet_1", "reason": "tank", "position": [8, 3.5]}),
        GameEvent("hit", 0, "a", "b", {"damage": 1, "hp": 0}),
        GameEvent("bullet_destroyed", 0, "a", details={"bullet_id": "bullet_2", "reason": "map_edge", "position": [48, 3.5]}),
    )
    try:
        effects.ingest(events, world, 0.0)
        assert len(effects.bursts) == 1
        assert len(effects.bursts[0].rays) == 8
        assert len(effects.popups) == 1
        popup = effects.popups[0]
        assert popup.number.text == "-1"
        assert len(popup.heart_parts) == 3
        bounds = popup.number.getTightBounds()
        assert bounds[1].x - bounds[0].x > 0.5

        effects.update(0.15, world)
        assert effects.bursts[0].rays[0].color[3] == pytest.approx(0.5, abs=0.01)
        assert effects.popups[0].number.color[3] < 1

        wreck = WorldState(1000, (TankState("b", alive.position, alive.velocity, alive.aim, 0, alive=False),), ())
        effects.update(1.0, wreck)
        assert not effects.bursts
        assert not effects.popups
        assert "b" in effects.smoke
        assert len(effects.smoke["b"]) == 3
        assert all(puff.color[3] < 0.5 for puff in effects.smoke["b"])
    finally:
        effects.clear()
    assert not effects.smoke


def test_hp_popup_font_shader_overrides_scene_shader() -> None:
    scene_shader = Shader.make(Shader.SL_GLSL,
                               vertex="#version 120\nvoid main(){gl_Position=ftransform();}",
                               fragment="#version 120\nvoid main(){gl_FragColor=vec4(1.0);}")
    scene.setShader(scene_shader, 100)
    effects = CombatEffects(scene)
    tank = TankState("b", Vec2(8.5, 3.5), Vec2(0, 0), Vec2(1, 0), 2)
    try:
        effects.ingest((GameEvent("hit", 0, "a", "b", {"damage": 1, "hp": 1}),),
                       WorldState(0, (tank,), ()), 0.0)
        popup = effects.popups[0]
        assert all(node.getNetState().getAttrib(ShaderAttrib).getShader() == popup.number.shader._shader
                   for node in popup.number.text_nodes)
    finally:
        effects.clear()
        scene.clearShader()
