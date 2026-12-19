#!/usr/bin/env python3
"""Generate an aria2c input file for NE gap-fill object downloads.

Reads ne_gap.json (produced by build_index.py) and writes
objects/nedesigns/aria2_input.txt plus a manifest mapping zip names to NE ids.

Key/encoding rules verified against the site's own download links (Dec 2026):
  - filename = identifier (if it already ends with .<fileType>) else identifier + .<fileType>
  - identifiers containing '/' use only the last path segment (site behavior)
  - key = <stub>%2F<filename with form-encoding: space->+, UTF-8 %XX>
"""
import json
import urllib.parse
import zlib
from pathlib import Path

ROOT = Path(__file__).parent
NE_DIR = ROOT / "nedesigns"
ZIPS_DIR = NE_DIR / "zips"


def filename_for(identifier: str, file_type: str) -> str:
    fname = identifier
    if not fname.lower().endswith("." + file_type.lower()):
        fname = fname + "." + file_type
    if "/" in fname:
        fname = fname.rsplit("/", 1)[-1]
    return fname


def main():
    gap = json.loads((ROOT / "ne_gap.json").read_text())
    ZIPS_DIR.mkdir(parents=True, exist_ok=True)
    lines = []
    manifest = []
    seen_out = set()
    for g in gap:
        stub = g["stub"]
        ident = g["identifier"] or stub
        ftype = g["fileType"] or "dat"
        fname = filename_for(ident, ftype)
        key = stub + "%2F" + urllib.parse.quote_plus(fname)
        url = "https://download.nedesigns.com/download?key=" + key
        out = f"{g['id']}-{stub}.zip"
        # deterministic, filesystem-safe fallback name
        if out in seen_out or not out.replace("-", "").replace(".", "").isalnum():
            out = f"{g['id']}-{zlib.crc32((stub + ident).encode()) & 0xffffff:06x}.zip"
        seen_out.add(out)
        lines.append(url)
        lines.append(f"  out={out}")
        manifest.append({
            "neId": g["id"], "stub": stub, "identifier": ident,
            "fileType": ftype, "checksum": g["checksum"], "zip": out,
        })
    (NE_DIR / "aria2_input.txt").write_text("\n".join(lines) + "\n")
    (NE_DIR / "download_manifest.json").write_text(json.dumps(manifest, indent=1))
    print(f"wrote aria2_input.txt with {len(manifest)} URLs")
    print(f"wrote download_manifest.json")


if __name__ == "__main__":
    main()
