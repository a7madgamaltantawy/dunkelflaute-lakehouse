"""Upload new or changed files under data/landing/ to the Unity Catalog volume.

Auth comes from the Databricks CLI profile (`databricks auth login`) or the
DATABRICKS_HOST / DATABRICKS_TOKEN environment variables.
PECD zips are extracted first, so Auto Loader sees plain CSV files.
A small manifest (data/.uploaded) records path + modification time, so only
new files and re-fetched ENTSO-E months are uploaded again.

Usage:
    python fetch/upload_to_volume.py [--volume /Volumes/energy/raw/landing]
"""

from __future__ import annotations

import argparse
import io
import json
import zipfile
from pathlib import Path

from databricks.sdk import WorkspaceClient

ROOT = Path(__file__).resolve().parents[1]
LOCAL = ROOT / "data" / "landing"
MANIFEST = ROOT / "data" / ".uploaded.json"


def iter_files():
    """Yield (relative_path, mtime, loader) for every file, expanding PECD zips into CSVs."""
    for p in sorted(LOCAL.rglob("*")):
        if not p.is_file():
            continue
        rel, mtime = p.relative_to(LOCAL), p.stat().st_mtime
        if p.suffix == ".zip":
            with zipfile.ZipFile(p) as z:
                names = [n for n in z.namelist() if n.lower().endswith(".csv")]
            for name in names:
                yield rel.parent / Path(name).name, mtime, (lambda p=p, n=name: zipfile.ZipFile(p).read(n))
        else:
            yield rel, mtime, p.read_bytes


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--volume", default="/Volumes/energy/raw/landing")
    args = ap.parse_args()

    seen = json.loads(MANIFEST.read_text()) if MANIFEST.exists() else {}
    w = WorkspaceClient()
    n = 0
    for rel, mtime, load in iter_files():
        key = rel.as_posix()
        if seen.get(key) == mtime:
            continue
        w.files.upload(f"{args.volume}/{key}", io.BytesIO(load()), overwrite=True)
        seen[key] = mtime
        n += 1
    MANIFEST.write_text(json.dumps(seen, indent=0))
    print(f"uploaded {n} files to {args.volume}")


if __name__ == "__main__":
    main()
