from __future__ import annotations

import argparse
from dataclasses import asdict, replace
from datetime import datetime
import json
import os
from pathlib import Path
import random
import secrets
import time as wall_time

from .agents import FakeAgent, OpenRouterAgent
from .config import load_config
from .maps import choose_spawns, load_map
from .match import MatchController
from .models import Action, GameConfig, Vec2
from .protocol import build_system_prompt
from .results import MatchSummary, ResultRecorder, build_schedule, summarize_match
from .replay import ReplayPlayer
from .replay_video import export_replay_video, run_replay_window
from .simulation import Simulation


ROOT = Path(__file__).resolve().parents[2]
ASSETS = ROOT / "assets"


def _load_openrouter_key(env_path: Path) -> None:
    if os.environ.get("OPENROUTER_API_KEY") or not env_path.exists():
        return
    for line in env_path.read_text(encoding="utf-8").splitlines():
        name, separator, value = line.strip().partition("=")
        if separator and name.strip() == "OPENROUTER_API_KEY":
            value = value.strip()
            if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
                value = value[1:-1]
            if value:
                os.environ.setdefault("OPENROUTER_API_KEY", value)
            return


def _map_ids() -> list[str]:
    manifest = json.loads((ASSETS / "manifest.json").read_text(encoding="utf-8"))
    return [entry["id"] for entry in manifest["maps"]]


def _create_session(
    config: GameConfig,
    map_id: str,
    seed: int | None,
    mode: str,
    results_dir: Path,
    fake_delay_s: float,
    assignments: dict[str, str] | None = None,
) -> tuple[Simulation, MatchController, ResultRecorder, dict[str, str], Path]:
    if seed is None:
        seed = secrets.randbits(32)
    arena = load_map(ASSETS / "maps" / f"{map_id}.json")
    zone_positions = choose_spawns(arena, seed)
    if assignments is None:
        zones = random.Random(seed).sample(tuple(zone_positions), len(config.agents))
        assignments = {agent.id: zone for agent, zone in zip(config.agents, zones)}
    spawns = {agent.id: zone_positions[assignments[agent.id]] for agent in config.agents}
    visuals = {agent.id: agent.visual_id for agent in config.agents}
    simulation = Simulation(config, arena, spawns)
    if mode == "live":
        _load_openrouter_key(ROOT / ".env")
        missing = [agent.id for agent in config.agents if not agent.model]
        if missing:
            raise ValueError("Set OpenRouter model slugs in config.yaml for: " + ", ".join(missing))
        agents = {agent.id: OpenRouterAgent(agent.id, agent.model or "", config.request_timeout_s, config.plan_steps) for agent in config.agents}
    else:
        agents = {
            agent.id: FakeAgent(agent.id, fake_delay_s + index * 0.005, config.plan_steps)
            for index, agent in enumerate(config.agents)
            if mode != "human" or index != 0
        }
    results_dir.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    log_path = results_dir / f"{timestamp}-{map_id}-seed{seed}.jsonl"
    recorder = ResultRecorder(log_path)
    recorder.record_event({
        "kind": "start", "map_id": map_id, "seed": seed,
        "assignments": assignments,
        "spawns": {agent_id: position.as_list() for agent_id, position in spawns.items()},
        "agents": [{"id": agent.id, "model": agent.model, "visual_id": agent.visual_id} for agent in config.agents],
        "config": asdict(config),
    })
    match = MatchController(simulation, agents, build_system_prompt(config, arena), recorder)
    match.start()
    return simulation, match, recorder, visuals, log_path


def run_headless(
    config: GameConfig,
    map_id: str,
    seed: int | None,
    duration_s: float | None,
    mode: str,
    results_dir: Path,
    fake_delay_s: float = 0.15,
    assignments: dict[str, str] | None = None,
) -> tuple[MatchSummary, Path]:
    if mode == "human":
        raise ValueError("human mode requires the window")
    if duration_s is not None:
        config = replace(config, match_duration_s=duration_s)
    simulation, match, recorder, _, log_path = _create_session(config, map_id, seed, mode, results_dir, fake_delay_s, assignments)
    step_s = 1 / config.physics_hz
    next_tick = wall_time.monotonic()
    try:
        while not simulation.finished:
            match.update(step_s)
            next_tick += step_s
            remaining = next_tick - wall_time.monotonic()
            if remaining > 0:
                wall_time.sleep(remaining)
    finally:
        match.close()
        recorder.close()
    return summarize_match(ResultRecorder.read(log_path)), log_path


