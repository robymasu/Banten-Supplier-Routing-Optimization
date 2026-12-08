"""Web simulasi optimasi rute penjemputan bahan baku. Jalankan: py -3.12 -m streamlit run app.py"""
from __future__ import annotations

import hashlib
import math

import altair as alt
import pandas as pd
import streamlit as st

from vrp import history, report
from vrp.algorithms import ALGORITHMS, EFFORT, SMOOTHED
from vrp.data import (
    DATASET, DEMAND_COLUMN, baseline_demand, demand_template, far_locations, load_master,
    load_vehicle_types, read_weekly_demand,
)
from vrp.problem import Settings
from vrp.solve import DAY_NAMES, run_scenario

st.set_page_config(page_title="Optimasi Rute Supplier", page_icon="🚚", layout="wide")


@st.cache_data
def load_dataset(modified: float):
    locations, materials = load_master()
    return locations, materials, load_vehicle_types()


def rupiah(value) -> str:
    return "Rp " + f"{value:,.0f}".replace(",", ".")


def convergence_chart(best_costs: list, averages: list | None):
    """Biaya terbaik dan rata-rata per iterasi dalam satu grafik, dengan titik pada hasil terbaik.

    Sumbu Y mengikuti rentang datanya (tidak mulai dari nol).
    """
    series = {"Terbaik sejauh ini": (best_costs, "#4682B4")}
    if averages:
        series["Rata-rata per iterasi"] = (averages, "#FF4500")
    data = pd.DataFrame(
        [
            {"Iterasi": number, "Biaya (Rp)": value, "Garis": label}
            for label, (values, _) in series.items()
            for number, value in enumerate(values, start=1)
        ]
    ).dropna()
    x = alt.X("Iterasi:Q", scale=alt.Scale(nice=False))
    y = alt.Y(
        "Biaya (Rp):Q", scale=alt.Scale(zero=False, padding=16),
        axis=alt.Axis(labelExpr="replace(format(datum.value, ',.0f'), /,/g, '.')"),
    )
    tooltip = ["Garis", "Iterasi", alt.Tooltip("Biaya (Rp):Q", format=",.0f")]
    lines = alt.Chart(data).mark_line(strokeWidth=2).encode(
        x=x, y=y, tooltip=tooltip,
        color=alt.Color(
            "Garis:N", legend=alt.Legend(title=None, orient="top"),
            scale=alt.Scale(domain=list(series), range=[color for _, color in series.values()]),
        ),
    )

    lowest = min(best_costs)
    first = best_costs.index(lowest) + 1  # iterasi pertama yang mencapai biaya terbaik
    best = alt.Chart(pd.DataFrame([{"Iterasi": first, "Biaya (Rp)": lowest, "Garis": "Hasil terbaik"}]))
    point = best.mark_point(size=160, filled=True, color="#FFD700", stroke="#1F3A52", strokeWidth=2, opacity=1)
    # label di kiri titik jika titiknya di paruh kanan, supaya tidak terpotong
    left_side = first > len(best_costs) / 2
    label = best.mark_text(
        align="right" if left_side else "left", dx=-10 if left_side else 10, dy=-12,
        color="#1F3A52", fontSize=13, fontWeight="bold",
    ).encode(x=x, y=y, text=alt.value(f"Terbaik {rupiah(lowest)} (iterasi {first})"))
    st.altair_chart(lines + point.encode(x=x, y=y, tooltip=tooltip) + label, width="stretch")


