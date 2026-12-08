"""Empat algoritma, masing-masing di file sendiri.

GA, ACO, dan PSO mencari *urutan supplier* terbaik. Urutan itu diterjemahkan menjadi trip oleh decoder
yang sama (problem.decode), dengan jumlah evaluasi yang sama sehingga perbandingannya adil.
"""
from .aco import ant_colony
from .genetic import genetic_algorithm
from .greedy import greedy
from .pso import particle_swarm

EFFORT = {  # (jumlah individu/semut/partikel, jumlah iterasi)
    "Cepat": (20, 40),
    "Sedang": (40, 100),
    "Teliti": (80, 200),
}

ALGORITHMS = {
    "Greedy": greedy,
    "Genetic Algorithm": genetic_algorithm,
    "Ant Colony Optimization": ant_colony,
    "Particle Swarm Optimization": particle_swarm,
}

# Algoritma yang secara default dilanjutkan dengan penghalus (local search)
SMOOTHED = ("Ant Colony Optimization", "Particle Swarm Optimization")
