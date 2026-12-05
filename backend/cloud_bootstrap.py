"""Ephemeral cloud demo bootstrapper for Hackathon Judge Preview deployments.

Fetches official LoL feeds directly from Cloud9's starter repo into /tmp during
container build, runs the streaming ETL + chronological ML training, and deletes
all raw .zst / meta files immediately afterwards so zero raw GRID files remain
in the container image or repository.
"""
from __future__ import annotations

import concurrent.futures
import csv
import json
import pathlib
import shutil
import tempfile
import time
import urllib.request

from backend.etl import DERIVED_DIR, run_etl
from backend.ml_model import train_and_evaluate

BASE_URL = "https://raw.githubusercontent.com/cloud9esports/stl-hackathon-2026-grid-starter/main/"


def _fetch_file(args: tuple[str, pathlib.Path]) -> tuple[str, bool]:
    rel, dst = args
    dst.parent.mkdir(parents=True, exist_ok=True)
    for attempt in range(3):
        try:
            req = urllib.request.Request(BASE_URL + rel, headers={"User-Agent": "fearless-lens-cloud-build"})
            with urllib.request.urlopen(req, timeout=30) as r:
                dst.write_bytes(r.read())
            return (rel, True)
        except Exception:
            time.sleep(0.7 * (attempt + 1))
    return (rel, False)


def build_ephemeral_demo(workers: int = 2) -> None:
    tmp_dir = pathlib.Path(tempfile.mkdtemp(prefix="fl_grid_"))
    t0 = time.time()
    try:
        meta_files = [
            "lol/series.csv",
            "meta/games.csv",
            "meta/teams.csv",
            "meta/players.csv",
            "meta/rosters.csv",
            "meta/characters.csv",
            "meta/tournaments.csv",
        ]
        print("[CLOUD-BUILD] Downloading LoL metadata tables...", flush=True)
        for rel in meta_files:
            ok = _fetch_file((rel, tmp_dir / rel))[1]
            if not ok:
                raise RuntimeError(f"Failed to download {rel}")

        series_rows = list(csv.DictReader((tmp_dir / "lol" / "series.csv").open(encoding="utf-8")))
        tasks = [(r["file"], tmp_dir / r["file"]) for r in series_rows if r.get("file")]
        print(f"[CLOUD-BUILD] Downloading {len(tasks)} official LoL GRID series feeds...", flush=True)
        done = failed = 0
        with concurrent.futures.ThreadPoolExecutor(max_workers=10) as ex:
            for _, ok in ex.map(_fetch_file, tasks):
                if ok:
                    done += 1
                else:
                    failed += 1
                if (done + failed) % 150 == 0 or (done + failed) == len(tasks):
                    print(f"  [{done + failed}/{len(tasks)}] ok={done} failed={failed} ({time.time()-t0:.1f}s)", flush=True)

        print("[CLOUD-BUILD] Running streaming ETL...", flush=True)
        games_path = run_etl(data_dir=tmp_dir, workers=workers)

        print("[CLOUD-BUILD] Training chronological walk-forward ML model...", flush=True)
        games = json.loads(games_path.read_text(encoding="utf-8"))
        bundle = train_and_evaluate(games)
        (DERIVED_DIR / "draft_model.json").write_text(json.dumps(bundle, ensure_ascii=False), encoding="utf-8")
        print(
            f"[CLOUD-BUILD] Complete in {time.time()-t0:.1f}s | "
            f"games={len(games)} | 2026_acc={bundle['validation']['model_accuracy']:.4f}",
            flush=True,
        )
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)
        print("[CLOUD-BUILD] Cleaned up temporary raw GRID files.", flush=True)


if __name__ == "__main__":
    build_ephemeral_demo(workers=2)