def show_run(run: dict, key: str):
    """Tampilan hasil, dipakai untuk simulasi baru maupun riwayat."""
    demand, settings = run["demand"], run["settings"]
    best = run["results"][run["best"]]["summary"]
    st.caption(
        f"{demand['materials']} material · {demand['suppliers']} supplier · {demand['kg']:,.0f} kg · "
        f"{demand['pallets']} palet · {settings['distance_source']} · "
        + " · ".join(f"{f['name']}: maks {f['max_units']} unit" for f in settings["fleet"])
    )
    columns = st.columns(4)
    columns[0].metric("Algoritma terbaik", run["best"])
    columns[1].metric("Total biaya per minggu", rupiah(best["total_cost"]))
    columns[2].metric("Trip", best["trips"], f"{best['total_km']:,.0f} km", delta_color="off")
    columns[3].metric("Palet terangkut", f"{best['pallets_served']}/{demand['pallets']}")
    if best["pallets_unserved"]:
        st.error(
            f"Armada tidak cukup: {best['pallets_unserved']} palet tidak terangkut dalam "
            f"{settings['days_per_week']} hari. Tambah unit, hari kerja, atau aktifkan jenis truk lain."
        )

    st.subheader("Perbandingan algoritma")
    st.dataframe(report.comparison_table(run), hide_index=True, width="stretch")

    st.subheader("Hasil per algoritma")
    names = list(run["results"])
    name = st.segmented_control(
        "Algoritma", names, default=run["best"], key=f"{key}-algorithm", label_visibility="collapsed"
    )
    if name not in names:
        name = run["best"]
    result = run["results"][name]
    summary = result["summary"]
    smoothed = summary.get("smoothed", False)
    st.markdown(f"#### {name}" + (" + Local Search" if smoothed else ""))
    columns = st.columns(4)
    saving = summary["cost_before_smoothing"] - summary["total_cost"]
    columns[0].metric(
        "Biaya akhir", rupiah(summary["total_cost"]),
        f"hemat {rupiah(saving)} dari penghalus" if smoothed and saving > 0 else None, delta_color="off",
    )
    columns[1].metric("Trip", summary["trips"])
    columns[2].metric("Jarak", f"{summary['total_km']:,.0f} km")
    columns[3].metric("Palet terangkut", f"{summary['pallets_served']}/{demand['pallets']}")
    if result["audit"]:
        st.error("Audit menemukan pelanggaran:\n\n- " + "\n- ".join(result["audit"]))
    st.markdown("**Truk yang harus disiapkan per hari**")
    st.dataframe(report.daily_fleet_table(result), hide_index=True, width="stretch")
    # riwayat lama menyimpan penalti palet tertinggal di atas biaya (kelipatan 1e10)
    best_costs = [value % 1e10 for value in result["history"]]
    if len(best_costs) > 1:
        st.markdown("**Grafik konvergensi** (sebelum penghalus)")
        convergence_chart(best_costs, result.get("history_average"))

    key = f"{key}-{name}"
    st.markdown("**Peta rute**")
    left, middle, right = st.columns(3)
    days = sorted({t["day"] for t in result["trips"]})
    day = left.selectbox("Hari", ["Semua", *[DAY_NAMES[d] for d in days]], key=f"{key}-day")
    trips = [t for t in result["trips"] if day == "Semua" or t["day_name"] == day]
    units = sorted({(t["vehicle_type"], t["unit"]) for t in trips})
    unit = middle.selectbox(
        "Kendaraan", ["Semua", *[f"{kind} · unit {number}" for kind, number in units]], key=f"{key}-unit"
    )
    trips = [t for t in trips if unit == "Semua" or f"{t['vehicle_type']} · unit {t['unit']}" == unit]
    number = right.selectbox("Trip", ["Semua", *[t["trip"] for t in trips]], key=f"{key}-trip")
    trips = [t for t in trips if number == "Semua" or t["trip"] == number]
    if trips:
        with st.spinner("Menggambar rute jalan (pertama kali bisa agak lama)..."):
            st.iframe(report.embeddable(report.route_map(run, trips)), height=560)
        st.markdown("**Jadwal trip**")
        st.dataframe(report.trip_table({"trips": trips}), hide_index=True, width="stretch")
        st.markdown("**Detail material**")
        st.dataframe(report.material_table({"trips": trips}), hide_index=True, width="stretch")
    else:
        st.info("Tidak ada trip untuk pilihan ini.")
    st.markdown("**Tidak terangkut**")
    if result["unserved"]:
        st.dataframe(report.unserved_table(result), hide_index=True, width="stretch")
    else:
        st.success("Semua palet terangkut.")
    st.download_button(
        f"Unduh Excel ({name})", report.excel_bytes(run, name),
        file_name=f"hasil_{name.replace(' ', '_').lower()}.xlsx", key=f"{key}-download",
    )


