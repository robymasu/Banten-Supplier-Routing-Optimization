"""Model masalah: palet, jenis kendaraan, urutan kunjungan terbaik, jadwal, dan decoder kromosom."""
from __future__ import annotations

import itertools
import math
from bisect import bisect_right, insort
from dataclasses import dataclass, field

from .data import VehicleType


@dataclass
class Settings:
    pallet_length_cm: float = 120
    pallet_width_cm: float = 100
    days_per_week: int = 5
    helpers_per_trip: int = 1
    speed_kmph: float = 30
    service_minutes: int = 60          # per kunjungan supplier
    turnaround_minutes: int = 30       # bongkar di depot sebelum trip berikutnya


@dataclass(frozen=True)
class Pallet:
    node: int
    material: str
    kg: float


@dataclass
class Fleet:
    """Satu jenis kendaraan yang boleh dipakai pada skenario ini."""
    vehicle: VehicleType
    max_units: int
    slots: int = 0
    trip_fee: float = 0.0              # sewa + tenaga angkut per trip


@dataclass
class Trip:
    kind: int                          # indeks pada Problem.fleet
    pallets: list[int] = field(default_factory=list)


@dataclass(frozen=True)
class Plan:
    """Satu urutan kunjungan: jam kembali = max(berangkat + work, floor); berangkat paling lambat = latest."""
    order: tuple[int, ...]
    distance_m: int
    latest: int
    work: int
    floor: int


def split_into_pallets(kg: float, per_pallet: float) -> list[float]:
    """Kebutuhan kg menjadi berat tiap palet; palet terakhir boleh tidak penuh."""
    if kg <= 0:
        return []
    count = math.ceil(kg / per_pallet - 1e-9)
    return [per_pallet] * (count - 1) + [round(kg - per_pallet * (count - 1), 3)]


def _zigzag(items: list[int], weight) -> list[int]:
    """Selang-seling berat-ringan supaya batas berat truk tidak cepat tercapai."""
    ordered = sorted(items, key=weight, reverse=True)
    result, left, right = [], 0, len(ordered) - 1
    while left <= right:
        result.append(ordered[left])
        if left != right:
            result.append(ordered[right])
        left, right = left + 1, right - 1
    return result


