# Repository structure

This document identifies the source of truth for game rules, agents, rendering, and generated output.

## Top level

| Path | Role |
| --- | --- |
| [`config.yaml`](config.yaml) | Physics, timing, agent models, plan size, burst limit, and reward or requirement flags. |
| [`src/tank_combat/`](src/tank_combat/) | Game implementation. |
| [`assets/`](assets/) | Tracked map definitions, source meshes, materials, manifest, and previews. |
| [`tests/`](tests/) | Automated checks for physics, protocol, agents, replay, and rendering helpers. |
| [`docs/COMMANDS.md`](docs/COMMANDS.md) | Run modes, controls, benchmarks, replay, and export commands. |
| `results/` | Generated JSONL match traces and videos; ignored by Git. |
| `models_compressed/` | Generated Ursina `.bam` cache; ignored by Git. |

## Source modules

| Module | Responsibility |
| --- | --- |
| [`main.py`](src/tank_combat/main.py) | CLI, match setup, window loop, human controls, and headless runs. |
| [`config.py`](src/tank_combat/config.py) | Parse and validate YAML configuration. |
| [`models.py`](src/tank_combat/models.py) | Shared state and action data types. |
| [`maps.py`](src/tank_combat/maps.py) | Load arena geometry and choose spawn positions. |
| [`simulation.py`](src/tank_combat/simulation.py) | Physics, movement, burst firing, collisions, damage, and match completion. |
| [`protocol.py`](src/tank_combat/protocol.py) | Build agent prompts and observations; validate action plans. |
| [`agents.py`](src/tank_combat/agents.py) | Fake agents and OpenRouter requests. |
| [`match.py`](src/tank_combat/match.py) | Concurrent agent requests, plan scheduling, and event recording. |
| [`results.py`](src/tank_combat/results.py) | JSONL trace writing, match summaries, ranking, and simulation replay. |
| [`replay.py`](src/tank_combat/replay.py) | Advance a recorded match by trace time. |
| [`replay_video.py`](src/tank_combat/replay_video.py) | Replay window and MP4 export. |
| [`view.py`](src/tank_combat/view.py) | Ursina scene, tank and projectile entities, HUD, and results screen. |

## Data flow

1. `main.py` loads `config.yaml` and a map definition, creates a `Simulation`, and starts a `MatchController`.
2. `protocol.py` builds an observation. An agent in `agents.py` returns a JSON plan.
3. `match.py` validates the plan and applies each action at its scheduled step. `simulation.py` advances physics independently of API latency.
4. `view.py` renders snapshots. `results.py` records the same match as JSONL for replay, ranking, and benchmarks.

## Source assets and generated caches

The tracked `assets/maps/*.json` files define collision and spawn geometry. Tracked `assets/maps/*.obj`, `assets/models/*.obj`, and their MTL files define visuals. Ursina imports those source assets and creates `.bam` files in `models_compressed/` when needed. A fresh clone can run without that directory; keeping the cache out of Git avoids generated-file churn. The README thumbnail and its linked 10-second video are tracked at [`assets/previews/gameplay_replay.png`](assets/previews/gameplay_replay.png) and [`assets/previews/gameplay_10s.mp4`](assets/previews/gameplay_10s.mp4).
