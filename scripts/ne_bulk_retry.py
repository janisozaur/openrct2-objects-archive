#!/usr/bin/env python3
"""Retry failed gap-fill object downloads via NE's bulk-ZIP endpoint.

The site's "Download selected objects as ZIP" action POSTs a JSON array of
selection keys to https://download.nedesigns.com/download and gets back one
zip. Keys are plain "<stub>/<filename>" strings (no auth/cookies needed).
The server zips synchronously per key: ~50 keys takes ~10 s; big batches
(>=500) return 503, so batches stay small and requests are retried with
backoff on 503/timeouts.

Candidate set = manifest entries whose NE id is not yet logged "ok" in
download_log.jsonl (no_file/error/missing zips). Successful bulk downloads
are extracted into nedesigns/files/<neId>-<entryname> and logged, so both
this script and extract_downloads.py stay resumable.

Usage: python3 objects/ne_bulk_retry.py [--batch 50] [--workers 2]
"""
import argparse
import json
import shutil
import threading
import time
import urllib.error
import urllib.request
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).parent
NE_DIR = ROOT / "nedesigns"
ZIPS_DIR = NE_DIR / "zips"
BULK_DIR = NE_DIR / "bulk_zips"
FILES_DIR = NE_DIR / "files"
LOG_PATH = NE_DIR / "download_log.jsonl"
BULK_URL = "https://download.nedesigns.com/download"

_log_lock = threading.Lock()


def filename_for(identifier: str, file_type: str) -> str:
    fname = identifier
    if not fname.lower().endswith("." + file_type.lower()):
        fname = fname + "." + file_type
    if "/" in fname:
        fname = fname.rsplit("/", 1)[-1]
    return fname


def key_for(entry: dict) -> str:
    ident = entry["identifier"] or entry["stub"]
    return entry["stub"] + "/" + filename_for(ident, entry["fileType"] or "dat")


def post_batch(keys: list[str], attempts: int = 6) -> bytes | None:
    body = json.dumps(keys).encode()
    delay = 5.0
    for attempt in range(1, attempts + 1):
        try:
            req = urllib.request.Request(
                BULK_URL, data=body,
                headers={"Content-Type": "application/json", "User-Agent": "Mozilla/5.0"},
            )
            with urllib.request.urlopen(req, timeout=180) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            if e.code in (429, 500, 502, 503, 504) and attempt < attempts:
                time.sleep(delay)
                delay *= 2
                continue
            print(f"    batch failed: HTTP {e.code} (attempt {attempt})")
            return None
        except Exception as e:  # timeout, connection reset...
            if attempt < attempts:
                time.sleep(delay)
                delay *= 2
                continue
            print(f"    batch failed: {e} (attempt {attempt})")
            return None
    return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--batch", type=int, default=50)
    ap.add_argument("--workers", type=int, default=2)
    args = ap.parse_args()

    FILES_DIR.mkdir(parents=True, exist_ok=True)
    BULK_DIR.mkdir(parents=True, exist_ok=True)
    manifest = json.loads((NE_DIR / "download_manifest.json").read_text())

    latest = {}
    if LOG_PATH.exists():
        for line in LOG_PATH.open():
            try:
                r = json.loads(line)
                latest[r["neId"]] = r.get("status")
            except (json.JSONDecodeError, KeyError):
                pass

    # entry basename -> manifest entries (for mapping bulk-zip contents back)
    by_name = {}
    candidates = []
    for m in manifest:
        # "ok" and "no_file" are terminal states; anything else (error, or
        # never attempted) is worth another shot via the bulk endpoint
        if latest.get(m["neId"]) in ("ok", "no_file"):
            continue
        candidates.append(m)
        name = filename_for(m["identifier"] or m["stub"], m["fileType"] or "dat")
        by_name.setdefault(name, []).append(m)

    batches = [candidates[i:i + args.batch] for i in range(0, len(candidates), args.batch)]
    print(f"retrying {len(candidates)} objects in {len(batches)} batches of <= {args.batch}")

    stats = {"ok": 0, "empty": 0, "error": 0}
    log_f = LOG_PATH.open("a")
    t_start = time.time()

    def run_batch(idx_batch):
        idx, batch = idx_batch
        keys = [key_for(m) for m in batch]
        data = post_batch(keys)
        results = []
        if data is None:
            for m in batch:
                results.append({"neId": m["neId"], "stub": m["stub"], "status": "error",
                                "error": "bulk batch failed"})
            return results
        bulk_path = BULK_DIR / f"batch_{idx:04d}.zip"
        bulk_path.write_bytes(data)
        try:
            z = zipfile.ZipFile(bulk_path)
        except zipfile.BadZipFile:
            for m in batch:
                results.append({"neId": m["neId"], "stub": m["stub"], "status": "error",
                                "error": "bulk zip corrupt"})
            return results
        entries = [n for n in z.namelist() if not n.endswith("/") and Path(n).name.lower() != "readme.txt"]
        seen_names = set()
        matched = set()
        for name in entries:
            base = Path(name).name
            for m in by_name.get(base, []):
                if m["neId"] not in matched:
                    matched.add(m["neId"])
                    dest = FILES_DIR / f"{m['neId']}-{base}"
                    with z.open(name) as src, open(dest, "wb") as out:
                        shutil.copyfileobj(src, out, 1 << 20)
                    seen_names.add(base)
                    break
        results = []
        for m in batch:
            if m["neId"] in matched:
                dest = FILES_DIR / f"{m['neId']}-{filename_for(m['identifier'] or m['stub'], m['fileType'] or 'dat')}"
                results.append({"neId": m["neId"], "stub": m["stub"], "status": "ok",
                                "via": "bulk", "bytes": dest.stat().st_size if dest.exists() else 0})
            else:
                results.append({"neId": m["neId"], "stub": m["stub"], "status": "no_file",
                                "error": "not present in bulk zip"})
        return results

    with ThreadPoolExecutor(max_workers=args.workers) as ex:
        for i, results in enumerate(ex.map(run_batch, enumerate(batches))):
            for r in results:
                with _log_lock:
                    log_f.write(json.dumps(r) + "\n")
                stats["ok" if r["status"] == "ok" else "empty" if r["status"] == "no_file" else "error"] += 1
            elapsed = time.time() - t_start
            done = (i + 1) * args.batch
            print(f"  batch {i + 1}/{len(batches)} ({min(done, len(candidates))}/{len(candidates)}) "
                  f"stats={stats} elapsed={elapsed:.0f}s", flush=True)

    log_f.close()
    print(f"bulk retry done: {stats} in {time.time() - t_start:.0f}s")


if __name__ == "__main__":
    main()