class Problem:
    def __init__(self, locations, demand, distance_m, fleet: list[tuple[VehicleType, int]], settings: Settings):
        """locations: DataFrame (baris 0 = depot); demand: DataFrame material dengan kolom kg."""
        self.settings = settings
        active = demand[demand["kg"] > 0]
        used = [0] + [i for i in range(1, len(locations)) if locations.at[i, "name"] in set(active["supplier"])]
        if len(used) == 1:
            raise ValueError("Tidak ada material dengan kebutuhan lebih dari 0 kg.")
        self.locations = locations.iloc[used].reset_index(drop=True)
        self.dist = [[distance_m[a][b] for b in used] for a in used]
        self.travel = [[math.ceil(d / 1000 / settings.speed_kmph * 60) for d in row] for row in self.dist]
        self.open = [int(v) for v in self.locations["open"]]
        self.close = [int(v) for v in self.locations["close"]]

        self.fleet = []
        for vehicle, max_units in fleet:
            slots = vehicle.pallet_slots(settings.pallet_length_cm, settings.pallet_width_cm)
            if max_units <= 0 or slots <= 0:
                continue
            fee = vehicle.base_fee + settings.helpers_per_trip * vehicle.helper_fee
            self.fleet.append(Fleet(vehicle, int(max_units), slots, fee))
        if not self.fleet:
            raise ValueError("Tidak ada kendaraan yang aktif, atau palet tidak muat di box mana pun.")

        node_of = {name: i for i, name in enumerate(self.locations["name"])}
        self.pallets: list[Pallet] = []
        for _, row in active.iterrows():
            for kg in split_into_pallets(float(row["kg"]), float(row["kg_per_pallet"])):
                self.pallets.append(Pallet(node_of[row["supplier"]], row["material"], kg))

        self.nodes = list(range(1, len(self.locations)))
        self.by_node = {
            node: _zigzag(
                [p for p, pallet in enumerate(self.pallets) if pallet.node == node],
                lambda p: self.pallets[p].kg,
            )
            for node in self.nodes
        }
        self._plans: dict[int, tuple[Plan, ...]] = {}
        self._check_serviceable()

    def _check_serviceable(self):
        heaviest = max(f.vehicle.capacity_kg for f in self.fleet)
        too_heavy = sorted({p.material for p in self.pallets if p.kg > heaviest})
        if too_heavy:
            raise ValueError(f"Satu palet melebihi kapasitas truk yang aktif: {', '.join(too_heavy)}")
        closed = [self.locations.at[n, "name"] for n in self.nodes if not self.plans(1 << n)]
        if closed:
            raise ValueError("Tidak bisa dilayani dalam jam operasional: " + ", ".join(closed))

    # ---------- urutan kunjungan ----------
    def _evaluate_order(self, order) -> Plan | None:
        service = self.settings.service_minutes
        clock, floor, work, distance, current = self.open[0], 0, 0, 0, 0
        for node in order:
            arrive = clock + self.travel[current][node]
            start = max(arrive, self.open[node])
            if start + service > self.close[node]:
                return None
            work += self.travel[current][node] + service
            floor = max(floor + self.travel[current][node], self.open[node]) + service
            clock = start + service
            distance += self.dist[current][node]
            current = node
        if clock + self.travel[current][0] > self.close[0]:
            return None
        latest = self.close[0] - self.travel[current][0]
        following = 0
        for position in range(len(order) - 1, -1, -1):
            node = order[position]
            if position < len(order) - 1:
                latest -= self.travel[node][following]
            latest = min(latest, self.close[node]) - service
            following = node
        latest -= self.travel[0][order[0]]
        work += self.travel[current][0]
        floor += self.travel[current][0]
        distance += self.dist[current][0]
        return Plan(tuple(order), distance, latest, work, floor)

    def plans(self, mask: int) -> tuple[Plan, ...]:
        """Urutan terbaik untuk sekumpulan supplier (bitmask). Semua permutasi dicoba (maks. sebanyak slot palet).

        Urutan pertama = jarak terpendek; berikutnya lebih jauh tetapi boleh berangkat lebih siang.
        """
        found = self._plans.get(mask)
        if found is None:
            nodes = [n for n in self.nodes if mask >> n & 1]
            if len(nodes) > 7:  # penjaga untuk palet kecil / box besar: tetangga terdekat saja
                order, left, current = [], set(nodes), 0
                while left:
                    current = min(left, key=lambda n: (self.dist[current][n], n))
                    order.append(current)
                    left.remove(current)
                candidates = [self._evaluate_order(order)]
            else:
                candidates = [self._evaluate_order(order) for order in itertools.permutations(nodes)]
            frontier, latest = [], -1
            for plan in sorted((c for c in candidates if c), key=lambda c: (c.distance_m, -c.latest)):
                if plan.latest > latest:
                    frontier.append(plan)
                    latest = plan.latest
            found = self._plans[mask] = tuple(frontier)
        return found

    # ---------- biaya ----------
    def mask(self, pallets) -> int:
        result = 0
        for p in pallets:
            result |= 1 << self.pallets[p].node
        return result

    def weight(self, pallets) -> float:
        return sum(self.pallets[p].kg for p in pallets)

    def fits(self, kind: int, pallets) -> bool:
        fleet = self.fleet[kind]
        return len(pallets) <= fleet.slots and self.weight(pallets) <= fleet.vehicle.capacity_kg + 1e-6

    def trip_cost(self, kind: int, mask: int) -> tuple[float, int] | None:
        """(biaya, jarak meter) satu trip, atau None jika jam operasional tidak memungkinkan."""
        plans = self.plans(mask)
        if not plans:
            return None
        fleet = self.fleet[kind]
        distance = plans[0].distance_m
        return fleet.trip_fee + fleet.vehicle.fee_per_km * distance / 1000, distance


class Calendar:
    """Jadwal unit x hari. Trip diletakkan pada slot paling mepet yang masih bisa (best fit).

    Slot kosong dibuka per hari: semua unit pada hari pertama dulu, baru hari berikutnya,
    sehingga penjemputan selesai secepat mungkin dengan unit yang tersedia.
    """

    def __init__(self, problem: Problem):
        self.problem = problem
        start = problem.open[0]
        self.free = [
            sorted((start, -day, -unit) for unit in range(f.max_units) for day in range(problem.settings.days_per_week))
            for f in problem.fleet
        ]

    def place(self, kind: int, mask: int):
        """Kembalikan (hari, unit, berangkat, kembali, plan) atau None jika tidak ada waktu tersisa."""
        slots = self.free[kind]
        for plan in self.problem.plans(mask):
            index = bisect_right(slots, (plan.latest, 1, 1)) - 1
            if index < 0:
                continue
            clock, day, unit = slots.pop(index)
            back = max(clock + plan.work, plan.floor)
            insort(slots, (back + self.problem.settings.turnaround_minutes, day, unit))
            return -day, -unit, clock, back, plan
        return None


def schedule(problem: Problem, trips: list[Trip]):
    """Penempatan (hari, unit, jam) per trip, atau None jika tidak kebagian waktu.

    Dicoba "trip terpanjang dulu"; jika ada yang tidak muat, dicoba juga urutan asli daftar trip
    (urutan saat trip dibangun pada armada terbatas), lalu dipakai yang meninggalkan palet paling sedikit.
    """
    masks = [problem.mask(t.pallets) for t in trips]

    def attempt(order):
        calendar = Calendar(problem)
        placed = [None] * len(trips)
        for i in order:
            placed[i] = calendar.place(trips[i].kind, masks[i])
        return placed

    def left_behind(placed):
        return sum(len(t.pallets) for t, slot in zip(trips, placed) if slot is None)

    longest_first = attempt(sorted(range(len(trips)), key=lambda i: -problem.plans(masks[i])[0].work))
    if not left_behind(longest_first):
        return longest_first
    return min(longest_first, attempt(range(len(trips))), key=left_behind)


