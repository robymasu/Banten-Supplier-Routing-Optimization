"""Particle Swarm Optimization. Penghalusnya (local search) dijalankan oleh solve.run_scenario."""
from __future__ import annotations

import random

from ..problem import Problem
from .common import Evaluator, nearest_order, trace

def particle_swarm(problem: Problem, size: int, iterations: int, seed: int, tick=None,
                   inertia: float = 0.72, cognitive: float = 1.49, social: float = 1.49):
    """PSO dengan random keys: posisi berupa angka per supplier, urutannya = urutan nilai terkecil ke terbesar."""
    rng = random.Random(seed)
    evaluate = Evaluator(problem)
    nodes = problem.nodes
    dimension = len(nodes)

    def to_order(position):
        return [nodes[i] for i in sorted(range(dimension), key=position.__getitem__)]

    positions = [[rng.random() for _ in range(dimension)] for _ in range(size)]
    seeded = nearest_order(problem)
    positions[0] = [seeded.index(n) / dimension for n in nodes]
    velocities = [[rng.uniform(-0.2, 0.2) for _ in range(dimension)] for _ in range(size)]
    personal = [(evaluate(to_order(p)), list(p)) for p in positions]
    best, best_position = min(personal, key=lambda item: item[0].key)
    best_position = list(best_position)
    history = []
    for iteration in range(iterations):
        swarm = []
        for k in range(size):
            position, velocity = positions[k], velocities[k]
            for d in range(dimension):
                velocity[d] = (
                    inertia * velocity[d]
                    + cognitive * rng.random() * (personal[k][1][d] - position[d])
                    + social * rng.random() * (best_position[d] - position[d])
                )
                velocity[d] = max(-0.3, min(0.3, velocity[d]))
                position[d] += velocity[d]
            if dimension > 1 and rng.random() < 0.1:  # gangguan acak agar kawanan tidak macet
                i, j = rng.sample(range(dimension), 2)
                position[i], position[j] = position[j], position[i]
            current = evaluate(to_order(position))
            swarm.append(current)
            if current.key < personal[k][0].key:
                personal[k] = (current, list(position))
                if current.key < best.key:
                    best, best_position = current, list(position)
        history.append(trace(best, swarm))
        if tick:
            tick((iteration + 1) / iterations)
    return best, history
