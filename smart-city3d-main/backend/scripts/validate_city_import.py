"""End-to-end validation of the imported Faridabad city.

Checks the database directly AND the live HTTP API, because they can disagree:
the database can be correct while a response schema still coerces a NULL to 0.

Read-only. Opens a session and makes GET/POST requests; writes nothing.

Usage (from backend/, with the API running on :8000):
    python -m scripts.validate_city_import
    python -m scripts.validate_city_import --api http://localhost:8000
    python -m scripts.validate_city_import --skip-api
"""
from __future__ import annotations

import argparse
import json
import sys
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Dict, List, Optional, Tuple

from sqlalchemy import func, select

from app.database import SessionLocal
from app.models import AirQuality, Alert, Building, EnergyReading, TrafficReading

EXPECTED_BUILDINGS = 491
ALLOWED_TYPES = {
    "hospital", "clinic", "education", "government", "industrial",
    "commercial", "residential", "transport", "other",
}
# Must match frontend/src/config/analytics.ts
RANGE = {"start_time": "2026-11-01T09:00:00", "end_time": "2026-12-01T09:00:00"}
FARIDABAD = (28.20, 28.65, 77.15, 77.55)

results: List[Tuple[bool, str, str]] = []


def check(passed: bool, title: str, detail: str = "") -> None:
    results.append((bool(passed), title, detail))


def api_get(base: str, path: str, params: Optional[Dict[str, Any]] = None) -> Any:
    url = f"{base}{path}"
    if params:
        url += "?" + urllib.parse.urlencode(params)
    with urllib.request.urlopen(url, timeout=60) as response:
        return json.load(response)


