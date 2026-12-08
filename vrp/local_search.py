"""Penghalus (local search): memperbaiki solusi algoritma mana pun dengan perubahan kecil.

Gerakan yang dicoba: ganti jenis truk, gabung dua trip, pindahkan palet ke trip lain, dan tukar palet
antar trip. Urutan kunjungan di dalam trip selalu sudah optimal (Problem.plans), jadi tidak perlu 2-opt.
Sebuah gerakan hanya diterima jika biaya turun dan jadwal armada tetap muat.
"""
from __future__ import annotations

import time

from .problem import Problem, Solution, Trip, make_solution


class _Search:
    def __init__(self, problem: Problem, solution: Solution, seconds: float):
        self.problem = problem
        self.best = solution
        self.deadline = time.perf_counter() + seconds

    def cheapest(self, pallets, kinds=None) -> tuple[float, int] | None:
        """(biaya, jenis truk) termurah untuk sekumpulan palet; trip kosong biayanya 0."""
        if not pallets:
            return 0.0, -1
        problem = self.problem
        mask = problem.mask(pallets)
        options = []
        for kind in range(len(problem.fleet)) if kinds is None else kinds:
            if problem.fits(kind, pallets):
                result = problem.trip_cost(kind, mask)
                if result:
                    options.append((result[0], kind))
        return min(options) if options else None

    def cost(self, trip: Trip) -> float:
        return self.problem.trip_cost(trip.kind, self.problem.mask(trip.pallets))[0]

    def try_replace(self, indexes: tuple[int, ...], new_contents: list[list[int]]) -> bool:
        """Ganti isi trip tertentu; coba jenis truk termurah dulu, lalu jenis lain jika jadwal tidak muat."""
        old = sum(self.cost(self.best.trips[i]) for i in indexes)
        choices = []
        for pallets in new_contents:
            if not pallets:
                choices.append([(0.0, -1)])
                continue
            kinds = []
            for kind in range(len(self.problem.fleet)):
                found = self.cheapest(pallets, [kind])
                if found:
                    kinds.append(found)
            if not kinds:
                return False
            choices.append(sorted(kinds))
        if sum(c[0][0] for c in choices) >= old - 1:
            return False
        attempts = [[c[0] for c in choices]]
        for position, options in enumerate(choices):
            for alternative in options[1:]:
                attempt = [c[0] for c in choices]
                attempt[position] = alternative
                attempts.append(attempt)
        for attempt in attempts:
            if sum(cost for cost, _ in attempt) >= old - 1:
                continue
            trips = [t for i, t in enumerate(self.best.trips) if i not in indexes]
            trips += [Trip(kind, list(p)) for (_, kind), p in zip(attempt, new_contents) if p]
            candidate = make_solution(self.problem, trips, self.best.unserved)
            if candidate.key < self.best.key:
                self.best = candidate
                return True
        return False

    def insert_unserved(self) -> bool:
        for p in list(self.best.unserved):
            rest = [u for u in self.best.unserved if u != p]
            for i, trip in enumerate(self.best.trips):
                for kind in range(len(self.problem.fleet)):
                    pallets = trip.pallets + [p]
                    if self.cheapest(pallets, [kind]):
                        trips = list(self.best.trips)
                        trips[i] = Trip(kind, pallets)
                        candidate = make_solution(self.problem, trips, rest)
                        if candidate.key < self.best.key:
                            self.best = candidate
                            return True
            for kind in range(len(self.problem.fleet)):
                if self.cheapest([p], [kind]):
                    candidate = make_solution(self.problem, self.best.trips + [Trip(kind, [p])], rest)
                    if candidate.key < self.best.key:
                        self.best = candidate
                        return True
        return False

    def groups(self, trip: Trip) -> list[list[int]]:
        """Potongan palet yang boleh dipindah: satu palet atau semua palet satu supplier."""
        by_node = {}
        for p in trip.pallets:
            by_node.setdefault(self.problem.pallets[p].node, []).append(p)
        result = []
        for pallets in by_node.values():
            heavy = sorted(pallets, key=lambda p: -self.problem.pallets[p].kg)
            result.append(heavy[:1])
            if len(heavy) > 1:
                result.append(heavy[-1:])
                result.append(heavy)
        return result

    def one_pass(self) -> bool:
        count = len(self.best.trips)
        for i in range(count):  # ganti jenis truk
            if self.try_replace((i,), [self.best.trips[i].pallets]):
                return True
        for i in range(count):
            if time.perf_counter() > self.deadline:
                return False
            a = self.best.trips[i].pallets
            groups_a = self.groups(self.best.trips[i])
            for j in range(count):
                if i == j:
                    continue
                b = self.best.trips[j].pallets
                if i < j and self.try_replace((i, j), [a + b, []]):
                    return True
                for group in groups_a:  # pindahkan dari a ke b
                    left = [p for p in a if p not in group]
                    if self.try_replace((i, j), [left, b + group]):
                        return True
                if i < j:  # tukar
                    for group_a in groups_a:
                        for group_b in self.groups(self.best.trips[j]):
                            new_a = [p for p in a if p not in group_a] + group_b
                            new_b = [p for p in b if p not in group_b] + group_a
                            if self.try_replace((i, j), [new_a, new_b]):
                                return True
        return False

    def run(self) -> Solution:
        while time.perf_counter() < self.deadline:
            if self.best.unserved and self.insert_unserved():
                continue
            if not self.one_pass():
                break
        return self.best


def improve(problem: Problem, solution: Solution, seconds: float = 20.0) -> Solution:
    return _Search(problem, solution, seconds).run()
