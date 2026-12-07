#!/usr/bin/env python3
"""Restore the recorded inputs without resampling tasks or rewriting provenance.

No network or filesystem mutation occurs unless --restore-data or --restore-model
is requested. The default verifies all forty frozen prepared-game inputs.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path, PurePosixPath
import shutil
import stat
import urllib.request
import zipfile

ROOT = Path(__file__).resolve().parents[1]


def sha(path):
    value = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            value.update(block)
    return value.hexdigest()


def verified_archive(record, cache):
    path = cache / record["name"]
    if Path(record["name"]).name != record["name"]:
        raise ValueError("Archive name must be a basename")
    if not path.exists():
        cache.mkdir(parents=True, exist_ok=True)
        partial = path.with_suffix(path.suffix + ".part")
        try:
            with urllib.request.urlopen(record["url"], timeout=60) as source, partial.open("wb") as target:
                shutil.copyfileobj(source, target)
            if sha(partial) != record["sha256"]:
                raise RuntimeError(f"Archive checksum mismatch: {record['name']}")
            partial.replace(path)
        finally:
            if partial.exists():
                partial.unlink()
    if sha(path) != record["sha256"]:
        raise RuntimeError(f"Existing archive checksum mismatch: {path}")
    return path


def extract_verified(path, destination):
    destination = destination.resolve()
    with zipfile.ZipFile(path) as archive:
        for item in archive.infolist():
            relative = PurePosixPath(item.filename)
            mode = item.external_attr >> 16
            if (relative.is_absolute() or ".." in relative.parts or "\\" in item.filename
                    or stat.S_ISLNK(mode)
                    or not (destination / item.filename).resolve().is_relative_to(destination)):
                raise RuntimeError(f"Unsafe archive member: {item.filename}")
        destination.mkdir(parents=True, exist_ok=True)
        archive.extractall(destination)


def check_data(data_root, manifest):
    checked = []
    for split in ("dev", "eval"):
        for task in manifest[split]:
            game = data_root / task["gamefile"]
            if not game.resolve().is_relative_to(data_root.resolve()):
                raise RuntimeError("Manifest path leaves the data root")
            trajectory = game.parent / "traj_data.json"
            for path, expected in ((game, task["gamefile_sha256"]),
                                   (trajectory, task["traj_data_sha256"])):
                if not path.is_file() or sha(path) != expected:
                    raise RuntimeError(f"Frozen input missing or changed: {path}")
            checked.append(task["task_id"])
    if len(checked) != 40 or len(set(checked)) != 40:
        raise RuntimeError("Expected 10 development and 30 distinct held-out tasks")
    return len(checked)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-root", type=Path, default=ROOT / "data-legacy")
    parser.add_argument("--model-root", type=Path, default=ROOT / "models/Qwen2.5-7B-Instruct")
    parser.add_argument("--archive-cache", type=Path, default=ROOT / "cache/archives")
    parser.add_argument("--restore-data", action="store_true")
    parser.add_argument("--restore-model", action="store_true")
    args = parser.parse_args()
    manifests = ROOT / "manifests"
    before = {p.name: sha(p) for p in manifests.glob("*.json")}
    if args.restore_data:
        sources = json.loads((manifests / "data_sources_legacy.json").read_text())
        for record in sources["archives"]:
            path = verified_archive(record, args.archive_cache)
            extract_verified(path, args.data_root)
            print(f"Verified and extracted {record['name']}", flush=True)
    tasks = check_data(args.data_root, json.loads((manifests / "splits_final.json").read_text()))
    if args.restore_model:
        from huggingface_hub import snapshot_download
        source = json.loads((manifests / "model.json").read_text())
        snapshot_download(source["repo_id"], revision=source["revision"],
                          local_dir=args.model_root,
                          allow_patterns=["*.json", "*.safetensors", "*.txt", "*.model", "*.jinja"],
                          max_workers=4)
        print(f"Restored pinned model revision {source['revision']}", flush=True)
    if before != {p.name: sha(p) for p in manifests.glob("*.json")}:
        raise RuntimeError("Provenance files changed during restore")
    print(json.dumps({"data_check": "pass", "distinct_tasks": tasks,
                      "provenance_unchanged": True, "model_restored": args.restore_model}))


if __name__ == "__main__":
    main()
