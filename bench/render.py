"""Record the replay page to an MP4 by stepping Chrome through it frame by frame."""

from __future__ import annotations

import json
import os
import re
import subprocess
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import imageio_ffmpeg
from playwright.sync_api import Page, sync_playwright

VIEWER = Path(__file__).with_name("viewer.html")
SIZE = {"width": 1920, "height": 1080}


def label(spec: str) -> str:
    """A display name: "claude:claude-haiku-5-5" -> "Claude Haiku 5.5"."""
    provider, _, rest = spec.partition(":")
    model, _, effort = rest.partition("@")
    if provider == "baseline":
        return {"rule28": "Rule of 28", "random": "Random player"}.get(model, model)
    if model.startswith("gpt-"):
        name = "GPT-" + " ".join(w.capitalize() for w in model[4:].split("-"))
    else:
        name = re.sub(r"(?<=\d)-(?=\d)", ".", model)
        name = " ".join(w.capitalize() for w in name.split("-"))
    return f"{name} ({effort})" if effort else name


def match_data(run: Path) -> dict:
    data = json.loads((run / "analysis.json").read_text())
    for p in data["players"]:
        p["label"] = label(p["name"])
    return data


def _open(pw, data: dict) -> tuple[Page, float]:
    page = pw.chromium.launch(channel="chrome").new_page(viewport=SIZE)
    page.goto(VIEWER.as_uri())
    return page, page.evaluate("m => load(m)", data)


def still(run: Path, seconds: float, out: Path) -> Path:
    """One frame as a PNG; negative seconds count from the end."""
    with sync_playwright() as pw:
        page, total = _open(pw, match_data(run))
        page.evaluate("t => draw(t)", seconds if seconds >= 0 else total + seconds)
        page.screenshot(path=out)
    return out


def _segment(job: tuple[dict, int, int, int, Path]) -> Path:
    data, first, last, fps, out = job
    cmd = [imageio_ffmpeg.get_ffmpeg_exe(), "-y", "-loglevel", "error", "-f", "image2pipe", "-c:v", "mjpeg"]
    cmd += ["-framerate", str(fps), "-i", "-", "-c:v", "libx264", "-preset", "medium", "-crf", "18"]
    # Screenshots are full-range; convert to the limited-range BT.709 that video sites expect.
    cmd += ["-vf", "scale=in_range=pc:out_range=tv:out_color_matrix=bt709,format=yuv420p", "-color_range", "tv"]
    cmd += ["-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709", "-threads", "2", str(out)]
    with sync_playwright() as pw:
        page, _ = _open(pw, data)
        enc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
        frame = b""
        for i in range(first, last):
            if page.evaluate("t => draw(t)", i / fps) or not frame:
                frame = page.screenshot(type="jpeg", quality=95)
            enc.stdin.write(frame)
        enc.stdin.close()
        if enc.wait() != 0:
            raise RuntimeError(f"ffmpeg failed on {out.name}")
    return out


def render(run: Path, fps: int = 30, workers: int | None = None) -> Path:
    data = match_data(run)
    with sync_playwright() as pw:
        _, total = _open(pw, data)
    frames = int(total * fps)
    workers = workers or min(12, max(1, (os.cpu_count() or 2) // 2))
    parts = run / "segments"
    parts.mkdir(exist_ok=True)
    cuts = [frames * i // workers for i in range(workers + 1)]
    jobs = [(data, a, b, fps, parts / f"{i:02d}.mp4") for i, (a, b) in enumerate(zip(cuts, cuts[1:]))]
    with ProcessPoolExecutor(workers) as pool:
        files = list(pool.map(_segment, jobs))
    listing = parts / "list.txt"
    listing.write_text("".join(f"file '{f.name}'\n" for f in files))
    out = run / "video.mp4"
    cmd = [imageio_ffmpeg.get_ffmpeg_exe(), "-y", "-loglevel", "error", "-f", "concat", "-i", str(listing)]
    subprocess.run([*cmd, "-c", "copy", "-movflags", "+faststart", str(out)], check=True)
    for f in [*files, listing]:
        f.unlink()
    parts.rmdir()
    return out
