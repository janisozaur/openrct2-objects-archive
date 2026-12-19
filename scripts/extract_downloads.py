#!/usr/bin/env python3
"""Extract downloaded NE object zips into nedesigns/files/<neid>-<entryname>.

Resumable: ne ids already logged as "ok" are skipped. Zips that contain only
the NE readme.txt are logged as "no_file" (the object has no file on NE).
Corrupt/missing zips are logged as "error" for a retry pass.
"""
import json
import shutil
import zipfile
from pathlib import Path

ROOT = Path(__file__).parent
NE_DIR = ROOT / "nedesigns"
ZIPS_DIR = NE_DIR / "zips"
FILES_DIR = NE_DIR / "files"
LOG_PATH = NE_DIR / "download_log.jsonl"


def main():
    FILES_DIR.mkdir(parents=True, exist_ok=True)
    manifest = json.loads((NE_DIR / "download_manifest.json").read_text())

    done_ok = set()
    if LOG_PATH.exists():
        for line in LOG_PATH.open():
            try:
                r = json.loads(line)
                if r.get("status") == "ok":
                    done_ok.add(r["neId"])
            except json.JSONDecodeError:
                pass

    log_f = LOG_PATH.open("a")
    stats = {"ok": 0, "no_file": 0, "error": 0, "skipped": 0}
    for m in manifest:
        if m["neId"] in done_ok:
            stats["skipped"] += 1
            continue
        zpath = ZIPS_DIR / m["zip"]
        record = {"neId": m["neId"], "stub": m["stub"], "zip": m["zip"]}
        if not zpath.exists():
            record["status"] = "error"
            record["error"] = "zip missing"
            log_f.write(json.dumps(record) + "\n")
            stats["error"] += 1
            continue
        try:
            with zipfile.ZipFile(zpath) as z:
                entries = [n for n in z.namelist() if not n.endswith("/")]
                obj_entries = [n for n in entries if Path(n).name.lower() != "readme.txt"]
                if not obj_entries:
                    record["status"] = "no_file"
                    log_f.write(json.dumps(record) + "\n")
                    stats["no_file"] += 1
                    continue
                written = []
                for name in obj_entries:
                    safe = Path(name).name  # strip any directory components
                    dest = FILES_DIR / f"{m['neId']}-{safe}"
                    with z.open(name) as src, open(dest, "wb") as out:
                        shutil.copyfileobj(src, out, 1 << 20)
                    written.append(dest.name)
                record["status"] = "ok"
                record["files"] = written
                record["bytes"] = sum((FILES_DIR / w).stat().st_size for w in written)
                log_f.write(json.dumps(record) + "\n")
                stats["ok"] += 1
        except zipfile.BadZipFile as e:
            record["status"] = "error"
            record["error"] = f"bad zip: {e}"
            log_f.write(json.dumps(record) + "\n")
            stats["error"] += 1
        if (stats["ok"] + stats["error"] + stats["no_file"]) % 500 == 0:
            print(f"  progress: {stats}", flush=True)
    log_f.close()
    print("extraction done:", stats)


if __name__ == "__main__":
    main()
