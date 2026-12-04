# Commands and controls

Run commands from the repository root after completing the [README quickstart](../README.md#quickstart).

## Play and inspect

```bash
# Five simulated agents in a game window; no API key needed
.venv/bin/tank-arena --mode fake

# Control one tank against four simulated agents
.venv/bin/tank-arena --mode human

# Five OpenRouter models from config.yaml
.venv/bin/tank-arena --mode live
```

Window controls: `P` pauses, `R` restarts, `1`–`5` selects a map, and `Esc` exits. In human mode, arrow keys move, `I/J/K/L` aim, and `Space` fires.

## Headless matches and benchmarks

```bash
# Run a reproducible fake-agent match without a window
.venv/bin/tank-arena --headless --mode fake --map central_fortress --seed 12

# Compare models across five maps or a full 50-match spawn rotation
.venv/bin/tank-arena --headless --mode live --benchmark quick
.venv/bin/tank-arena --headless --mode live --benchmark full
```

Use `--duration 30` to set a 30-second match limit and `--fake-delay 0.5` to simulate slower responses. `--seed` fixes spawn positions for repeatable investigations. Live runs need `OPENROUTER_API_KEY`; models and timeouts are configured in [`config.yaml`](../config.yaml).

## Replay and export

Every match writes a JSONL trace under `results/`. Replace `your-match.jsonl` with an actual filename:

```bash
.venv/bin/tank-arena --replay results/your-match.jsonl
.venv/bin/tank-arena --replay results/your-match.jsonl --export-video results/replay.mp4
```

Video export requires `ffmpeg`; `--fps 24` changes the output frame rate from the default 30. In the replay window, `P` pauses, `R` restarts the replay, and `Esc` exits.

## Tests

```bash
.venv/bin/python -m pytest -q
```
