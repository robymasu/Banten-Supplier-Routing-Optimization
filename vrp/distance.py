"""Jarak dan geometri jalan dari OSRM, disimpan di folder cache. Cadangan: Haversine."""
from __future__ import annotations

import hashlib
import json
import math
import time

import requests

from .data import ROOT

CACHE = ROOT / "cache"
OSRM_SERVERS = [
    "https://routing.openstreetmap.de/routed-car",
    "https://router.project-osrm.org",
]
HEADERS = {"User-Agent": "vrp-course-project/2.0"}
_last_call = [0.0]


def _request(service: str, coords: list[tuple[float, float]], params: dict) -> dict:
    """coords = [(lat, lon)]. Maksimal 1 permintaan per detik (aturan server publik)."""
    path = ";".join(f"{lon:.7f},{lat:.7f}" for lat, lon in coords)
    errors = []
    for base in OSRM_SERVERS:
        for _ in range(2):
            wait = 1.1 - (time.time() - _last_call[0])
            if wait > 0:
                time.sleep(wait)
            _last_call[0] = time.time()
            try:
                response = requests.get(
                    f"{base}/{service}/v1/driving/{path}", params=params, headers=HEADERS, timeout=30
                )
                payload = response.json()
                if response.status_code == 200 and payload.get("code") == "Ok":
                    return payload
                errors.append(f"{base}: HTTP {response.status_code}")
            except (requests.RequestException, ValueError) as error:
                errors.append(f"{base}: {error}")
    raise RuntimeError("Server OSRM gagal: " + "; ".join(errors))


def _key(coords) -> str:
    text = "|".join(f"{lat:.7f},{lon:.7f}" for lat, lon in coords)
    return hashlib.sha1(text.encode()).hexdigest()[:16]


def haversine_m(a, b) -> float:
    lat1, lon1, lat2, lon2 = map(math.radians, (*a, *b))
    h = math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2
    return 2 * 6_371_008.8 * math.asin(math.sqrt(h))


def distance_matrix(coords: list[tuple[float, float]]) -> tuple[list[list[int]], str]:
    """Matriks jarak (meter) dan sumbernya. Cache berdasarkan koordinat, jadi otomatis baru jika koordinat berubah."""
    file = CACHE / f"matrix_{_key(coords)}.json"
    if file.exists():
        return json.loads(file.read_text()), "Jarak jalan OSRM"
    try:
        table = _request("table", coords, {"annotations": "distance"})
        matrix = [[int(round(value)) for value in row] for row in table["distances"]]
    except (RuntimeError, TypeError, KeyError):
        return [[int(round(haversine_m(a, b))) for b in coords] for a in coords], "Haversine (garis lurus)"
    CACHE.mkdir(exist_ok=True)
    file.write_text(json.dumps(matrix))
    return matrix, "Jarak jalan OSRM"


def road_path(coords: list[tuple[float, float]]) -> list[list[float]]:
    """Garis jalan [[lat, lon], ...] melewati titik-titik; garis lurus jika OSRM tidak tersedia."""
    file = CACHE / f"path_{_key(coords)}.json"
    if file.exists():
        return json.loads(file.read_text())
    try:
        result = _request("route", coords, {"overview": "simplified", "geometries": "geojson"})
        path = [[lat, lon] for lon, lat in result["routes"][0]["geometry"]["coordinates"]]
    except (RuntimeError, KeyError, IndexError):
        return [list(point) for point in coords]
    CACHE.mkdir(exist_ok=True)
    file.write_text(json.dumps(path))
    return path
