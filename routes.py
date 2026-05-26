"""
routes.py — Fetch road-following polylines from OSRM and cache them.

Reads trip.json. For each day's drive leg, hashes the waypoint sequence and
looks up routes.cache.json. On miss, calls the OSRM public demo and caches
the GeoJSON geometry + distance + duration.

build_map.py reads the cache and renders real road shapes when available,
falling back to a straight line otherwise.

Idempotent: cache hit -> no API call. Edit a coord -> cache miss -> refetch.
"""

from __future__ import annotations

import hashlib
import json
import time
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
TRIP_PATH = HERE / "trip.json"
CACHE_PATH = HERE / "routes.cache.json"
OSRM_BASE = "https://router.project-osrm.org/route/v1/driving"


def leg_waypoints(day: dict) -> list[tuple[float, float]] | None:
    """Ordered (lon, lat) tuples for the day's drive leg, or None if no driving."""
    df = day.get("drive_from")
    if not df:
        return None
    if df.get("mode", "drive") != "drive":
        return None
    lodging = day.get("lodging")
    if not lodging:
        return None
    coords = [(df["lon"], df["lat"])]
    coords += [(w["lon"], w["lat"]) for w in df.get("route_via", [])]
    coords.append((lodging["lon"], lodging["lat"]))
    return coords


def waypoint_hash(coords: list[tuple[float, float]]) -> str:
    h = hashlib.sha1()
    h.update(json.dumps(coords).encode("utf-8"))
    return h.hexdigest()[:16]


def fetch_osrm(coords: list[tuple[float, float]]) -> dict:
    coord_str = ";".join(f"{lon},{lat}" for lon, lat in coords)
    url = f"{OSRM_BASE}/{coord_str}?geometries=geojson&overview=full"
    req = urllib.request.Request(url, headers={"User-Agent": "france-trip-builder/1.0"})
    with urllib.request.urlopen(req, timeout=30) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    if data.get("code") != "Ok":
        raise RuntimeError(f"OSRM error: {data.get('message', data)}")
    r = data["routes"][0]
    return {
        "geometry": r["geometry"]["coordinates"],
        "distance_m": r["distance"],
        "duration_s": r["duration"],
    }


def main() -> None:
    trip = json.loads(TRIP_PATH.read_text(encoding="utf-8"))
    cache: dict[str, dict] = {}
    if CACHE_PATH.exists():
        cache = json.loads(CACHE_PATH.read_text(encoding="utf-8"))

    fetched = 0
    hits = 0
    skipped = 0

    for day in trip["days"]:
        coords = leg_waypoints(day)
        if not coords:
            skipped += 1
            continue
        key = waypoint_hash(coords)
        df_name = day["drive_from"]["name"]
        lod_name = day["lodging"]["name"].split("(")[0].strip()
        tag = f"Day {day['day_num']:>2} {df_name} -> {lod_name}"

        if key in cache:
            print(f"  cache hit : {tag}")
            hits += 1
            continue

        print(f"  fetching  : {tag}")
        try:
            route = fetch_osrm(coords)
        except Exception as e:
            print(f"    ! OSRM error: {e} (keeping straight-line fallback)")
            continue

        km = route["distance_m"] / 1000
        mins = route["duration_s"] / 60
        print(f"    {km:.0f} km, {mins:.0f} min driving")

        cache[key] = route
        fetched += 1
        time.sleep(1)  # be polite to the public OSRM demo

    CACHE_PATH.write_text(
        json.dumps(cache, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(f"\ncache: {len(cache)} routes  ({fetched} fetched, {hits} hit, {skipped} skipped)")


if __name__ == "__main__":
    main()
