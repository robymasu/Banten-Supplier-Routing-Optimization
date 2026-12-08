"""Bagian yang dipakai bersama oleh algoritma pencari urutan supplier."""
from __future__ import annotations

from ..problem import Problem, Solution, decode

class Evaluator:
    """Cache hasil decode supaya urutan yang sama tidak dihitung ulang."""

    def __init__(self, problem: Problem):
        self.problem = problem
        self.cache: dict[tuple, Solution] = {}

    def __call__(self, order) -> Solution:
        key = tuple(order)
        found = self.cache.get(key)
        if found is None:
            found = self.cache[key] = decode(self.problem, list(order))
        return found


def trace(best: Solution, solutions: list[Solution]) -> tuple[float, float | None]:
    """Titik grafik konvergensi: biaya terbaik sejauh ini dan rata-rata biaya pada iterasi ini.

    Rata-rata hanya dari solusi yang meninggalkan palet sebanyak solusi terbaik, supaya sebanding.
    """
    same = [s.cost for s in solutions if len(s.unserved) == len(best.unserved)]
    return best.cost, sum(same) / len(same) if same else None


def nearest_order(problem: Problem) -> list[int]:
    order, left, current = [], set(problem.nodes), 0
    while left:
        current = min(left, key=lambda n: (problem.dist[current][n], n))
        order.append(current)
        left.remove(current)
    return order
