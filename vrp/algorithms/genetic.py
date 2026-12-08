"""Genetic Algorithm: evolusi urutan supplier."""
from __future__ import annotations

import random

from ..problem import Problem
from .common import Evaluator, nearest_order, trace

def _order_crossover(a, b, rng):
    left, right = sorted(rng.sample(range(len(a)), 2))
    kept = set(a[left : right + 1])
    fill = iter(gene for gene in b if gene not in kept)
    return [a[i] if left <= i <= right else next(fill) for i in range(len(a))]


def _mutate(order, rng):
    child = list(order)
    i, j = sorted(rng.sample(range(len(child)), 2))
    move = rng.choice(("swap", "inversion", "insertion"))
    if move == "swap":
        child[i], child[j] = child[j], child[i]
    elif move == "inversion":
        child[i : j + 1] = reversed(child[i : j + 1])
    else:
        child.insert(j, child.pop(i))
    return child


def genetic_algorithm(problem: Problem, size: int, iterations: int, seed: int, tick=None):
    rng = random.Random(seed)
    evaluate = Evaluator(problem)
    if len(problem.nodes) < 2:
        solution = evaluate(problem.nodes)
        return solution, [(solution.cost, None)]
    population = [nearest_order(problem)]
    population += [rng.sample(problem.nodes, len(problem.nodes)) for _ in range(size - 1)]
    best, history = None, []
    for iteration in range(iterations):
        scores = [evaluate(c).score for c in population]
        ranked = sorted(range(size), key=scores.__getitem__)
        leader = evaluate(population[ranked[0]])
        if best is None or leader.key < best.key:
            best = leader
        history.append(trace(best, [evaluate(c) for c in population]))
        if tick:
            tick((iteration + 1) / iterations)

        def pick():
            return population[min(rng.sample(range(size), 3), key=scores.__getitem__)]

        children = [population[i] for i in ranked[:2]]
        while len(children) < size:
            parent = pick()
            child = _order_crossover(parent, pick(), rng) if rng.random() < 0.9 else list(parent)
            if rng.random() < 0.3:
                child = _mutate(child, rng)
            children.append(child)
        population = children
    return best, history
