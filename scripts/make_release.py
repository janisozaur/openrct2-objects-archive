#!/usr/bin/env python3
"""Build the publishable release asset for the objects archive.

Reads index.json (the manifest produced by build_index.py), keeps ONE file
per MD5 (deduplicated content), and packs those paths into a compressed tar
named objects-<date>.tar.zst (gzip fallback if zstd is missing). Writes
SHA256SUMS for the asset and optionally splits it into parts of --split-bytes
(megabytes) for hosts with per-file size caps (e.g. GitHub Releases: 2 GiB).

Run it against a machine that has the objects/ tree:

    python3 scripts/make_release.py --objects-dir /path/to/objects

Deduplication keeps the first path encountered in index.json order; every
MD5's full provenance (all source paths) stays in index.json, so nothing is
lost by publishing one copy per MD5.
"""
import argparse
import datetime
import hashlib
import json
import shutil
import subprocess
import sys
from pathlib import Path


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--objects-dir", default="objects", help="directory containing the archive tree")
    ap.add_argument("--out-dir", default=".", help="where to write the asset")
    ap.add_argument("--split-bytes", type=int, default=0, help="split asset into parts of N MB (0 = no split)")
    ap.add_argument("--level", type=int, default=19, help="zstd/gzip compression level")
    args = ap.parse_args()

    root = Path(args.objects_dir).resolve()
    manifest = json.loads((root / "index.json").read_text())
    entries = manifest["objects"] if isinstance(manifest, dict) else manifest

    seen_md5 = set()
    kept = []
    skipped_dup = 0
    for e in entries:
        if e["md5"] in seen_md5:
            skipped_dup += 1
            continue
        seen_md5.add(e["md5"])
        rel = e["path"]
        if not (root / rel).exists():
            print(f"warning: missing {rel}", file=sys.stderr)
            continue
        kept.append(rel)

    date = datetime.date.today().isoformat()
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    out_dir = out_dir.resolve()
    ext = "tar.zst" if shutil.which("zstd") else "tar.gz"
    asset = out_dir / f"objects-{date}.{ext}"

    # null-separated list -> tar (80k+ paths, spaces in names). Member names
    # are tree-relative (tar runs with cwd=root) so the asset extracts to a
    # clean, location-independent tree.
    lst = out_dir / f".files-{date}.lst"
    with open(lst, "wb") as f:
        for rel in kept:
            f.write(rel.encode() + b"\0")
    comp = ("zstd", f"-{args.level}") if ext == "tar.zst" else ("gzip", f"-{args.level}")
    with open(asset, "wb") as out:
        tar = subprocess.Popen(["tar", "--null", "-cf", "-", "-T", str(lst)], cwd=root)
        proc = subprocess.Popen([comp[0], *comp[1].split(), "-o", str(asset)], stdin=tar.stdout, stdout=out)
        tar.stdout.close()
        if proc.wait() != 0:
            sys.exit("compression failed")
        if tar.wait() != 0:
            sys.exit("tar failed")
    lst.unlink()

    digest = hashlib.sha256(asset.read_bytes()).hexdigest()
    sums = out_dir / "SHA256SUMS"
    lines = [f"{digest}  {asset.name}"]
    if args.split_bytes:
        part_size = args.split_bytes * 1024 * 1024
        subprocess.run(["split", "-b", str(part_size), str(asset), str(asset) + ".part-"], check=True)
        parts = sorted(out_dir.glob(asset.name + ".part-*"))
        lines = []
        for part in parts:
            d = hashlib.sha256(part.read_bytes()).hexdigest()
            lines.append(f"{d}  {part.name}")
        asset.unlink()

    size_mb = asset.stat().st_size / 2**20 if asset.exists() else sum(
        p.stat().st_size for p in out_dir.glob(asset.name + ".part-*")) / 2**20
    print(f"asset: {asset.name}  {size_mb:.1f} MiB  from {len(kept)} files "
          f"({skipped_dup} duplicate copies collapsed)")
    print(f"checksums: {sums}")


if __name__ == "__main__":
    main()