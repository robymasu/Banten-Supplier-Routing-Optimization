"""Menjalankan satu skenario: semua algoritma, penghalus, audit, dan hasil dalam bentuk data biasa (JSON)."""
from __future__ import annotations

import math
import time
from dataclasses import asdict

from . import algorithms, local_search
from .data import VehicleType, load_master
from .distance import distance_matrix
from .problem import Problem, Settings, Solution, schedule

DAY_NAMES = ["Senin", "Selasa", "Rabu", "Kamis", "Jumat", "Sabtu", "Minggu"]


def clock(minutes: int) -> str:
    return f"{minutes // 60:02d}:{minutes % 60:02d}"


def build_problem(demand, fleet: list[tuple[VehicleType, int]], settings: Settings, locations=None):
    if locations is None:
        locations, _ = load_master()
    matrix, source = distance_matrix(list(zip(locations["lat"], locations["lon"])))
    return Problem(locations, demand, matrix, fleet, settings), source


def describe(problem: Problem, solution: Solution) -> dict:
    """Solusi menjadi dictionary yang bisa disimpan sebagai riwayat."""
    settings = problem.settings
    trips = []
    for trip, slot in zip(solution.trips, schedule(problem, solution.trips)):
        day, unit, departure, back, plan = slot
        fleet = problem.fleet[trip.kind]
        vehicle = fleet.vehicle
        stops, current, now = [], 0, departure
        for node in plan.order:
            arrival = max(now + problem.travel[current][node], problem.open[node])
            materials = {}
            for p in trip.pallets:
                pallet = problem.pallets[p]
                if pallet.node == node:
                    entry = materials.setdefault(pallet.material, {"material": pallet.material, "pallets": 0, "kg": 0})
                    entry["pallets"] += 1
                    entry["kg"] = round(entry["kg"] + pallet.kg, 3)
            stops.append(
                {
                    "supplier": problem.locations.at[node, "name"],
                    "arrival": clock(arrival),
                    "departure": clock(arrival + settings.service_minutes),
                    "pallets": sum(m["pallets"] for m in materials.values()),
                    "kg": round(sum(m["kg"] for m in materials.values()), 3),
                    "materials": list(materials.values()),
                }
            )
            now, current = arrival + settings.service_minutes, node
        km = plan.distance_m / 1000
        trips.append(
            {
                "day": day,
                "day_name": DAY_NAMES[day],
                "vehicle_type": vehicle.name,
                "unit": unit + 1,
                "departure": clock(departure),
                "return": clock(back),
                "pallets": len(trip.pallets),
                "slots": fleet.slots,
                "kg": round(problem.weight(trip.pallets), 3),
                "capacity_kg": vehicle.capacity_kg,
                "km": round(km, 3),
                "rent": vehicle.base_fee,
                "distance_cost": round(vehicle.fee_per_km * km),
                "helper_cost": vehicle.helper_fee * settings.helpers_per_trip,
                "cost": round(fleet.trip_fee + vehicle.fee_per_km * km),
                "stops": stops,
            }
        )
    trips.sort(key=lambda t: (t["day"], t["vehicle_type"], t["unit"], t["departure"]))
    for number, trip in enumerate(trips, start=1):
        trip["trip"] = number

    unserved = {}
    for p in solution.unserved:
        pallet = problem.pallets[p]
        entry = unserved.setdefault(
            pallet.material,
            {"material": pallet.material, "supplier": problem.locations.at[pallet.node, "name"], "pallets": 0, "kg": 0},
        )
        entry["pallets"] += 1
        entry["kg"] = round(entry["kg"] + pallet.kg, 3)

    units = {f.vehicle.name: len({t["unit"] for t in trips if t["vehicle_type"] == f.vehicle.name}) for f in problem.fleet}
    slots = sum(t["slots"] for t in trips)
    return {
        "summary": {
            "total_cost": sum(t["cost"] for t in trips),
            "rent_cost": sum(t["rent"] for t in trips),
            "distance_cost": sum(t["distance_cost"] for t in trips),
            "helper_cost": sum(t["helper_cost"] for t in trips),
            "total_km": round(sum(t["km"] for t in trips), 1),
            "trips": len(trips),
            "trips_by_type": {
                f.vehicle.name: sum(t["vehicle_type"] == f.vehicle.name for t in trips) for f in problem.fleet
            },
            "units_used": units,
            "pallets_served": sum(t["pallets"] for t in trips),
            "pallets_unserved": len(solution.unserved),
            "kg_served": round(sum(t["kg"] for t in trips), 1),
            "pallet_utilization": round(sum(t["pallets"] for t in trips) / slots, 4) if slots else 0,
        },
        "trips": trips,
        "unserved": list(unserved.values()),
    }