@dataclass
class Solution:
    trips: list[Trip]                  # hanya trip yang berhasil dijadwalkan
    unserved: list[int]                # indeks palet yang tidak terangkut
    cost: float
    distance_m: int

    @property
    def key(self):
        """Urutan tujuan: palet tertinggal paling sedikit, lalu biaya, lalu jarak."""
        return (len(self.unserved), round(self.cost, 2), self.distance_m)

    @property
    def score(self) -> float:
        return len(self.unserved) * 1e10 + self.cost


def make_solution(problem: Problem, trips: list[Trip], unserved: list[int] | None = None) -> Solution:
    """Hitung biaya dan jadwal; trip yang tidak kebagian waktu dipindah ke daftar tidak terangkut."""
    unserved = list(unserved or [])
    while True:
        placed = schedule(problem, trips)
        if all(placed):
            break
        for trip, slot in zip(trips, placed):
            if slot is None:
                unserved += trip.pallets
        trips = [t for t, slot in zip(trips, placed) if slot is not None]
    cost, distance = 0.0, 0
    for trip, slot in zip(trips, placed):
        fleet = problem.fleet[trip.kind]
        cost += fleet.trip_fee + fleet.vehicle.fee_per_km * slot[4].distance_m / 1000
        distance += slot[4].distance_m
    return Solution(list(trips), unserved, cost, distance)


def split_optimal(problem: Problem, sequence: list[int]) -> list[Trip] | None:
    """Prins split: potong urutan palet menjadi trip dan pilih jenis truk dengan biaya total minimum."""
    size = len(sequence)
    max_slots = max(f.slots for f in problem.fleet)
    caps = [(f.slots, f.vehicle.capacity_kg + 1e-6, f.trip_fee, f.vehicle.fee_per_km / 1000) for f in problem.fleet]
    nodes = [1 << problem.pallets[p].node for p in sequence]
    weights = [problem.pallets[p].kg for p in sequence]
    best = [math.inf] * (size + 1)
    back = [None] * (size + 1)
    best[0] = 0.0
    for start in range(size):
        base = best[start]
        if base == math.inf:
            continue
        mask, weight = 0, 0.0
        for end in range(start, min(start + max_slots, size)):
            mask |= nodes[end]
            weight += weights[end]
            plans = problem.plans(mask)
            if not plans:
                break
            distance = plans[0].distance_m
            count = end - start + 1
            for kind, (slots, capacity, fee, per_m) in enumerate(caps):
                if count <= slots and weight <= capacity:
                    total = base + fee + per_m * distance
                    if total < best[end + 1]:
                        best[end + 1] = total
                        back[end + 1] = (start, kind)
    if best[size] == math.inf:
        return None
    trips, position = [], size
    while position:
        start, kind = back[position]
        trips.append(Trip(kind, sequence[start:position]))
        position = start
    return trips[::-1]


def split_with_fleet_limit(problem: Problem, sequence: list[int], prefer_load: bool) -> Solution:
    """Dipakai saat armada terbatas: bangun trip satu per satu sambil langsung memesan slot waktu."""
    calendar = Calendar(problem)
    queue = list(sequence)
    trips, unserved = [], []
    max_slots = max(f.slots for f in problem.fleet)
    while queue:
        options = []
        for kind, fleet in enumerate(problem.fleet):
            taken, weight, mask = [], 0.0, 0
            for p in queue[: max_slots * 3]:
                pallet = problem.pallets[p]
                new_mask = mask | 1 << pallet.node
                if weight + pallet.kg > fleet.vehicle.capacity_kg + 1e-6 or not problem.plans(new_mask):
                    continue
                taken.append(p)
                weight += pallet.kg
                mask = new_mask
                if len(taken) == fleet.slots:
                    break
            if not taken:
                continue
            trip_cost, _ = problem.trip_cost(kind, mask)
            per_pallet = trip_cost / len(taken)
            rank = (-len(taken), per_pallet) if prefer_load else (per_pallet, -len(taken))
            options.append((rank, kind, taken, mask))
        for _, kind, taken, mask in sorted(options, key=lambda o: o[0]):
            if calendar.place(kind, mask):
                trips.append(Trip(kind, taken))
                chosen = set(taken)
                queue = [p for p in queue if p not in chosen]
                break
        else:
            unserved.append(queue.pop(0))
    return make_solution(problem, trips, unserved)


def decode(problem: Problem, order: list[int]) -> Solution:
    """Kromosom (urutan supplier) menjadi solusi lengkap."""
    sequence = [p for node in order for p in problem.by_node[node]]
    trips = split_optimal(problem, sequence)
    candidates = []
    if trips is not None:
        solution = make_solution(problem, trips)
        if not solution.unserved:
            return solution
        candidates.append(solution)
    candidates += [split_with_fleet_limit(problem, sequence, flag) for flag in (False, True)]
    return min(candidates, key=lambda s: s.key)
