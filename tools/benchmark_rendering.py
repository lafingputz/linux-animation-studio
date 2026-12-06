"""Repeatable, non-destructive Qt rendering baseline for LAS v0.42.

Run on each target OS from the repository root with its virtual environment:
    python tools/benchmark_rendering.py > rendering_baseline.txt 2>&1

Optional heavier scene:
    python tools/benchmark_rendering.py --large
No project files are opened or changed. Timing is wall-clock and machine-specific.
"""
import argparse
import json
import os
import platform
import statistics
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

# The benchmark is entirely offscreen, including on headless CI runners.
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QPointF
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import QApplication
from main import APP_VERSION, Canvas, Layer, transparent_image
import uuid


def timed(operation, repetitions=5):
    measurements = []
    for _ in range(repetitions):
        start = time.perf_counter_ns()
        operation()
        measurements.append((time.perf_counter_ns() - start) / 1_000_000)
    return round(statistics.median(measurements), 3)


def prepare_scene(width, height, layers, frames):
    canvas = Canvas()
    canvas.reset_document(width, height)
    rows = []
    track_ids = [uuid.uuid4().hex for _ in range(layers)]
    for frame in range(frames):
        tracks = []
        for layer_index in range(layers):
            image = transparent_image(width, height)
            painter = QPainter(image)
            painter.setPen(QColor.fromHsv((frame * 17 + layer_index * 63) % 360, 230, 200))
            for n in range(15):
                x = (n * 71 + frame * 13 + layer_index * 101) % width
                y = (n * 49 + frame * 19 + layer_index * 53) % height
                painter.drawLine(x, y, min(width - 1, x + 110), min(height - 1, y + 80))
            painter.end()
            tracks.append(Layer(track_ids[layer_index], f"Layer {layer_index + 1}",
                                image, True, 100, "animated"))
        rows.append(tracks)
    canvas.frames = rows
    canvas.layers = rows[0]
    canvas.active_id = rows[0][-1].id
    canvas.frame_index = 0
    return canvas


def run(width, height, layers, frames):
    canvas = prepare_scene(width, height, layers, frames)
    samples = {}
    samples["composite_ms"] = timed(lambda: canvas.composite(), 7)
    samples["frame_render_ms"] = timed(lambda: canvas.render_frame(0), 7)
    canvas._thumbnail_cache.clear()
    canvas._thumbnail_hits = canvas._thumbnail_misses = 0
    samples["thumbnail_cold_ms"] = timed(lambda: canvas.frame_thumbnail(0), 1)
    samples["thumbnail_warm_ms"] = timed(lambda: canvas.frame_thumbnail(0), 20)
    samples["thumbnail_sequence_ms"] = timed(
        lambda: [canvas.frame_thumbnail(i) for i in range(frames)], 3)
    samples["thumbnail_cache"] = canvas.thumbnail_cache_stats()
    # Isolate real painting calls from Qt event delivery and stylus hardware.
    canvas.tool = "brush"
    canvas._begin_stroke("mouse")
    times = []
    try:
        for index in range(80):
            started = time.perf_counter_ns()
            canvas.stroke(QPointF(40 + index * 3, 60 + index * 2), 1.0, False)
            times.append((time.perf_counter_ns() - started) / 1_000_000)
    finally:
        canvas._end_stroke()
    samples["stroke_sample_median_ms"] = round(statistics.median(times), 3)
    samples["stroke_sample_p95_ms"] = round(sorted(times)[int(len(times) * .95) - 1], 3)
    return samples


def main():
    p = argparse.ArgumentParser(description="Measure Qt drawing and frame paths without editing user projects")
    p.add_argument("--large", action="store_true", help="Use a more demanding 1920x1080 scene")
    args = p.parse_args()
    app = QApplication.instance() or QApplication(sys.argv[:1])
    width, height, layers, frames = (1920, 1080, 4, 12) if args.large else (1200, 800, 3, 12)
    results = {
        "benchmark": "LAS v0.42 rendering baseline 1",
        "app_version": APP_VERSION,
        "platform": sys.platform,
        "os": platform.platform(),
        "python": platform.python_version(),
        "scene": {"width": width, "height": height, "layers": layers, "frames": frames},
        "measurements": run(width, height, layers, frames),
        "notes": "Synthetic scene; timings exclude actual on-screen refresh and real stylus events. Compare relative values on the same machine."
    }
    print(json.dumps(results, indent=2))


if __name__ == "__main__":
    main()