def run_window(config: GameConfig, map_id: str, seed: int | None, duration_s: float | None, mode: str, results_dir: Path, fake_delay_s: float) -> None:
    from ursina import Entity, Ursina, application, held_keys, time as ursina_time

    from .view import GameView

    if duration_s is not None:
        config = replace(config, match_duration_s=duration_s)
    app = Ursina(fullscreen=False, development_mode=False, editor_ui_enabled=False)
    map_ids = _map_ids()

    class Runtime(Entity):
        def __init__(self) -> None:
            super().__init__()
            self.map_id = map_id
            self.seed = seed
            self.paused = False
            self.accumulator = 0.0
            self.fire_queued = False
            self.last_human_aim = Vec2(1, 0)
            self.simulation: Simulation
            self.match: MatchController
            self.recorder: ResultRecorder
            self.view: GameView
            self.final_summary: MatchSummary | None = None
            self.restart()

        def restart(self) -> None:
            if hasattr(self, "match"):
                self.match.close()
                self.recorder.close()
                self.view.destroy()
            self.simulation, self.match, self.recorder, visuals, _ = _create_session(
                config, self.map_id, self.seed, mode, results_dir, fake_delay_s
            )
            model_names = {
                agent.id: agent.model or ("HUMAN" if mode == "human" and index == 0 else "FAKE")
                for index, agent in enumerate(config.agents)
            }
            self.view = GameView(ASSETS / "manifest.json", self.map_id, visuals, model_names)
            self.accumulator = 0.0
            self.presentation_s = 0.0
            self.paused = False
            self.final_summary = None

        def _human_action(self) -> None:
            tank_id = config.agents[0].id
            move = Vec2(float(held_keys["right arrow"] - held_keys["left arrow"]), float(held_keys["down arrow"] - held_keys["up arrow"]))
            aim = Vec2(float(held_keys["l"] - held_keys["j"]), float(held_keys["k"] - held_keys["i"]))
            if aim.length():
                self.last_human_aim = aim
            action = Action(move, self.last_human_aim, self.fire_queued)
            self.fire_queued = False
            result = self.simulation.apply_action(tank_id, action, self.simulation.t_ms)
            self.recorder.record_event({
                "kind": "action", "agent_id": tank_id, "t_ms": self.simulation.t_ms,
                "move": move.as_list(), "aim": self.last_human_aim.as_list(), "fire": action.fire,
                "shots": int(action.fire),
            })

        def update(self) -> None:
            frame_events = []
            if not self.paused:
                was_finished = self.simulation.finished
                self.accumulator += ursina_time.dt
                step_s = 1 / config.physics_hz
                while self.accumulator >= step_s and not self.simulation.finished:
                    if mode == "human":
                        self._human_action()
                    frame_events.extend(self.match.update(step_s))
                    self.accumulator -= step_s
                if was_finished:
                    self.presentation_s += ursina_time.dt
                else:
                    self.presentation_s = self.simulation.t_ms / 1000
                if self.simulation.finished:
                    self.match.update(0)
                    if self.final_summary is None:
                        self.final_summary = summarize_match(ResultRecorder.read(self.recorder.path))
            self.view.render(self.simulation.snapshot(), self.match.status(), self.final_summary,
                             events=frame_events, presentation_s=self.presentation_s)

        def input(self, key: str) -> None:
            if key == "p":
                self.paused = not self.paused
            elif key == "r":
                self.restart()
            elif key in "12345" and len(key) == 1:
                self.map_id = map_ids[int(key) - 1]
                self.restart()
            elif key == "space" and mode == "human":
                self.fire_queued = True
            elif key == "escape":
                application.quit()

        def shutdown(self) -> None:
            self.match.close()
            self.recorder.close()
            self.view.destroy()

    runtime = Runtime()
    try:
        app.run()
    finally:
        runtime.shutdown()


def main() -> None:
    parser = argparse.ArgumentParser(description="Tank Arena — real-time LLM agent battles")
    parser.add_argument("--config", type=Path, default=ROOT / "config.yaml")
    parser.add_argument("--mode", choices=("fake", "live", "human"), default="fake")
    parser.add_argument("--map", choices=_map_ids(), default="open_triangle")
    parser.add_argument("--seed", type=int, help="Fix spawn positions for a reproducible match (random by default)")
    parser.add_argument("--duration", type=float, help="Override maximum match duration in seconds")
    parser.add_argument("--fake-delay", type=float, default=0.15)
    parser.add_argument("--headless", action="store_true")
    parser.add_argument("--benchmark", choices=("quick", "full"))
    parser.add_argument("--results-dir", type=Path, default=ROOT / "results")
    parser.add_argument("--replay", type=Path, help="Play a recorded JSONL trace without calling agents")
    parser.add_argument("--export-video", type=Path, help="Write replay to MP4 with FFmpeg")
    parser.add_argument("--fps", type=int, default=30, help="Exported video frame rate (default: 30)")
    args = parser.parse_args()
    config = load_config(args.config)
    if args.export_video and not args.replay:
        parser.error("--export-video requires --replay")
    if args.fps <= 0:
        parser.error("--fps must be positive")
    if args.replay:
        if args.headless or args.benchmark:
            parser.error("--replay cannot be combined with --headless or --benchmark")
        player = ReplayPlayer.from_path(args.replay, config, ASSETS / "maps")
        if args.export_video:
            export_replay_video(player, args.export_video, args.fps, ASSETS / "manifest.json")
            print(f"Video: {args.export_video}")
        else:
            run_replay_window(player, args.replay, config, ASSETS / "maps", ASSETS / "manifest.json")
        return
    if args.benchmark and not args.headless:
        parser.error("--benchmark requires --headless")
    if args.headless:
        if args.benchmark:
            benchmark_seed = args.seed if args.seed is not None else secrets.randbits(32)
            schedule = build_schedule(_map_ids(), config.agents, benchmark_seed, args.benchmark == "full")
            for index, spec in enumerate(schedule, start=1):
                summary, path = run_headless(config, spec.map_id, spec.seed, args.duration, args.mode, args.results_dir, args.fake_delay, spec.assignments)
                print(json.dumps({"match": index, "of": len(schedule), "map": spec.map_id, "log": str(path), "summary": asdict(summary)}))
        else:
            summary, path = run_headless(config, args.map, args.seed, args.duration, args.mode, args.results_dir, args.fake_delay)
            print(json.dumps({"log": str(path), "summary": asdict(summary)}))
    else:
        run_window(config, args.map, args.seed, args.duration, args.mode, args.results_dir, args.fake_delay)


if __name__ == "__main__":
    main()