def api_post(base: str, path: str, body: Dict[str, Any]) -> Any:
    request = urllib.request.Request(
        f"{base}{path}",
        data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(request, timeout=120) as response:
        return json.load(response)


def validate_database(db) -> Dict[str, Any]:
    total = db.scalar(select(func.count()).select_from(Building))
    check(total == EXPECTED_BUILDINGS, "Exactly 491 buildings", f"found {total}")

    synthetic = db.scalar(
        select(func.count()).select_from(Building).where(Building.osm_id.is_(None))
    )
    check(synthetic == 0, "No synthetic building remains",
          f"{synthetic} rows without an osm_id")

    distinct_osm = db.scalar(select(func.count(func.distinct(Building.osm_id))))
    check(distinct_osm == total, "No duplicate osm_id",
          f"{distinct_osm} distinct osm_id across {total} rows")

    missing_coords = db.scalar(
        select(func.count()).select_from(Building).where(
            Building.latitude.is_(None) | Building.longitude.is_(None)
        )
    )
    check(missing_coords == 0, "Every building has coordinates",
          f"{missing_coords} missing")

    minlat, maxlat, minlon, maxlon = FARIDABAD
    out_of_bounds = db.scalar(
        select(func.count()).select_from(Building).where(
            (Building.latitude < minlat) | (Building.latitude > maxlat)
            | (Building.longitude < minlon) | (Building.longitude > maxlon)
        )
    )
    check(out_of_bounds == 0, "All coordinates inside Faridabad",
          f"{out_of_bounds} outside the bounding box")

    types = dict(
        db.execute(
            select(Building.building_type, func.count()).group_by(Building.building_type)
        ).all()
    )
    unexpected = set(types) - ALLOWED_TYPES
    check(not unexpected, "building_type values all in the agreed vocabulary",
          f"unexpected: {unexpected}" if unexpected else ", ".join(
              f"{k}={v}" for k, v in sorted(types.items(), key=lambda kv: -kv[1])))
    check(types.get("transport", 0) == 8, "8 metro stations typed `transport`",
          f"transport={types.get('transport', 0)}")

    # Nothing may have been fabricated into floors/area during import.
    floors_known = db.scalar(
        select(func.count()).select_from(Building).where(Building.floors.is_not(None))
    )
    area_known = db.scalar(
        select(func.count()).select_from(Building).where(Building.area.is_not(None))
    )
    check(floors_known == 491, "All 491 buildings have floor counts",
          f"{floors_known} non-null floors, {total - floors_known} left NULL")
    check(area_known == 491, "All 491 buildings have footprint areas",
          f"{area_known} non-null areas, {total - area_known} left NULL")

    # No curated footprint should be zone-sized; a land-use polygon would be.
    biggest = db.scalar(select(func.max(Building.area)))
    check(biggest is not None and biggest < 50_000,
          "No building carries a land-use-zone area",
          f"largest footprint {biggest:,.0f} m2")

    counts = {}
    for model, label in (
        (EnergyReading, "energy_readings"),
        (TrafficReading, "traffic_readings"),
        (AirQuality, "air_quality_readings"),
        (Alert, "alerts"),
    ):
        counts[label] = db.scalar(select(func.count()).select_from(model))

    expected_readings = EXPECTED_BUILDINGS * 30 * 24
    for label in ("energy_readings", "traffic_readings", "air_quality_readings"):
        check(counts[label] == expected_readings, f"{label}: 30 days hourly for every building",
              f"{counts[label]:,} rows (expected {expected_readings:,})")

    # Every building must actually have telemetry, or the 3D scene shows
    # buildings the analytics know nothing about.
    with_energy = db.scalar(
        select(func.count(func.distinct(EnergyReading.building_id)))
    )
    check(with_energy == total, "Every building has energy readings",
          f"{with_energy} of {total}")

    orphan_alerts = db.scalar(
        select(func.count()).select_from(Alert).where(
            Alert.building_id.is_not(None)
            & Alert.building_id.not_in(select(Building.id))
        )
    )
    check(orphan_alerts == 0, "No alert points at a missing building",
          f"{orphan_alerts} orphaned")

    return {"types": types, "counts": counts, "total": total}


def validate_api(base: str, db_facts: Dict[str, Any]) -> None:
    try:
        buildings = api_get(base, "/buildings", {"limit": 500})
    except (urllib.error.URLError, TimeoutError) as exc:
        check(False, "API reachable", f"{exc} â€” is the backend running on {base}?")
        return
    check(True, "API reachable", base)

    check(len(buildings) == EXPECTED_BUILDINGS, "GET /buildings returns all 491",
          f"{len(buildings)} returned (limit=500)")

    null_floors = sum(1 for b in buildings if b["floors"] is None)
    null_area = sum(1 for b in buildings if b["area"] is None)
    check(null_floors == 0 and null_area == 0,
          "All building dimensions survive serialisation",
          f"floors null={null_floors}, area null={null_area}")
    estimated_areas = sum(1 for b in buildings if b.get("area_is_estimated") is True)
    estimated_floors = sum(1 for b in buildings if b.get("floors_are_estimated") is True)
    original_areas = sum(1 for b in buildings if b.get("area_is_estimated") is False)
    original_floors = sum(1 for b in buildings if b.get("floors_are_estimated") is False)

    check(estimated_areas == 355, "Estimated footprint flags preserved", f"{estimated_areas} estimated areas")
    check(estimated_floors == 468, "Estimated floor flags preserved", f"{estimated_floors} estimated floors")
    check(original_areas == 136, "Original OSM footprint flags preserved", f"{original_areas} original areas")
    check(original_floors == 23, "Original OSM floor flags preserved", f"{original_floors} original floor counts")

    zero_floors = sum(1 for b in buildings if b["floors"] == 0 or b["area"] == 0)
    check(zero_floors == 0, "No field was coerced to zero", f"{zero_floors} zero values")

    has_coords = sum(
        1 for b in buildings if b["latitude"] is not None and b["longitude"] is not None
    )
    check(has_coords == len(buildings), "API exposes coordinates for the 3D scene",
          f"{has_coords} of {len(buildings)}")

    dashboard = api_get(base, "/analytics/dashboard", RANGE)
    check(dashboard["buildings"] == EXPECTED_BUILDINGS,
          "City KPIs describe all 491 buildings", f"{dashboard['buildings']}")
    check(dashboard["energy"]["reading_count"] > 0
          and dashboard["traffic"]["total_vehicles"] > 0
          and dashboard["air_quality"]["average_aqi"] > 0,
          "City-wide energy / traffic / AQI KPIs are populated",
          f"energy={dashboard['energy']['reading_count']:,} readings, "
          f"vehicles={dashboard['traffic']['total_vehicles']:,}, "
          f"AQI={dashboard['air_quality']['average_aqi']}")
    check(dashboard["alerts"]["total"] > 0, "Alerts present",
          f"{dashboard['alerts']['open_count']} open of {dashboard['alerts']['total']}")

    by_building = api_get(
        base, "/analytics/energy/by-building", {**RANGE, "limit": 500}
    )
    check(len(by_building) == EXPECTED_BUILDINGS,
          "Energy comparison covers every building", f"{len(by_building)} rows")

    unknown = [r for r in by_building if r["intensity_w_per_m2"] is None]
    zeros = [r for r in by_building if r["intensity_w_per_m2"] == 0]
    check(len(unknown) == 0 and not zeros,
          "All buildings report nonzero energy intensity",
          f"{len(unknown)} unknown, {len(by_building) - len(unknown)} computed, "
          f"{len(zeros)} zeros")

    by_type = api_get(base, "/analytics/energy/by-building-type", RANGE)
    check(len(by_type) == len(db_facts["types"]),
          "Energy grouped by all nine building types", f"{len(by_type)} groups")
    ordered = [t for t in by_type if t["intensity_w_per_m2"] is not None]
    check(ordered == sorted(ordered, key=lambda t: -t["intensity_w_per_m2"]),
          "Type ranking sorted by intensity with nulls last",
          " > ".join(f"{t['building_type']}({t['intensity_w_per_m2']:.1f})" for t in ordered[:4]))

    traffic = api_get(base, "/analytics/traffic/congestion-distribution", RANGE)
    check(len(traffic) >= 2, "Congestion distribution populated",
          ", ".join(f"{t['congestion_level']}={t['reading_count']:,}" for t in traffic))

    peaks = api_get(base, "/analytics/traffic/peak-hours", RANGE)
    check(len(peaks) > 0, "Traffic peak hours populated", f"{len(peaks)} hours ranked")

    categories = api_get(base, "/analytics/air-quality/categories", RANGE)
    check(len(categories) > 0, "AQI category distribution populated",
          ", ".join(str(c.get("category")) for c in categories))

    cross = api_get(base, "/analytics/cross/traffic-vs-air-quality", RANGE)
    levels = {c["congestion_level"]: c["average_aqi"] for c in cross["by_congestion_level"]}
    monotonic = (
        "low" in levels and "medium" in levels and "high" in levels
        and levels["low"] < levels["medium"] < levels["high"]
    )
    check(monotonic, "AQI rises with congestion (association is legible)",
          ", ".join(f"{k}={v}" for k, v in levels.items())
          + f", r={cross['correlation_vehicles_vs_aqi']}")

    anomalies = api_get(base, "/ml/anomalies/energy", {**RANGE, "limit": 8})
    rows = anomalies["anomalies"] if isinstance(anomalies, dict) else anomalies
    has_fields = bool(rows) and all(
        r.get("observed_value") is not None and r.get("expected_value") is not None
        for r in rows
    )
    check(has_fields, "Anomalies report observed vs expected",
          f"{len(rows)} anomalies, first z={rows[0]['z_score']}" if rows else "none")

    # Forecast must work for a building of every type, including the new ones.
    failures = []
    sample: Dict[str, int] = {}
    for row in buildings:
        sample.setdefault(row["building_type"], row["id"])
    for building_type, building_id in sorted(sample.items()):
        try:
            forecast = api_post(base, "/ml/energy/forecast", {
                "building_id": building_id, "horizon_hours": 6, "persist": False,
            })
            points = forecast.get("points") or []
            if len(points) != 6:
                failures.append(f"{building_type}: {len(points)} points")
        except Exception as exc:  # noqa: BLE001 - report, do not mask
            failures.append(f"{building_type}: {exc}")
    check(not failures, "6h forecast works for all nine building types",
          "; ".join(failures) if failures else f"{len(sample)} types x 6 points")


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Validate the imported city, DB and API.")
    parser.add_argument("--api", default="http://localhost:8000")
    parser.add_argument("--skip-api", action="store_true")
    args = parser.parse_args(argv)

    db = SessionLocal()
    try:
        facts = validate_database(db)
    finally:
        db.close()

    if not args.skip_api:
        validate_api(args.api, facts)

    line = "=" * 78
    print(line)
    print("CITY IMPORT VALIDATION")
    print(line)
    for passed, title, detail in results:
        print(f"  [{'PASS' if passed else 'FAIL'}] {title}")
        if detail:
            print(f"         {detail}")

    failed = [t for ok, t, _ in results if not ok]
    print()
    if failed:
        print(f"{len(failed)} of {len(results)} CHECKS FAILED: {failed}")
        print(line)
        return 1
    print(f"ALL {len(results)} CHECKS PASSED")
    print(line)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

