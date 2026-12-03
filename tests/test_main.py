import os
from pathlib import Path
import sys

import tank_combat.main as main_module
from tank_combat.config import load_config
from tank_combat.main import _load_openrouter_key, run_headless
from tank_combat.results import ResultRecorder


ROOT = Path(__file__).resolve().parents[1]


def test_five_fake_agents_complete_headless_match_with_replayable_log(tmp_path: Path) -> None:
    config = load_config(ROOT / "config.yaml")
    summary, log_path = run_headless(
        config=config,
        map_id="open_triangle",
        seed=3,
        duration_s=0.3,
        mode="fake",
        results_dir=tmp_path,
        fake_delay_s=0.01,
    )
    events = ResultRecorder.read(log_path)
    assert events[0]["kind"] == "start"
    assert len(events[0]["spawns"]) == 5
    assert events[0]["config"]["tank_speed"] == config.tank_speed
    assert any(event["kind"] == "reply" for event in events)
    assert any(event["kind"] == "finish" for event in events)
    assert summary.duration_ms >= 300


def test_live_key_loads_from_env_file_without_overriding_environment(tmp_path: Path, monkeypatch) -> None:
    env_path = tmp_path / ".env"
    env_path.write_text("OPENROUTER_API_KEY='from-file'\n")
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    _load_openrouter_key(env_path)
    assert os.environ["OPENROUTER_API_KEY"] == "from-file"
    monkeypatch.setenv("OPENROUTER_API_KEY", "from-shell")
    _load_openrouter_key(env_path)
    assert os.environ["OPENROUTER_API_KEY"] == "from-shell"


def test_new_match_randomizes_spawn_zones_and_positions_and_logs_seed(tmp_path: Path, monkeypatch) -> None:
    config = load_config(ROOT / "config.yaml")
    seeds = iter((1, 2))
    monkeypatch.setattr("secrets.randbits", lambda bits: next(seeds))
    starts = []
    for _ in range(2):
        _, path = run_headless(config, "open_triangle", None, 0.01, "fake", tmp_path, fake_delay_s=0.001)
        starts.append(ResultRecorder.read(path)[0])
    assert [start["seed"] for start in starts] == [1, 2]
    assert starts[0]["assignments"] != starts[1]["assignments"]
    assert starts[0]["spawns"] != starts[1]["spawns"]
    assert all(len(set(start["assignments"].values())) == 5 for start in starts)


def test_explicit_seed_replays_same_spawn_layout(tmp_path: Path) -> None:
    config = load_config(ROOT / "config.yaml")
    starts = []
    for _ in range(2):
        _, path = run_headless(config, "open_triangle", 7, 0.01, "fake", tmp_path, fake_delay_s=0.001)
        starts.append(ResultRecorder.read(path)[0])
    assert starts[0]["seed"] == starts[1]["seed"] == 7
    assert starts[0]["assignments"] == starts[1]["assignments"]
    assert starts[0]["spawns"] == starts[1]["spawns"]


def test_cli_uses_random_seed_by_default(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr("secrets.randbits", lambda bits: 12345)
    monkeypatch.setattr(sys, "argv", ["tank-combat", "--headless", "--mode", "fake", "--duration", "0.01", "--results-dir", str(tmp_path)])
    main_module.main()
    path = next(tmp_path.glob("*.jsonl"))
    assert ResultRecorder.read(path)[0]["seed"] == 12345


def test_cli_routes_replay_to_video_export(tmp_path: Path, monkeypatch) -> None:
    trace = tmp_path / "match.jsonl"
    video = tmp_path / "match.mp4"
    calls = []
    monkeypatch.setattr(main_module, "export_replay_video", lambda player, output, fps, manifest: calls.append((player, output, fps, manifest)), raising=False)
    monkeypatch.setattr(main_module, "ReplayPlayer", type("Player", (), {"from_path": staticmethod(lambda *args: "player")}), raising=False)
    monkeypatch.setattr(sys, "argv", ["tank-combat", "--replay", str(trace), "--export-video", str(video), "--fps", "24"])
    main_module.main()
    assert calls == [("player", video, 24, ROOT / "assets/manifest.json")]
