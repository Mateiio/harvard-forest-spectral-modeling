"""The extra HF069 tables this investigation reads, where they come from, and checks.

HF069 is a living dataset: Harvard Forest appends each new year, so a fresh
download can differ from the one these numbers were computed on. ``check()``
reports a changed checksum as a warning, not an error.
"""

from __future__ import annotations

import hashlib
import urllib.request
from pathlib import Path

from wp0.io import DATA, RAW

BASE = "https://harvardforest.fas.harvard.edu/data/p06/hf069/"

#: name -> (path under HF_DATA_ROOT, checksum of the copy used on 2026-12-09)
EXTRA: dict[str, tuple[Path, str]] = {
    "litter": (DATA / "HF069" / "hf069-05-litter.csv", "da666c61a31a4b1310be3d748638f011"),
    "trees": (DATA / "HF069" / "hf069-09-ems-trees.csv", "e129e4711ee6f6558ef34d02aa21a53d"),
}
LAI_PLOT = RAW["hf069_plot"]


def md5(path: Path) -> str:
    return hashlib.md5(path.read_bytes()).hexdigest()


def fetch(force: bool = False) -> None:
    """Download the extra tables into HF_DATA_ROOT/HF069 (follows the archive's redirect)."""
    for name, (path, _) in EXTRA.items():
        if path.exists() and not force:
            print(f"{name}: present, {path}")
            continue
        path.parent.mkdir(parents=True, exist_ok=True)
        with urllib.request.urlopen(BASE + path.name) as r:
            path.write_bytes(r.read())
        print(f"{name}: downloaded, {path.stat().st_size:,} bytes -> {path}")


def check() -> bool:
    """True when every extra table is present; prints a warning per changed checksum."""
    ok = True
    for name, (path, want) in EXTRA.items():
        if not path.exists():
            print(f"{name}: MISSING {path}; run `python -m issues.ground_decline fetch`")
            ok = False
        elif (got := md5(path)) != want:
            print(f"{name}: WARNING checksum {got[:8]} differs from {want[:8]} "
                  f"(the archive has been updated since; numbers may move)")
    return ok
