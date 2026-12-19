#!/usr/bin/env python3
"""Build the objects archive index with provenance tracking.

Walks every object file in the archive tree, computes hashes, derives object
identity (legacy DAT name/checksum or parkobj identifier), cross-references
against the nedesigns object library listing, and reports:

  objects/index.json          master manifest (every file + provenance)
  objects/ne_gap.txt          NE library objects not present in the archive
  objects/missing_from_ne.txt archive objects absent from the NE library

Usage: python3 objects/build_index.py [--no-ne]
"""
import argparse
import hashlib
import json
import re
import sys
import time
from pathlib import Path

ROOT = Path(__file__).parent

# Directories that hold object files, mapped to a provenance source label.
SOURCE_DIRS = {
    "local/openrct2-config": "local:~/.config/OpenRCT2/object (user collection)",
    "local/openrct2-portable-official": "local:OpenRCT2 0.5.6 portable data/object (official assets)",
    "local/heroic-rct2-objdata": "local:Heroic RCT2 TTP ObjData (official RCT2+WW+TT)",
    "local/heroic-rct1-data": "local:Heroic RCT Deluxe Data (RCT1 game data)",
    "github/nedesigns": "github:OpenRCT2#8370 nedesigns snapshot (~2019)",
    "github/gforce": "github:OpenRCT2#8371 G Force collection",
    "github/rct-grotto": "github:OpenRCT2#8382 RCT Grotto",
    "github/umdlye": "github:OpenRCT2#8383 Umdlye collection",
    "archiveorg/zeemaji-objects-folder": "archive.org:zeemaji-openrct2-objects-folder (ZeeMaji objects folder)",
    "nedesigns/files": "nedesigns:object library (gap-fill download)",
}

# OpenRCT2 legacy object filename: <name>.<flags8>.<checksum8>.DAT
LEGACY_RE = re.compile(r"^(?P<name>.+?)\.(?P<flags>[0-9A-Fa-f]{8})\.(?P<checksum>[0-9A-Fa-f]{8})$")


def md5_of(path: Path) -> str:
    h = hashlib.md5()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def classify(rel: Path, rct_data_context: bool, ne_prefix: bool = False):
    """Derive object identity for a file.

    rct_data_context: RCT1/2 game-data directories (css/csg containers) where
    .dat files are not individual objects.
    ne_prefix: sources whose files are named <neId>-<original name> (github
    nedesigns snapshot, nedesigns gap-fill downloads).
    """
    stem = rel.stem
    ext = rel.suffix.lower()
    neid = None
    if ne_prefix:
        m = re.match(r"^(?P<neid>\d+)-(?P<rest>.+)$", stem)
        if m:
            neid = m.group("neid")
            stem = m.group("rest")
    provenance = {"snapshotId": neid} if neid else {}
    if rct_data_context:
        # anything inside an RCT1/2 game-data dir is a container, not an object
        return {"format": "gamedata", "identifier": None, "objname": stem.upper(), "checksum": None, **provenance}
    if ext == ".parkobj":
        # parkobj files are named after their identifier
        return {"format": "parkobj", "identifier": stem.lower(), "objname": None, "checksum": None, **provenance}
    if ext == ".json":
        # OpenRCT2 JSON-format objects (water, invisible paths, ...)
        return {"format": "jsonobj", "identifier": stem.lower(), "objname": None, "checksum": None, **provenance}
    if ext == ".dat":
        m = LEGACY_RE.match(stem)
        if m:
            return {
                "format": "dat",
                "identifier": None,
                "objname": m.group("name").rstrip().upper(),
                "checksum": m.group("checksum").lower(),
                **provenance,
            }
        # any other .dat outside RCT-data contexts is an object with a custom name
        return {"format": "dat", "identifier": None, "objname": stem.strip().upper(), "checksum": None, **provenance}
    return {"format": "other", "identifier": None, "objname": None, "checksum": None}


