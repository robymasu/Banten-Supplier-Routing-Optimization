"""Membaca Dataset SC (data kebutuhan dan kendaraan) dan kebutuhan mingguan dari logistik."""
from __future__ import annotations

import io
import math
from dataclasses import dataclass
from datetime import datetime, time
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
DATASET = ROOT / "Dataset SC.xlsx"

DEMAND_COLUMN = "Kebutuhan (kg)"


@dataclass(frozen=True)
class VehicleType:
    name: str
    length_cm: float
    width_cm: float
    height_cm: float
    capacity_kg: float
    base_fee: float
    fee_per_km: float
    helper_fee: float

    def pallet_slots(self, pallet_length_cm: float, pallet_width_cm: float) -> int:
        """Jumlah palet yang muat di lantai box (tanpa ditumpuk, satu orientasi, boleh diputar)."""
        a, b = pallet_length_cm, pallet_width_cm
        return max(
            int(self.length_cm // a) * int(self.width_cm // b),
            int(self.length_cm // b) * int(self.width_cm // a),
        )


def _minutes(value) -> int:
    """Jam operasional (pecahan hari Excel, time, atau teks) menjadi menit sejak 00:00."""
    if isinstance(value, (time, datetime)):
        return value.hour * 60 + value.minute
    if isinstance(value, (int, float)) and not pd.isna(value):
        return int(round(float(value) * 24 * 60))
    parsed = pd.to_datetime(str(value))
    return parsed.hour * 60 + parsed.minute


def load_vehicle_types(path=DATASET) -> list[VehicleType]:
    frame = pd.read_excel(path, sheet_name="Kendaraan").dropna(subset=["Jenis Kendaraan"])
    return [
        VehicleType(
            name=str(row["Jenis Kendaraan"]).strip(),
            length_cm=float(row["Panjang Box (cm)"]),
            width_cm=float(row["Lebar Box (cm)"]),
            height_cm=float(row["Tinggi Box (cm)"]),
            capacity_kg=float(row["Kapasitas Berat (kg)"]),
            base_fee=float(row["Harga Sewa Awal"]),
            fee_per_km=float(row["Harga Tempuh Perkm"]),
            helper_fee=float(row["Harga Tenaga Angkut (orang)"]),
        )
        for _, row in frame.iterrows()
    ]


def load_master(path=DATASET) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Sheet kebutuhan menjadi (lokasi, material). Baris lokasi pertama selalu depot."""
    raw = pd.read_excel(path, sheet_name="EAS")
    raw["Titik Lokasi"] = raw["Titik Lokasi"].astype(str).str.strip()
    raw = raw[raw["Titik Lokasi"].ne("nan")].copy()
    for column in ["Lat", "Long", "Qty/Pallet", "Kapasitas Angkut"]:
        raw[column] = pd.to_numeric(raw[column], errors="coerce")

    errors = []
    is_depot = raw["Titik Lokasi"].str.casefold().eq("depot")
    if is_depot.sum() != 1:
        errors.append("Data kebutuhan harus punya tepat satu baris Depot.")
    if raw[["Lat", "Long"]].isna().any().any():
        errors.append("Ada Lat/Long yang kosong atau bukan angka.")
    materials = raw[~is_depot].copy()
    materials["Material"] = materials["Material"].astype(str).str.strip()
    if materials["Material"].duplicated().any():
        duplicated = sorted(materials.loc[materials["Material"].duplicated(), "Material"].unique())
        errors.append(f"Kode material ganda: {', '.join(duplicated)}")
    bad_pallet = materials.loc[~materials["Qty/Pallet"].gt(0), "Material"]
    if len(bad_pallet):
        errors.append(f"Qty/Pallet harus > 0: {', '.join(bad_pallet)}")
    if errors:
        raise ValueError("\n".join(errors))

    ordered = pd.concat([raw[is_depot], materials])
    locations = ordered.drop_duplicates("Titik Lokasi").reset_index(drop=True)
    locations = pd.DataFrame(
        {
            "name": locations["Titik Lokasi"],
            "address": locations["Alamat Gudang"].astype(str),
            "lat": locations["Lat"],
            "lon": locations["Long"],
            "open": locations["Start Operasional"].map(_minutes),
            "close": locations["End Operasional"].map(_minutes),
        }
    )

    materials = pd.DataFrame(
        {
            "material": materials["Material"],
            "supplier": materials["Titik Lokasi"],
            "packaging": materials["Kemasan"].fillna("-").astype(str),
            "kg_per_pallet": materials["Qty/Pallet"].astype(float),
            "baseline_kg": materials["Kapasitas Angkut"].fillna(0).astype(float),
        }
    ).reset_index(drop=True)
    return locations, materials


def far_locations(locations: pd.DataFrame, max_km: float = 100) -> list[str]:
    """Supplier yang koordinatnya mencurigakan (jauh sekali dari depot)."""
    lat0, lon0 = locations.at[0, "lat"], locations.at[0, "lon"]
    far = []
    for _, row in locations.iloc[1:].iterrows():
        dx = (row["lon"] - lon0) * 111.32 * math.cos(math.radians(lat0))
        dy = (row["lat"] - lat0) * 110.57
        if math.hypot(dx, dy) > max_km:
            far.append(f"{row['name']} ({row['lat']}, {row['lon']})")
    return far


def baseline_demand(materials: pd.DataFrame) -> pd.DataFrame:
    demand = materials.copy()
    demand["kg"] = demand["baseline_kg"]
    return demand


def read_weekly_demand(file, materials: pd.DataFrame) -> pd.DataFrame:
    """Excel kebutuhan mingguan: kolom 'Material' dan 'Kebutuhan (kg)' (atau 'Kapasitas Angkut').

    Baris dengan kebutuhan kosong/0 berarti material itu tidak diambil minggu ini.
    """
    book = pd.ExcelFile(file)
    for sheet in book.sheet_names:
        frame = book.parse(sheet)
        frame.columns = [str(c).strip() for c in frame.columns]
        kg_column = next((c for c in (DEMAND_COLUMN, "Kapasitas Angkut") if c in frame.columns), None)
        if "Material" in frame.columns and kg_column:
            break
    else:
        raise ValueError(f"Tidak ada sheet dengan kolom 'Material' dan '{DEMAND_COLUMN}'.")

    frame = frame[frame["Material"].notna()].copy()
    frame["Material"] = frame["Material"].astype(str).str.strip().str.upper()
    kg = pd.to_numeric(frame[kg_column], errors="coerce")
    not_number = frame.loc[kg.isna() & frame[kg_column].notna(), "Material"]
    if len(not_number):
        raise ValueError(f"Kebutuhan bukan angka pada material: {', '.join(not_number)}")
    frame["kg"] = kg.fillna(0)
    if frame["kg"].lt(0).any():
        raise ValueError("Kebutuhan tidak boleh negatif.")

    known = materials.assign(key=materials["material"].str.upper())
    unknown = sorted(set(frame["Material"]) - set(known["key"]))
    if unknown:
        raise ValueError(f"Material tidak ada di data master: {', '.join(unknown)}")
    totals = frame.groupby("Material")["kg"].sum()
    demand = known.copy()
    demand["kg"] = demand["key"].map(totals).fillna(0.0)
    return demand.drop(columns="key")


def demand_template(materials: pd.DataFrame) -> bytes:
    """Template Excel kebutuhan mingguan untuk diisi tim logistik."""
    frame = pd.DataFrame(
        {
            "Material": materials["material"],
            "Titik Lokasi": materials["supplier"],
            "Qty/Pallet": materials["kg_per_pallet"],
            "Referensi baseline (kg)": materials["baseline_kg"],
            DEMAND_COLUMN: None,
        }
    )
    buffer = io.BytesIO()
    with pd.ExcelWriter(buffer, engine="openpyxl") as writer:
        frame.to_excel(writer, sheet_name="Kebutuhan", index=False)
        sheet = writer.sheets["Kebutuhan"]
        for letter, width in zip("ABCDE", (12, 18, 13, 24, 18)):
            sheet.column_dimensions[letter].width = width
        sheet.freeze_panes = "A2"
    return buffer.getvalue()
