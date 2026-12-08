"""Ant Colony Optimization (MAX-MIN). Penghalusnya (local search) dijalankan oleh solve.run_scenario."""
from __future__ import annotations

import random

from ..problem import Problem
from .common import Evaluator, trace

def ant_colony(problem: Problem, size: int, iterations: int, seed: int, tick=None,
               alpha: float = 1.0, beta: float = 2.0, evaporation: float = 0.15):
    """Semut menyusun urutan supplier; feromon disimpan pada perpindahan antar supplier (MAX-MIN)."""
    rng = random.Random(seed)
    evaluate = Evaluator(problem)
    count = len(problem.locations)
    visibility = [[(1000.0 / (problem.dist[i][j] + 100)) ** beta for j in range(count)] for i in range(count)]
    tau = [[1.0] * count for _ in range(count)]
    best, best_order, history = None, None, []
    for iteration in range(iterations):
        ants = []
        for _ in range(size):
            order, left, current = [], list(problem.nodes), 0
            while left:
                weights = [tau[current][n] ** alpha * visibility[current][n] for n in left]
                current = rng.choices(left, weights=weights)[0]
                order.append(current)
                left.remove(current)
            ants.append(order)
        leader_order = min(ants, key=lambda o: evaluate(o).key)
        leader = evaluate(leader_order)
        if best is None or leader.key < best.key:
            best, best_order = leader, leader_order
        history.append(trace(best, [evaluate(o) for o in ants]))
        if tick:
            tick((iteration + 1) / iterations)
        for row in tau:
            for j in range(count):
                row[j] = max(0.05, row[j] * (1 - evaporation))
        # bergantian: semut terbaik iterasi ini dan solusi terbaik sepanjang pencarian
        order = best_order if iteration % 3 == 2 else leader_order
        deposit = evaporation * 8 * best.score / evaluate(order).score
        for a, b in zip([0, *order], order):
            tau[a][b] = min(8.0, tau[a][b] + deposit)
    return best, history
