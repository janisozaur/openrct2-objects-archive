#!/usr/bin/env python3
"""Fetch the full nedesigns.com object library listing via their public API.

33,340 objects across 1,112 pages (30/page). Resumable: pages already on disk
are skipped. Writes merged list to nedesigns_list.json.
"""
import json
import sys
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

BASE = Path(__file__).parent
PAGES_DIR = BASE / "nedesigns_pages"
PAGES_DIR.mkdir(exist_ok=True)

TOTAL_PAGES = 1112
UA = "Mozilla/5.0 (X11; Linux x86_64) object-archive/1.0"


def fetch_page(n: int) -> tuple[int, str]:
    dest = PAGES_DIR / f"page_{n:04d}.json"
    if dest.exists() and dest.stat().st_size > 100:
        return n, "skip"
    url = f"https://api.nedesigns.com/objects?page={n}"
    for attempt in range(5):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
            with urllib.request.urlopen(req, timeout=30) as r:
                data = r.read()
            json.loads(data)  # validate
            dest.write_bytes(data)
            return n, "ok"
        except Exception as e:
            if attempt == 4:
                return n, f"fail: {e}"
            time.sleep(2 * (attempt + 1))
    return n, "fail"


def main() -> None:
    only_missing = "--missing" in sys.argv
    todo = list(range(1, TOTAL_PAGES + 1))
    if only_missing:
        todo = [n for n in todo if not (PAGES_DIR / f"page_{n:04d}.json").exists()]
    print(f"fetching {len(todo)} pages", flush=True)
    stats = {"ok": 0, "skip": 0, "fail": 0}
    fails = []
    with ThreadPoolExecutor(max_workers=4) as ex:
        futs = {ex.submit(fetch_page, n): n for n in todo}
        for i, fut in enumerate(as_completed(futs), 1):
            n, status = fut.result()
            key = "ok" if status in ("ok", "skip") else "fail"
            stats[key] += 1
            if key == "fail":
                fails.append((n, status))
            if i % 100 == 0:
                print(f"  {i}/{len(todo)} {stats}", flush=True)
    print("done:", stats, flush=True)
    if fails:
        print("failed pages:", fails[:20], flush=True)

    # merge
    merged = []
    for n in range(1, TOTAL_PAGES + 1):
        p = PAGES_DIR / f"page_{n:04d}.json"
        if p.exists():
            merged.extend(json.loads(p.read_text())["objects"])
    ids = {o["id"] for o in merged}
    out = {
        "source": "https://api.nedesigns.com/objects",
        "fetchedAt": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "count": len(merged),
        "uniqueIds": len(ids),
        "objects": merged,
    }
    (BASE / "nedesigns_list.json").write_text(json.dumps(out, indent=1))
    print(f"wrote nedesigns_list.json: {len(merged)} objects ({len(ids)} unique ids)", flush=True)


if __name__ == "__main__":
    main()
