from pathlib import Path

import pytest
from ursina.mesh_importer import obj_to_ursinamesh


ROOT = Path(__file__).resolve().parents[1]
OBJECTS = [
    *(ROOT / "assets/models" / f"tank_agent_{number:02d}_{part}.obj"
      for number in range(1, 11) for part in ("body", "turret")),
    *(ROOT / "assets/maps" / f"{name}.obj"
      for name in ("open_triangle", "central_fortress", "zigzag_lanes", "crossroads", "pinwheel")),
    ROOT / "assets/models/bullet.obj",
    ROOT / "assets/models/fence_panel.obj",
]


@pytest.mark.parametrize("path", OBJECTS, ids=lambda path: path.stem)
def test_ursina_can_import_asset_with_vertex_colors(path: Path) -> None:
    mesh = obj_to_ursinamesh(folder=path.parent, name=path.stem, return_mesh=True)
    assert len(mesh.vertices) > 0
    assert len(mesh.colors) == len(mesh.vertices)


@pytest.mark.parametrize("path", sorted((ROOT / "assets/maps").glob("*.obj")), ids=lambda path: path.stem)
def test_map_mesh_contains_only_floor_and_fence_colors(path: Path) -> None:
    mesh = obj_to_ursinamesh(folder=path.parent, name=path.stem, return_mesh=True)
    assert set(mesh.colors) == {
        (0.21, 0.31, 0.25, 1),
        (0.47, 0.53, 0.51, 1),
        (0.22, 0.27, 0.28, 1),
    }
