"""Refresh the review while a separate worker renders finalized episodes."""

import argparse
import subprocess
import sys
import time
import traceback
from pathlib import Path

import media
import review


def render_ready(root):
    campaign = media.read(root / "campaign.json")
    for job in campaign["jobs"]:
        for marker in sorted((root / "jobs" / job["name"]).glob("*/steps/*/verifier/episode.json")):
            step = marker.parent.parent
            destination = root / "review" / f"t{job['task_id']:02d}-{job['agent']}-{step.name}"
            if any((destination / name).exists() for name in ("media-check.json", "render-error.json")):
                continue
            artifacts = media.read(marker.with_name("artifacts.json"), {})
            if not artifacts.get("recording", {}).get("complete"):
                continue
            try:
                review.render(root, campaign, job, step, media.read(marker))
            except Exception:
                # Keep failed evidence for diagnosis; never retry a model episode.
                review.write(destination / "render-error.json", {"error": traceback.format_exc()})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("campaign", type=Path)
    parser.add_argument("--render-worker", action="store_true")
    args = parser.parse_args()
    root = args.campaign.resolve()
    if args.render_worker:
        render_ready(root)
        return
    process = None
    while True:
        try:
            data = review.build(root)
            if data["complete"]:
                review.write(root / "review-complete.json", {"updated_at": data["updated_at"], "episodes": 18})
                return
            if process is None or process.poll() is not None:
                with (root / "logs/render.log").open("ab") as log:
                    process = subprocess.Popen([sys.executable, __file__, str(root), "--render-worker"],
                                               stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT)
        except Exception:
            with (root / "logs/review-errors.log").open("a") as log:
                log.write(traceback.format_exc() + "\n")
        time.sleep(20)


if __name__ == "__main__":
    main()
