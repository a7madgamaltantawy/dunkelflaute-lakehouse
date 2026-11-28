"""Load config/zones.yml from anywhere in the repo (local runs, Databricks workspace files)."""

from __future__ import annotations

from pathlib import Path

import yaml


def repo_root(start: Path | None = None) -> Path:
    p = (start or Path(__file__)).resolve()
    for parent in [p, *p.parents]:
        if (parent / "config" / "zones.yml").exists():
            return parent
    raise FileNotFoundError("config/zones.yml not found above " + str(p))


def load(start: Path | None = None) -> dict:
    cfg = yaml.safe_load((repo_root(start) / "config" / "zones.yml").read_text())
    cfg["pecd_to_zone"] = {}
    for z in cfg["zones"]:
        for key in ("pecd_on", "pecd_off"):
            if z.get(key):
                cfg["pecd_to_zone"][z[key]] = z["zone"]
    cfg["eic_to_zone"] = {z["eic"]: z["zone"] for z in cfg["zones"]}
    return cfg
