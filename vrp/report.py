"""Tabel, ekspor Excel, dan peta dari hasil skenario (data JSON yang sama dengan riwayat)."""
from __future__ import annotations

import io
import json

import folium
import pandas as pd
from openpyxl.styles import Alignment, Font, PatternFill

from .basemap import add_basemap
from .distance import road_path

COLORS = [
    "#FF4500", "#4682B4", "#E6B800", "#1F3A52", "#2F9BE8", "#FF8C5A", "#A82D00", "#9C7C00",
]


def comparison_table(run: dict) -> pd.DataFrame:
    rows = []
    for name, result in run["results"].items():
        s = result["summary"]
        rows.append(
            {
                "Algoritma": name + (" (terbaik)" if name == run["best"] else ""),
                "Penghalus": "Local search" if s.get("smoothed") else "-",
                "Biaya sebelum penghalus (Rp)": s["cost_before_smoothing"],
                "Biaya akhir (Rp)": s["total_cost"],
                "Trip": s["trips"],
                "Jarak (km)": s["total_km"],
                "Palet terangkut": s["pallets_served"],
                "Palet tertinggal": s["pallets_unserved"],
                "Isi slot palet (%)": round(100 * s["pallet_utilization"], 1),
                "Waktu hitung (detik)": s["seconds"],
                "Audit": "Lulus" if not result["audit"] else f"{len(result['audit'])} pelanggaran",
            }
        )
    return pd.DataFrame(rows)


def daily_fleet_table(result: dict) -> pd.DataFrame:
    """Jumlah unit tiap jenis truk dan jumlah trip pada setiap hari yang dipakai."""
    kinds = list(result["summary"]["trips_by_type"])
    rows = []
    for day in sorted({t["day"] for t in result["trips"]}):
        trips = [t for t in result["trips"] if t["day"] == day]
        rows.append(
            {
                "Hari": trips[0]["day_name"],
                **{f"Unit {kind}": len({t["unit"] for t in trips if t["vehicle_type"] == kind}) for kind in kinds},
                "Trip": len(trips),
                "Palet": sum(t["pallets"] for t in trips),
            }
        )
    return pd.DataFrame(rows)


def trip_table(result: dict) -> pd.DataFrame:
    return pd.DataFrame(
        [
            {
                "Trip": t["trip"],
                "Hari": t["day_name"],
                "Kendaraan": t["vehicle_type"],
                "Unit": t["unit"],
                "Berangkat": t["departure"],
                "Kembali": t["return"],
                "Rute": " → ".join(["Depot", *[s["supplier"] for s in t["stops"]], "Depot"]),
                "Palet": f"{t['pallets']}/{t['slots']}",
                "Muatan (kg)": t["kg"],
                "Jarak (km)": t["km"],
                "Sewa (Rp)": t["rent"],
                "Biaya jarak (Rp)": t["distance_cost"],
                "Tenaga angkut (Rp)": t["helper_cost"],
                "Total (Rp)": t["cost"],
            }
            for t in result["trips"]
        ]
    )


def material_table(result: dict) -> pd.DataFrame:
    return pd.DataFrame(
        [
            {
                "Trip": t["trip"],
                "Hari": t["day_name"],
                "Kendaraan": t["vehicle_type"],
                "Unit": t["unit"],
                "Urutan": order,
                "Supplier": s["supplier"],
                "Jam tiba": s["arrival"],
                "Material": m["material"],
                "Palet": m["pallets"],
                "Berat (kg)": m["kg"],
            }
            for t in result["trips"]
            for order, s in enumerate(t["stops"], start=1)
            for m in s["materials"]
        ]
    )


def unserved_table(result: dict) -> pd.DataFrame:
    return pd.DataFrame(result["unserved"], columns=["material", "supplier", "pallets", "kg"]).rename(
        columns={"material": "Material", "supplier": "Supplier", "pallets": "Palet", "kg": "Berat (kg)"}
    )