def load_ne_list():
    p = ROOT / "nedesigns_list.json"
    if not p.exists():
        return None
    return json.loads(p.read_text())


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-ne", action="store_true", help="skip NE cross-reference")
    args = ap.parse_args()

    ne = None if args.no_ne else load_ne_list()
    if ne is None and not args.no_ne:
        print("WARNING: nedesigns_list.json not found; building index without NE cross-ref", flush=True)

    # NE indexes
    ne_by_dat = {}   # (objname, checksum|None) -> object
    ne_by_name = {}  # objname -> [objects]
    ne_by_parkobj = {}  # identifier -> object
    if ne:
        for o in ne["objects"]:
            ident = (o.get("identifier") or "").strip()
            csum = (o.get("checksum") or "").strip().lower()
            if o.get("fileType") == "dat":
                key = (ident.upper(), csum or None)
                ne_by_dat.setdefault(key, o)
                ne_by_name.setdefault(ident.upper(), []).append(o)
            else:
                ne_by_parkobj[ident.lower()] = o

    files = []
    seen_md5 = {}
    for rel_dir, source in SOURCE_DIRS.items():
        base = ROOT / rel_dir
        if not base.exists():
            continue
        n = 0
        for path in sorted(base.rglob("*")):
            if not path.is_file():
                continue
            if path.name.lower() == "readme.txt" and source.startswith("nedesigns"):
                continue  # NE download leftovers (shouldn't exist post-extract)
            rel = path.relative_to(base)
            rct_data_context = rel_dir == "local/heroic-rct1-data"
            ne_prefix = rel_dir in ("github/nedesigns", "nedesigns/files")
            ident = classify(rel, rct_data_context, ne_prefix)
            size = path.stat().st_size
            digest = md5_of(path)
            entry = {
                "path": str(Path(rel_dir) / rel),
                "source": source,
                "size": size,
                "md5": digest,
                **ident,
            }
            # NE cross-reference
            if ne:
                if ident["format"] == "dat" and ident["objname"]:
                    match = ne_by_dat.get((ident["objname"], ident["checksum"]))
                    if match is None and ident["checksum"] is None:
                        # name-only match (file lacks checksum)
                        cands = ne_by_name.get(ident["objname"], [])
                        if len(cands) == 1:
                            match = cands[0]
                            entry["neMatchBasis"] = "name"
                        elif len(cands) > 1:
                            entry["neMatchBasis"] = "name-ambiguous"
                            entry["neCandidates"] = [c["id"] for c in cands]
                    elif match:
                        entry["neMatchBasis"] = "name+checksum"
                    if match:
                        entry["neId"] = match["id"]
                        entry["neChecksum"] = (match.get("checksum") or "").lower()
                elif ident["format"] == "parkobj" and ident["identifier"]:
                    match = ne_by_parkobj.get(ident["identifier"])
                    if match:
                        entry["neId"] = match["id"]
                        entry["neMatchBasis"] = "identifier"
            # gap-fill downloads are named <neId>-<original>: exact provenance
            if rel_dir == "nedesigns/files" and ident.get("snapshotId"):
                entry["neId"] = int(ident["snapshotId"])
                entry["neMatchBasis"] = "filename-id"
            seen_md5.setdefault(digest, []).append(entry["path"])
            files.append(entry)
            n += 1
            if n % 5000 == 0:
                print(f"  {rel_dir}: {n} files...", flush=True)
        print(f"{rel_dir}: {n} files", flush=True)

    # --- coverage analysis ---
    covered_ne_ids = set()
    for e in files:
        if e.get("neId"):
            covered_ne_ids.add(e["neId"])

    gap = []
    if ne:
        seen_gap_ids = set()
        for o in ne["objects"]:
            if o["id"] in covered_ne_ids or o["id"] in seen_gap_ids:
                continue
            seen_gap_ids.add(o["id"])
            ident = (o.get("identifier") or "").strip()
            gap.append({
                "id": o["id"], "stub": o["stub"], "identifier": ident,
                "fileType": o.get("fileType"), "checksum": (o.get("checksum") or "").lower(),
                "inGameName": o.get("inGameName"), "type": o.get("type"),
                "downloadCount": o.get("downloadCount"),
            })

    missing_from_ne = []
    if ne:
        (ROOT / "ne_gap.json").write_text(json.dumps(gap, indent=1))
        for e in files:
            if e.get("neId"):
                continue
            if e["format"] == "dat" and e["objname"]:
                missing_from_ne.append({"objname": e["objname"], "checksum": e["checksum"], "path": e["path"]})
            elif e["format"] == "parkobj" and e["identifier"]:
                missing_from_ne.append({"identifier": e["identifier"], "path": e["path"]})

    # dedupe identical content across sources (informational)
    dup_groups = {d: ps for d, ps in seen_md5.items() if len(ps) > 1}

    out = {
        "generated": __import__("datetime").datetime.now(__import__("datetime").timezone.utc).isoformat(),
        "fileCount": len(files),
        "totalBytes": sum(e["size"] for e in files),
        "uniqueMd5": len(seen_md5),
        "duplicateMd5Groups": len(dup_groups),
        "neLibraryCount": ne["count"] if ne else None,
        "neCovered": len(covered_ne_ids) if ne else None,
        "neGap": len(gap),
        "archiveObjectsNotOnNe": len(missing_from_ne),
        "sources": sorted({e["source"] for e in files}),
        "objects": files,
    }
    (ROOT / "index.json").write_text(json.dumps(out, indent=1))

    if ne:
        with open(ROOT / "ne_gap.txt", "w") as f:
            f.write(f"NE library objects not present in the archive ({len(gap)} of {ne['count']})\n")
            f.write("Format: id\tfileType\tidentifier\tchecksum\tinGameName\n\n")
            for g in gap:
                f.write(f"{g['id']}\t{g['fileType']}\t{g['identifier']}\t{g['checksum']}\t{g['inGameName']}\n")
        with open(ROOT / "missing_from_ne.txt", "w") as f:
            f.write(f"Archive objects not found in the NE library ({len(missing_from_ne)})\n\n")
            for m in missing_from_ne:
                if "identifier" in m:
                    f.write(f"parkobj\t{m['identifier']}\t{m['path']}\n")
                else:
                    f.write(f"dat\t{m['objname']}\t{m.get('checksum') or ''}\t{m['path']}\n")

    print(f"\nindex.json: {len(files)} files, {out['totalBytes']/1e9:.2f} GB")
    print(f"  duplicate-content groups: {len(dup_groups)}")
    if ne:
        print(f"  NE library: {ne['count']} objects | covered: {len(covered_ne_ids)} | gap: {len(gap)}")
        print(f"  archive objects not on NE: {len(missing_from_ne)}")


if __name__ == "__main__":
    main()