def audit(problem: Problem, result: dict) -> list[str]:
    """Pemeriksaan independen atas hasil akhir: cakupan, palet, berat, jam operasional, dan jadwal unit."""
    errors = []
    settings = problem.settings
    minutes = lambda text: int(text[:2]) * 60 + int(text[3:])
    expected, collected = {}, {}
    for pallet in problem.pallets:
        count, kg = expected.get(pallet.material, (0, 0.0))
        expected[pallet.material] = (count + 1, kg + pallet.kg)
    index = {name: i for i, name in enumerate(problem.locations["name"])}
    fleets = {f.vehicle.name: f for f in problem.fleet}
    busy = {}
    for trip in result["trips"]:
        label = f"Trip {trip['trip']}"
        fleet = fleets.get(trip["vehicle_type"])
        if fleet is None:
            errors.append(f"{label}: jenis kendaraan tidak aktif.")
            continue
        if not 1 <= trip["unit"] <= fleet.max_units or not 0 <= trip["day"] < settings.days_per_week:
            errors.append(f"{label}: melebihi jumlah unit atau hari kerja.")
        materials = [m for s in trip["stops"] for m in s["materials"]]
        if sum(m["pallets"] for m in materials) > fleet.slots:
            errors.append(f"{label}: palet melebihi {fleet.slots} slot.")
        if sum(m["kg"] for m in materials) > fleet.vehicle.capacity_kg + 1e-3:
            errors.append(f"{label}: berat melebihi kapasitas.")
        current, now = 0, minutes(trip["departure"])
        if now < problem.open[0]:
            errors.append(f"{label}: berangkat sebelum depot buka.")
        for stop in trip["stops"]:
            node = index[stop["supplier"]]
            now = max(now + problem.travel[current][node], problem.open[node])
            if now != minutes(stop["arrival"]):
                errors.append(f"{label}: jam tiba di {stop['supplier']} tidak konsisten.")
            now += settings.service_minutes
            if now > problem.close[node]:
                errors.append(f"{label}: selesai setelah {stop['supplier']} tutup.")
            current = node
            for m in stop["materials"]:
                count, kg = collected.get(m["material"], (0, 0.0))
                collected[m["material"]] = (count + m["pallets"], kg + m["kg"])
        now += problem.travel[current][0]
        if now > problem.close[0] or now != minutes(trip["return"]):
            errors.append(f"{label}: jam kembali melewati jam depot atau tidak konsisten.")
        busy.setdefault((trip["vehicle_type"], trip["unit"], trip["day"]), []).append(
            (minutes(trip["departure"]), now)
        )
    for key, windows in busy.items():
        windows.sort()
        for (_, end), (start, _) in zip(windows, windows[1:]):
            if start < end + settings.turnaround_minutes:
                errors.append(f"Jadwal bertabrakan pada {key[0]} unit {key[1]} hari {DAY_NAMES[key[2]]}.")
    for entry in result["unserved"]:
        count, kg = collected.get(entry["material"], (0, 0.0))
        collected[entry["material"]] = (count + entry["pallets"], kg + entry["kg"])
    for material, (count, kg) in expected.items():
        got_count, got_kg = collected.get(material, (0, 0.0))
        if got_count != count or not math.isclose(got_kg, kg, abs_tol=0.01):
            errors.append(f"Material {material}: {got_count} palet/{got_kg:g} kg, seharusnya {count}/{kg:g}.")
    return errors


def run_scenario(demand, fleet, settings: Settings, chosen: list[str], effort: str = "Sedang",
                 seed: int = 42, smoothed=algorithms.SMOOTHED, progress=None, locations=None) -> dict:
    """Jalankan algoritma terpilih untuk satu kebutuhan.

    smoothed: nama algoritma yang hasilnya dilanjutkan dengan penghalus. progress(fraksi, teks) opsional.
    """
    problem, source = build_problem(demand, fleet, settings, locations)
    size, iterations = algorithms.EFFORT[effort]
    results = {}
    for number, name in enumerate(chosen):
        def tick(fraction, name=name, number=number):
            if progress:
                progress((number + 0.85 * fraction) / len(chosen), f"{name}: mencari solusi")

        tick(0)
        started = time.perf_counter()
        solution, history = algorithms.ALGORITHMS[name](problem, size=size, iterations=iterations, seed=seed, tick=tick)
        raw_cost, raw_unserved = solution.cost, len(solution.unserved)
        if name in smoothed:
            if progress:
                progress((number + 0.9) / len(chosen), f"{name}: penghalus (local search)")
            solution = local_search.improve(problem, solution)
        result = describe(problem, solution)
        result["summary"]["smoothed"] = name in smoothed
        result["summary"]["cost_before_smoothing"] = round(raw_cost)
        result["summary"]["unserved_before_smoothing"] = raw_unserved
        result["summary"]["seconds"] = round(time.perf_counter() - started, 1)
        result["history"] = [round(best) for best, _ in history]
        result["history_average"] = [None if mean is None else round(mean) for _, mean in history]
        result["audit"] = audit(problem, result)
        results[name] = result
    if progress:
        progress(1.0, "Selesai")

    best = min(results, key=lambda n: (results[n]["summary"]["pallets_unserved"], results[n]["summary"]["total_cost"]))
    return {
        "settings": {
            **asdict(settings),
            "effort": effort,
            "seed": seed,
            "smoothed": [n for n in chosen if n in smoothed],
            "distance_source": source,
            "fleet": [
                {"name": f.vehicle.name, "max_units": f.max_units, "pallet_slots": f.slots,
                 "capacity_kg": f.vehicle.capacity_kg, "trip_fee": f.trip_fee, "fee_per_km": f.vehicle.fee_per_km}
                for f in problem.fleet
            ],
        },
        "demand": {
            "materials": int((demand["kg"] > 0).sum()),
            "suppliers": len(problem.nodes),
            "kg": round(float(demand.loc[demand["kg"] > 0, "kg"].sum()), 1),
            "pallets": len(problem.pallets),
        },
        "locations": problem.locations[["name", "lat", "lon", "open", "close"]].to_dict("records"),
        "best": best,
        "results": results,
    }
