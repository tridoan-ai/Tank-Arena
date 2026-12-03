import os
from pathlib import Path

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
