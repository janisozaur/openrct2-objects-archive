# OpenRCT2 Objects Archive — metadata

Snapshot **2026-12-19**: manifest, provenance and rebuild scripts for a
consolidated OpenRCT2 / RollerCoaster Tycoon object archive. The object blobs
themselves are not in git (see *Publishing the blobs* below).

## The archive at a glance

- **81,392 object files, 5.32 GiB** indexed, each with source, size, MD5,
  object identity and a cross-reference into the nedesigns object library
- Sources: local installs (user collection, OpenRCT2 portable official assets,
  Heroic RCT2 TTP + RCT1), the four OpenRCT2 issue archives (#8370 nedesigns
  snapshot, #8371 G Force, #8382 RCT Grotto, #8383 Umdlye),
  archive.org `zeemaji-openrct2-objects-folder`, and a nedesigns.com gap-fill
  download of everything else
- **nedesigns library coverage: 33,258 / 33,340** — the 37 uncovered records
  are objects that have *no file on the server* (verified individually; see
  `ne_gap.txt`)
- 15,832 archive objects exist in no nedesigns record at all
  (`missing_from_ne.txt`); 15,929 duplicate-content groups across sources
  (same MD5 in several sources) are detected and preserved as provenance

## Contents

| File | What it is |
|---|---|
| `index.json` | per-file manifest: source, size, MD5, format, identity, NE cross-ref |
| `nedesigns_list.json.gz` | snapshot of the nedesigns API listing (33,340 records); `gunzip -c` |
| `missing_from_ne.txt` | archive objects absent from the nedesigns library |
| `ne_gap.txt`, `ne_gap.json` | nedesigns objects absent from the archive (the 37 no-file ones) |
| `SHA256SUMS` | checksums for the data files and scripts |
| `scripts/` | everything needed to rebuild or re-fetch the archive |
| `NOTES.md` | draft release notes for the publishable blob |

## Scripts

| Script | Purpose |
|---|---|
| `scripts/fetch_ne_list.py` | pull all nedesigns API pages → `nedesigns_list.json` (resumable) |
| `scripts/build_index.py` | walk the archive tree, hash files, derive identity, cross-ref NE → `index.json` + gap reports |
| `scripts/make_download_list.py` | turn the NE gap into an aria2c input file + download manifest |
| `scripts/extract_downloads.py` | extract gap-fill zips; logs `no_file` for readme-only responses |
| `scripts/ne_bulk_retry.py` | retry leftovers via NE's bulk-ZIP endpoint (50-key batches, backoff) |
| `scripts/make_mopup_list.py` | last-resort single-GET aria2c list for residual failures |
| `scripts/make_release.py` | build the deduplicated, checksummed release asset (see below) |

## Rebuilding the archive

```sh
python3 scripts/fetch_ne_list.py        # fresh NE listing (clear the page cache first)
python3 scripts/build_index.py          # manifest + gap reports
python3 scripts/make_download_list.py   # aria2c input for the current gap
aria2c -i nedesigns/aria2_input.txt -d nedesigns/zips -j 4 -x 2 -c
python3 scripts/extract_downloads.py
python3 scripts/ne_bulk_retry.py        # bulk pass over leftovers
python3 scripts/make_mopup_list.py      # single-GET residual list, if any
```

Notes on the endpoints and their quirks (URL encoding, bulk-ZIP semantics,
the per-IP throttle waves that produce HTTP 503 `error code: 1102`): the short
version is single object
`GET download.nedesigns.com/download?key=<stub>%2F<filename>`, bulk
`POST` with a JSON array of `"<stub>/<filename>"` keys, and keep concurrency
low or you get throttled.

## Object identity & matching

- **DAT**: 8.3-style name plus, when present in the filename, the OpenRCT2
  object checksum (`NAME.flags8.checksum8.DAT`); nedesigns' `checksum` field
  for `dat` records is the same checksum (2,322/2,335 checksummed local files
  match exactly)
- **parkobj / JSON objects**: matched by object identifier
- **RCT1 game-data containers** (`css*.dat`, `csg*.dat`, `g1.dat`): indexed as
  `gamedata`, not individual objects
- Files named `<neId>-<original>` carry their nedesigns id for exact provenance

## Publishing the blobs

The git repo carries metadata; the ~5 GiB of object files belong in a release
asset or an Internet Archive item:

```sh
python3 scripts/make_release.py --objects-dir /path/to/objects --split-bytes 1900
# → objects-<date>.tar.zst (+ .part-* under GitHub's 2 GiB cap) + SHA256SUMS
gh release create objects-<date> --notes-file NOTES.md
gh release upload objects-<date> objects-<date>.tar.zst.part-* SHA256SUMS
```

Reassembly and verification on the receiving side:

```sh
sha256sum -c SHA256SUMS
cat objects-<date>.tar.zst.part-* > objects-<date>.tar.zst
zstd -dc objects-<date>.tar.zst | tar -x     # or: gunzip -c … | tar -x
```

The asset is **deduplicated** (one copy per MD5); `index.json` keeps every
source path for every MD5, so provenance survives dedup.

## License

Metadata and scripts: MIT (see `LICENSE`). Object files retain whatever
license their original creators applied.