def pick_materials(demand: pd.DataFrame, token: str) -> pd.DataFrame:
    """Pilih supplier (klik nyala/mati) lalu material. Mengembalikan kebutuhan sesuai pilihan.

    Centang dan angka yang diubah disimpan per material, jadi tidak hilang saat pilihan supplier berganti.
    """
    suppliers = list(dict.fromkeys(demand["supplier"]))
    with_demand = [s for s in suppliers if demand.loc[demand["supplier"] == s, "kg"].sum() > 0]
    key = f"sup-{token}"
    if key not in st.session_state:
        st.session_state[key] = st.session_state.get(f"keep-{key}", with_demand)

    def choose(values):
        st.session_state[key] = values

    left, middle, right = st.columns([6, 1, 1], vertical_alignment="bottom")
    left.markdown("**Supplier yang diambil** (klik untuk memilih atau membatalkan)")
    middle.button("Pilih semua", on_click=choose, args=(suppliers,), width="stretch")
    right.button("Kosongkan", on_click=choose, args=([],), width="stretch")
    chosen = st.pills("Supplier yang diambil", suppliers, selection_mode="multi", key=key,
                      label_visibility="collapsed")
    st.session_state[f"keep-{key}"] = list(chosen)

    changes = st.session_state.setdefault(f"changes-{token}", {})  # material -> (angkut, kg)
    table = pd.DataFrame(
        {
            "Angkut": [changes.get(m, (kg > 0, kg))[0] for m, kg in zip(demand["material"], demand["kg"])],
            "Material": demand["material"],
            "Supplier": demand["supplier"],
            "Kg per palet": demand["kg_per_pallet"],
            DEMAND_COLUMN: [changes.get(m, (kg > 0, kg))[1] for m, kg in zip(demand["material"], demand["kg"])],
        }
    )

    with st.expander("Pilih material dan ubah jumlahnya"):
        if not chosen:
            st.info("Belum ada supplier yang dipilih.")
        else:
            st.caption("Hanya material dari supplier terpilih yang tampil. Material diangkut jika dicentang "
                       "dan kebutuhannya lebih dari 0 kg.")
            # Isi awal editor harus tetap selama pilihan supplier sama, supaya ketikan tidak ter-reset.
            editor = f"editor-{token}-" + "|".join(s for s in suppliers if s in chosen)
            if editor not in st.session_state or st.session_state.get("editor-id") != editor:
                st.session_state["editor-id"] = editor
                st.session_state["editor-rows"] = table[table["Supplier"].isin(chosen)].reset_index(drop=True)
            edited = st.data_editor(
                st.session_state["editor-rows"], hide_index=True, width="stretch", key=editor,
                disabled=["Material", "Supplier", "Kg per palet"],
                column_config={DEMAND_COLUMN: st.column_config.NumberColumn(min_value=0, step=1)},
            )
            for material, include, kg in zip(edited["Material"], edited["Angkut"], edited[DEMAND_COLUMN]):
                changes[material] = (bool(include), 0.0 if pd.isna(kg) else float(kg))

    result = demand.copy()
    result["kg"] = [
        changes.get(m, (kg > 0, kg))[1] if supplier in chosen and changes.get(m, (kg > 0, kg))[0] else 0.0
        for m, supplier, kg in zip(demand["material"], demand["supplier"], demand["kg"])
    ]
    return result


