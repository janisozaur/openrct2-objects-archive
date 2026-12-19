# Consolidated OpenRCT2 objects archive — 2026-12-19

Consolidated OpenRCT2 / RCT object archive, deduplicated by content (one copy
per MD5). Full per-file provenance — including every source copy that was
collapsed — is in `index.json` (attached to the repo, not the asset).

## Numbers

- 81,392 files indexed / 5.32 GiB; after MD5 dedup: **53,756 unique files**
  (27,636 duplicate copies collapsed) → 3.42 GiB compressed (`zstd -19`),
  split into 2 parts of ≤1900 MiB each
- nedesigns object library: 33,258 / 33,340 objects present; the 37 missing are
  server-side no-file records (listed in `ne_gap.txt`)
- 15,832 objects here exist in no nedesigns record (`missing_from_ne.txt`)

## Sources

| Files | Source |
|---|---|
| 25,732 | archive.org `zeemaji-openrct2-objects-folder` |
| 16,785 | OpenRCT2 issue #8383 (Umdlye) |
| 11,019 | nedesigns.com gap-fill download |
| 10,070 | OpenRCT2 issue #8370 (nedesigns snapshot, ~2019) |
| 8,952 | OpenRCT2 issue #8371 (G Force) |
| 3,527 | user's `~/.config/OpenRCT2/object` |
| 2,517 | OpenRCT2 0.5.6 portable official assets |
| 2,122 | GOG RCT2 TTP `ObjData` (official RCT2+WW+TT) |
| 604 | OpenRCT2 issue #8382 (RCT Grotto) |
| 64 | GOG RCT1 `Data` containers (indexed as gamedata) |

## Contents

- `*.DAT` — RCT/RCT2 object files (RCT1 objects also inside the `gamedata`
  containers `css*.dat` / `csg*.dat` / `g1.dat`)
- `*.parkobj` — OpenRCT2 parkobj files
- `*.json` — OpenRCT2 JSON-format objects (official water/footpath assets)

## Verify & extract

```sh
sha256sum -c SHA256SUMS
cat objects-2026-12-19.tar.zst.part-* > objects-2026-12-19.tar.zst
zstd -dc objects-2026-12-19.tar.zst | tar -x
```

## Rebuild instead of download?

The repo's `scripts/` can re-fetch everything from the original sources
(NE API, archive.org, GitHub issues) — see the repo README.