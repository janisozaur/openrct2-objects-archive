#!/usr/bin/env python3
"""Build an aria2c input file for the residual mop-up pass.

Candidates = manifest entries whose latest status in
nedesigns/download_log.jsonl is not "ok" or "no_file" (i.e. missing,
corrupt, or failed in an earlier pass). Writes nedesigns/aria2_mopup_input.txt
plus prints the count. Single-object GETs are the last resort once bulk
passes have converged.

Usage: python3 objects/make_mopup_list.py
"""
import json
import urllib.parse
from pathlib import Path

ROOT = Path(__file__).parent
NE_DIR = ROOT / "nedesigns"


def filename_for(identifier: str, file_type: str) -> str:
    fname = identifier
    if not fname.lower().endswith("." + file_type.lower()):
        fname = fname + "." + file_type
    if "/" in fname:
        fname = fname.rsplit("/", 1)[-1]
    return fname


def main():
    manifest = json.loads((NE_DIR / "download_manifest.json").read_text())
    latest = {}
    log = NE_DIR / "download_log.jsonl"
    if log.exists():
        for line in log.open():
            try:
                r = json.loads(line)
                latest[r["neId"]] = r.get("status")
            except (json.JSONDecodeError, KeyError):
                pass

    lines = []
    n = 0
    for m in manifest:
        if latest.get(m["neId"]) in ("ok", "no_file"):
            continue
        ident = m["identifier"] or m["stub"]
        fname = filename_for(ident, m["fileType"] or "dat")
        key = m["stub"] + "%2F" + urllib.parse.quote_plus(fname)
        lines.append("https://download.nedesigns.com/download?key=" + key)
        lines.append(f"  out={m['zip']}")
        n += 1
    (NE_DIR / "aria2_mopup_input.txt").write_text("\n".join(lines) + ("\n" if lines else ""))
    print(f"mopup input: {n} URLs")


if __name__ == "__main__":
    main()