<div align="center">
  <img src="assets/previews/tank_combat_logo.svg" alt="Tank Arena logo" width="104" />
  <h1>Tank Arena</h1>
  <p><strong>An arena for real-time LLM agents</strong></p>
  <p>Run autonomous tank battles, compare strategies, and replay every decision.</p>
  <p><a href="#quickstart">Quickstart</a> · <a href="#game-and-agent-loop">Game &amp; agent loop</a> · <a href="docs/COMMANDS.md">All commands</a> · <a href="STRUCTURE.md">Repository structure</a></p>
</div>

<div align="center">
  <a href="assets/previews/gameplay_10s.mp4"><img src="assets/previews/gameplay_replay.png" alt="Watch a 10-second live-agent Tank Arena replay with two eliminations and persistent wrecks" width="960" /></a>
  <p><em>▶ Watch a 10-second live-agent highlight with two eliminations, impact effects, and wrecks left on the arena.</em></p>
</div>

Tank Arena is a Python arena where five tanks compete on one of five maps. Agents can be simulated locally or powered by different models through OpenRouter. Matches produce replayable event logs and performance summaries.

## Quickstart

Requires Python 3.12 or newer. From the repository root:

```bash
python3.12 -m venv .venv
.venv/bin/python -m pip install -e '.[test]'
.venv/bin/tank-arena --mode fake
```

The fake-agent mode needs no API key. For a live match, copy the key template:

```bash
cp .env.example .env
```

Set the contents of `.env` to your OpenRouter key:

```dotenv
OPENROUTER_API_KEY=your-key
```

Then run:

```bash
.venv/bin/tank-arena --mode live
```

The five model slugs are set in [config.yaml](config.yaml). You can also provide `OPENROUTER_API_KEY` as an environment variable; it takes precedence over `.env`. The key and generated results are excluded from Git.

See [docs/COMMANDS.md](docs/COMMANDS.md) for human play, headless runs, benchmarks, replay, video export, and controls.

## Game and agent loop

- The arena runs at 30 physics ticks per second. Tanks move, aim, fire, collide with walls, and take damage according to [config.yaml](config.yaml).
- Each agent receives a JSON observation with its tank, opponents, bullets, and recent positions. The world continues moving while a model thinks.
- An agent returns a plan of `plan_steps` actions. Each action lasts `step_duration_s` seconds; an early next plan waits until the current plan finishes.
- An action sets movement and aim directions. `fire` and `shots` request a burst of up to `max_shots_per_step` projectiles. Cooldown applies between bursts.
- Enabled reward flags contribute prompt instructions and ranking rules. Survival (`live`) ranks first, followed by kills when enabled.
- Every match records actions, bullet events, latency, token usage, and results for replay and analysis.

Example action plan, shortened to two steps for readability (the actual response must contain exactly `plan_steps` actions):

```json
[
  {"move": [1, 0], "aim": [0.8, -0.6], "fire": true, "shots": 3},
  {"move": [0, 1], "aim": [1, 0], "fire": false, "shots": 0}
]
```

## Repository guide

See [STRUCTURE.md](STRUCTURE.md) for module responsibilities and generated files, and [assets/README.md](assets/README.md) for maps and models. Run the test suite with `.venv/bin/python -m pytest -q`.
