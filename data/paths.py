"""
Varsha: where files live.

  data/reference/   committed. Official boundaries, panchayats, soils, station maps.
  data/processed/   committed. Compact, model-ready data built from real sources.
  cache             NOT committed. Raw downloads (several GB when training).
                    Set VARSHA_CACHE_DIR to move it, for example off a synced folder.
"""

from __future__ import annotations

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CONFIG_DIR = ROOT / "config"
REFERENCE_DIR = ROOT / "data" / "reference"
PROCESSED_DIR = ROOT / "data" / "processed"
MODEL_DIR = ROOT / "artifacts" / "models"


def cache_dir(*parts: str) -> Path:
    """Raw-download cache folder (created on first use)."""
    base = Path(os.environ.get("VARSHA_CACHE_DIR") or ROOT / "data" / "cache")
    path = base.joinpath(*parts)
    path.mkdir(parents=True, exist_ok=True)
    return path
