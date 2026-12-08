"""Riwayat simulasi: satu folder per simulasi di dalam folder riwayat/."""
from __future__ import annotations

import json
import re
from datetime import datetime
from pathlib import Path

import pandas as pd

from .data import ROOT
from .report import excel_bytes

HISTORY = ROOT / "riwayat"


def save(run: dict, demand: pd.DataFrame, title: str) -> Path:
    now = datetime.now()
    slug = re.sub(r"[^A-Za-z0-9]+", "-", title).strip("-").lower()[:40] or "simulasi"
    folder = HISTORY / f"{now:%Y%m%d-%H%M%S}_{slug}"
    suffix = 2
    while folder.exists():
        folder = HISTORY / f"{now:%Y%m%d-%H%M%S}_{slug}-{suffix}"
        suffix += 1
    folder.mkdir(parents=True)
    run = {**run, "title": title, "created": now.isoformat(timespec="seconds")}
    (folder / "simulasi.json").write_text(json.dumps(run, ensure_ascii=False), encoding="utf-8")
    demand[demand["kg"] > 0][["material", "supplier", "kg", "kg_per_pallet"]].rename(
        columns={"material": "Material", "supplier": "Titik Lokasi", "kg": "Kebutuhan (kg)",
                 "kg_per_pallet": "Qty/Pallet"}
    ).to_excel(folder / "kebutuhan.xlsx", sheet_name="Kebutuhan", index=False)
    for name in run["results"]:
        file = folder / f"hasil_{re.sub(r'[^A-Za-z]+', '_', name).lower()}.xlsx"
        file.write_bytes(excel_bytes(run, name))
    return folder


def entries() -> list[tuple[Path, dict]]:
    """Semua simulasi tersimpan, terbaru dulu."""
    found = []
    for file in sorted(HISTORY.glob("*/simulasi.json"), reverse=True):
        try:
            found.append((file.parent, json.loads(file.read_text(encoding="utf-8"))))
        except (OSError, ValueError):
            continue
    return found
