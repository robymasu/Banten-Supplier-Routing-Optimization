"""Greedy Nearest Neighbour."""
from __future__ import annotations

from ..problem import Calendar, Problem, Solution, Trip, make_solution

def greedy(problem: Problem, **_) -> tuple[Solution, list[tuple]]:
    """Bangun trip satu per satu: selalu ke supplier terdekat yang masih punya palet dan masih sempat."""
    calendar = Calendar(problem)
    remaining = {node: list(problem.by_node[node]) for node in problem.nodes}
    trips = []
    while any(remaining.values()):
        options = []
        for kind, fleet in enumerate(problem.fleet):
            taken, weight, mask, current = [], 0.0, 0, 0
            visited = set()
            while len(taken) < fleet.slots:
                for node in sorted(problem.nodes, key=lambda n: (problem.dist[current][n], n)):
                    if node in visited or not remaining[node] or not problem.plans(mask | 1 << node):
                        continue
                    picked = []
                    for p in remaining[node]:
                        kg = problem.pallets[p].kg
                        if len(taken) + len(picked) < fleet.slots and weight + kg <= fleet.vehicle.capacity_kg + 1e-6:
                            picked.append(p)
                            weight += kg
                    if picked:
                        taken += picked
                        mask |= 1 << node
                        visited.add(node)
                        current = node
                        break
                else:
                    break
            if taken:
                trip_cost, _ = problem.trip_cost(kind, mask)
                options.append((trip_cost / len(taken), -len(taken), kind, taken, mask))
        for _, _, kind, taken, mask in sorted(options):
            if calendar.place(kind, mask):
                trips.append(Trip(kind, taken))
                chosen = set(taken)
                for node in remaining:
                    remaining[node] = [p for p in remaining[node] if p not in chosen]
                break
        else:
            break  # tidak ada waktu armada tersisa
    unserved = [p for pallets in remaining.values() for p in pallets]
    solution = make_solution(problem, trips, unserved)
    return solution, [(solution.cost, None)]
