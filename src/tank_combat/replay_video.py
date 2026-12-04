from __future__ import annotations

import math
from pathlib import Path
import shutil
import subprocess
import tempfile

from .replay import ReplayPlayer


def run_replay_window(player: ReplayPlayer, trace_path: Path, config, maps_dir: Path, manifest_path: Path) -> None:
    from ursina import Entity, Ursina, application, time as ursina_time

    from .view import GameView

    app = Ursina(fullscreen=False, development_mode=False, editor_ui_enabled=False)

    class Runtime(Entity):
        def __init__(self) -> None:
            super().__init__()
            self.player = player
            self.view = GameView(manifest_path, player.map_id, player.visuals, player.model_names)
            self.view.help.setText("P pause   R replay   Esc quit")
            self.elapsed_s = 0.0
            self.paused = False

        def update(self) -> None:
            frame_events = []
            if not self.paused:
                self.elapsed_s += ursina_time.dt
                frame_events = self.player.advance_to(min(self.elapsed_s, self.player.duration_s))
            summary = self.player.summary if self.player.complete else None
            self.view.render(self.player.simulation.snapshot(), self.player.status(), summary,
                             events=frame_events, presentation_s=self.elapsed_s)

        def input(self, key: str) -> None:
            if key == "p":
                self.paused = not self.paused
            elif key == "r":
                self.view.destroy()
                self.player = ReplayPlayer.from_path(trace_path, config, maps_dir)
                self.view = GameView(manifest_path, self.player.map_id, self.player.visuals, self.player.model_names)
                self.view.help.setText("P pause   R replay   Esc quit")
                self.elapsed_s = 0.0
                self.paused = False
            elif key == "escape":
                application.quit()

    runtime = Runtime()
    try:
        app.run()
    finally:
        runtime.view.destroy()


def export_replay_video(player: ReplayPlayer, output: Path, fps: int, manifest_path: Path) -> None:
    if fps <= 0:
        raise ValueError("fps must be positive")
    if shutil.which("ffmpeg") is None:
        raise RuntimeError("FFmpeg is required for --export-video")
    from panda3d.core import Filename
    from ursina import Ursina

    from .view import GameView

    output.parent.mkdir(parents=True, exist_ok=True)
    app = Ursina(fullscreen=False, size=(1280, 720), window_type="offscreen", development_mode=False, editor_ui_enabled=False)
    view = GameView(manifest_path, player.map_id, player.visuals, player.model_names)
    view.help.setText("TRACE REPLAY")
    command = [
        "ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
        "-f", "image2pipe", "-framerate", str(fps), "-vcodec", "png", "-i", "-",
        "-c:v", "libx264", "-pix_fmt", "yuv420p", str(output),
    ]
    process = subprocess.Popen(command, stdin=subprocess.PIPE, stderr=subprocess.PIPE)
    try:
        with tempfile.TemporaryDirectory() as temporary_dir:
            frame_path = Path(temporary_dir) / "frame.png"
            frame_name = Filename.fromOsSpecific(str(frame_path))
            frame_count = math.ceil(player.duration_s * fps) + 1
            for frame in range(frame_count + 2 * fps):
                frame_events = player.advance_to(min(frame / fps, player.duration_s))
                summary = player.summary if player.complete else None
                view.render(player.simulation.snapshot(), player.status(), summary,
                            events=frame_events, presentation_s=frame / fps)
                app.taskMgr.step()
                if not app.win.saveScreenshot(frame_name):
                    raise RuntimeError("Could not capture replay frame")
                assert process.stdin is not None
                process.stdin.write(frame_path.read_bytes())
        assert process.stdin is not None
        process.stdin.close()
        assert process.stderr is not None
        error = process.stderr.read().decode("utf-8", errors="replace")
        if process.wait() != 0:
            raise RuntimeError(f"FFmpeg failed: {error.strip()}")
    except Exception:
        process.kill()
        process.wait()
        output.unlink(missing_ok=True)
        raise
    finally:
        view.destroy()
        app.destroy()