def excel_bytes(run: dict, name: str) -> bytes:
    result = run["results"][name]
    s, settings, demand = result["summary"], run["settings"], run["demand"]
    rows = [
        ("Algoritma", name),
        ("Penghalus", "Local search" if s.get("smoothed") else "Tidak dipakai"),
        ("Sumber jarak", settings["distance_source"]),
        ("Material diminta", demand["materials"]),
        ("Supplier", demand["suppliers"]),
        ("Total kebutuhan (kg)", demand["kg"]),
        ("Total palet", demand["pallets"]),
        ("Ukuran palet (cm)", f"{settings['pallet_length_cm']:g} x {settings['pallet_width_cm']:g}"),
        ("Hari kerja per minggu", settings["days_per_week"]),
        ("Tenaga angkut per trip", settings["helpers_per_trip"]),
        ("Total biaya (Rp)", s["total_cost"]),
        ("  Sewa (Rp)", s["rent_cost"]),
        ("  Jarak (Rp)", s["distance_cost"]),
        ("  Tenaga angkut (Rp)", s["helper_cost"]),
        ("Total jarak (km)", s["total_km"]),
        ("Jumlah trip", s["trips"]),
        *[(f"Trip {kind}", count) for kind, count in s["trips_by_type"].items()],
        *[(f"Unit dipakai {kind}", count) for kind, count in s["units_used"].items()],
        ("Palet terangkut", s["pallets_served"]),
        ("Palet tertinggal", s["pallets_unserved"]),
        ("Audit", "Lulus" if not result["audit"] else "; ".join(result["audit"])),
    ]
    sheets = {
        "Ringkasan": pd.DataFrame(rows, columns=["Keterangan", "Nilai"]),
        "Truk per Hari": daily_fleet_table(result),
        "Jadwal Trip": trip_table(result),
        "Detail Material": material_table(result),
        "Tidak Terangkut": unserved_table(result),
    }
    buffer = io.BytesIO()
    with pd.ExcelWriter(buffer, engine="openpyxl") as writer:
        for title, frame in sheets.items():
            frame.to_excel(writer, sheet_name=title, index=False)
            sheet = writer.sheets[title]
            for column in sheet.columns:
                width = max(len(str(cell.value or "")) for cell in column)
                sheet.column_dimensions[column[0].column_letter].width = min(max(width + 2, 10), 70)
                for cell in column[1:]:
                    if isinstance(cell.value, (int, float)):
                        cell.number_format = "#,##0" if float(cell.value).is_integer() else "#,##0.0"
                    cell.alignment = Alignment(vertical="top")
            for cell in sheet[1]:
                cell.fill = PatternFill("solid", fgColor="4682B4")
                cell.font = Font(bold=True, color="FFFFFF")
            sheet.freeze_panes = "A2"
    return buffer.getvalue()


def embeddable(html: str) -> str:
    """Bungkus peta untuk st.iframe.

    Peta dasar vektor tidak jalan di iframe tanpa alamat (srcdoc), jadi halamannya dimuat lewat blob URL.
    """
    page = json.dumps(html).replace("</", "<\/")
    return ("<!DOCTYPE html><script>"
            f"location.replace(URL.createObjectURL(new Blob([{page}], {{type: 'text/html;charset=utf-8'}})));"
            "</script>")


def route_map(run: dict, trips: list[dict]) -> str:
    """Peta HTML untuk trip terpilih. Trip dengan rute sama digambar sekali (disebut di tooltip)."""
    points = {loc["name"]: (loc["lat"], loc["lon"]) for loc in run["locations"]}
    depot = run["locations"][0]["name"]
    fmap = folium.Map(location=points[depot], zoom_start=11, control_scale=True, tiles=None)
    add_basemap(fmap)
    routes: dict[tuple, list[dict]] = {}
    for trip in trips:
        routes.setdefault(tuple(s["supplier"] for s in trip["stops"]), []).append(trip)

    drawn = [points[depot]]
    for number, (stops, group) in enumerate(routes.items()):
        color = COLORS[number % len(COLORS)]
        path = road_path([points[depot], *[points[s] for s in stops], points[depot]])
        drawn += path
        label = " → ".join(["Depot", *stops, "Depot"])
        listed = "<br>".join(
            f"Trip {t['trip']}: {t['day_name']} {t['departure']}, {t['vehicle_type']} unit {t['unit']}, "
            f"{t['pallets']} palet" for t in group[:8]
        )
        if len(group) > 8:
            listed += f"<br>... dan {len(group) - 8} trip lain"
        layer = folium.FeatureGroup(
            name=f'<span style="color:{color}">&#9632;</span> {label} ({len(group)} trip)'
        )
        folium.PolyLine(
            path, color=color, weight=4, opacity=0.8,
            tooltip=f"<b>{label}</b> ({group[0]['km']:.1f} km)<br>{listed}",
        ).add_to(layer)
        layer.add_to(fmap)

    visited = {s["supplier"] for t in trips for s in t["stops"]}
    for location in run["locations"][1:]:
        name = location["name"]
        folium.CircleMarker(
            points[name], radius=11, color="#F5F5DC", weight=2, fill=True, fill_opacity=1,
            fill_color="#1F3A52" if name in visited else "#A7B1BA", tooltip=name,
        ).add_to(fmap)
        folium.Marker(
            points[name], tooltip=name,
            icon=folium.DivIcon(
                icon_size=(22, 22), icon_anchor=(11, 11),
                html=f'<div style="font:700 11px/22px Arial;color:#F5F5DC;text-align:center">{name.split()[-1]}</div>',
            ),
        ).add_to(fmap)
    folium.Marker(points[depot], tooltip="Depot", icon=folium.Icon(color="red", icon="home")).add_to(fmap)
    fmap.fit_bounds(drawn, padding=(25, 25))
    folium.LayerControl(collapsed=True).add_to(fmap)
    return fmap.get_root().render()