def new_simulation():
    locations, materials, vehicles = load_dataset(DATASET.stat().st_mtime)
    far = far_locations(locations)
    if far:
        st.warning("Koordinat mencurigakan (lebih dari 100 km dari depot): " + ", ".join(far))

    st.subheader("1. Kebutuhan yang diangkut")
    source = st.radio("Sumber", ["Baseline", "Upload Excel mingguan"], horizontal=True,
                      label_visibility="collapsed")
    demand, token, title_default = baseline_demand(materials), "baseline", "Baseline"
    if source == "Upload Excel mingguan":
        st.download_button("Unduh template kebutuhan", demand_template(materials),
                           file_name="template_kebutuhan_mingguan.xlsx")
        file = st.file_uploader("Excel kebutuhan mingguan dari logistik", type=["xlsx", "xlsm"])
        if file is None:
            st.info(f"Isi kolom '{DEMAND_COLUMN}' pada template, lalu upload di sini.")
            return
        try:
            demand = read_weekly_demand(file, materials)
        except ValueError as error:
            st.error(str(error))
            return
        token = hashlib.sha1(file.getvalue()).hexdigest()[:10]
        title_default = file.name.rsplit(".", 1)[0]

    demand = pick_materials(demand, token)

    st.subheader("2. Armada")
    columns = st.columns(len(vehicles))
    fleet_choice = []
    for column, vehicle in zip(columns, vehicles):
        with column.container(border=True):
            enabled = st.toggle(vehicle.name, value=True, key=f"on-{vehicle.name}")
            units = st.number_input("Maksimal unit", 1, 100, 10, disabled=not enabled, key=f"max-{vehicle.name}")
            st.caption(
                f"Box {vehicle.length_cm:g}×{vehicle.width_cm:g} cm · {vehicle.capacity_kg:,.0f} kg · "
                f"sewa {rupiah(vehicle.base_fee)} · {rupiah(vehicle.fee_per_km)}/km · "
                f"tenaga angkut {rupiah(vehicle.helper_fee)}/orang"
            )
            if enabled:
                fleet_choice.append((vehicle, int(units)))

    st.subheader("3. Pengaturan")
    algorithms = st.multiselect("Algoritma", list(ALGORITHMS), default=list(ALGORITHMS))
    left, middle, right = st.columns(3)
    effort = left.select_slider("Kedalaman pencarian", list(EFFORT), value="Sedang")
    smoothed = middle.multiselect("Pakai penghalus (local search) untuk", list(ALGORITHMS), default=list(SMOOTHED))
    seed = right.number_input("Seed acak", 0, 10_000, 42)
    with st.expander("Asumsi operasional"):
        a, b, c = st.columns(3)
        settings = Settings(
            pallet_length_cm=a.number_input("Panjang palet (cm)", 50, 200, 120),
            pallet_width_cm=a.number_input("Lebar palet (cm)", 50, 200, 100),
            days_per_week=b.number_input("Hari kerja per minggu", 1, 7, 5),
            helpers_per_trip=b.number_input("Tenaga angkut per trip (orang)", 0, 5, 1),
            speed_kmph=c.number_input("Kecepatan rata-rata (km/jam)", 10, 80, 30),
            service_minutes=c.number_input("Waktu muat per supplier (menit)", 10, 240, 60),
            turnaround_minutes=c.number_input("Bongkar di depot antar trip (menit)", 0, 180, 30),
        )

    active = demand[demand["kg"] > 0]
    pallets = sum(math.ceil(kg / per - 1e-9) for kg, per in zip(active["kg"], active["kg_per_pallet"]))
    slots = ", ".join(
        f"{v.name}: {v.pallet_slots(settings.pallet_length_cm, settings.pallet_width_cm)} palet"
        for v, _ in fleet_choice
    )
    st.info(
        f"**{len(active)} material · {active['supplier'].nunique()} supplier · "
        f"{active['kg'].sum():,.0f} kg · {pallets} palet**  \nKapasitas per trip: {slots or '-'}"
    )

    title = st.text_input("Nama simulasi", title_default, key=f"title-{token}")
    ready = bool(len(active) and fleet_choice and algorithms)
    if not ready:
        st.warning("Pilih minimal satu material, satu jenis kendaraan, dan satu algoritma.")
    if st.button("Jalankan optimasi", type="primary", disabled=not ready):
        bar = st.progress(0.0, "Menyiapkan jarak...")
        try:
            run = run_scenario(
                demand, fleet_choice, settings, algorithms, effort=effort, seed=int(seed), smoothed=smoothed,
                progress=lambda fraction, text: bar.progress(min(fraction, 1.0), text), locations=locations,
            )
        except ValueError as error:
            bar.empty()
            st.error(str(error))
            return
        folder = history.save(run, demand, title)
        bar.empty()
        st.session_state["last_run"] = (folder.name, run)

    if "last_run" in st.session_state:
        folder, run = st.session_state["last_run"]
        st.divider()
        st.subheader("Hasil")
        st.success(f"Tersimpan di riwayat/{folder}")
        show_run(run, "new")


def history_page():
    saved = history.entries()
    if not saved:
        st.info("Belum ada riwayat. Jalankan simulasi dulu.")
        return
    rows = []
    for folder, run in saved:
        summary = run["results"][run["best"]]["summary"]
        rows.append(
            {
                "Waktu": run["created"].replace("T", " "),
                "Nama": run["title"],
                "Material": run["demand"]["materials"],
                "Supplier": run["demand"]["suppliers"],
                "Palet": run["demand"]["pallets"],
                "Armada": ", ".join(f"{f['name'].split('(')[-1].rstrip(')')} ≤{f['max_units']}"
                                    for f in run["settings"]["fleet"]),
                "Algoritma terbaik": run["best"],
                "Biaya (Rp)": summary["total_cost"],
                "Trip": summary["trips"],
                "Tertinggal": summary["pallets_unserved"],
            }
        )
    st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")
    index = st.selectbox(
        "Buka simulasi", range(len(saved)),
        format_func=lambda i: f"{rows[i]['Waktu']} — {rows[i]['Nama']}",
    )
    folder, run = saved[index]
    demand_file = folder / "kebutuhan.xlsx"
    if demand_file.exists():
        st.download_button("Unduh kebutuhan simulasi ini", demand_file.read_bytes(), file_name="kebutuhan.xlsx")
    show_run(run, folder.name)


st.title("Optimasi Rute Penjemputan Bahan Baku")
page = st.sidebar.radio("Halaman", ["Simulasi baru", "Riwayat"])
if page == "Simulasi baru":
    new_simulation()
else:
    history_page()
