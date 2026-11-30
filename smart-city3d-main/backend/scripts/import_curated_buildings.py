"""Import the 491 curated Faridabad buildings into the `buildings` table.

SOURCE
    data/osm_faridabad_curated.csv — the approved output of the curation phase
    (see data/osm_faridabad_curation_report.md). Read-only here.

WHAT IS AND IS NOT WRITTEN
    Written : name, address, building_type, floors, area, latitude, longitude,
              osm_id, osm_type.
    Not written: floors or area for records where OSM does not know them. Those
              stay NULL. The 3D scene applies a presentation-only fallback
              height for unknown floors and that value is never persisted.
    Not written: site_area_m2. A campus outline is not a building footprint,
              and `area` feeds energy intensity (consumption / area), so a
              242,096 m2 hospital site in that column would understate the
              hospital's intensity by two orders of magnitude.

IDEMPOTENCY
    Rows are matched on the unique `osm_id`. Re-running updates in place rather
    than inserting a second copy, so the import can be repeated safely.

SYNTHETIC BUILDINGS
    --purge-synthetic deletes every building with no osm_id (the 20 seeded demo
    rows) together with their readings, predictions and alerts. This is
    destructive and is off by default.

Usage (from backend/):
    python -m scripts.import_curated_buildings --dry-run
    python -m scripts.import_curated_buildings --purge-synthetic
"""
from __future__ import annotations

import argparse
import csv
import sys
from pathlib import Path
from typing import Dict, List, Optional

from sqlalchemy import delete, func, select

from app.database import SessionLocal
from app.models import AirQuality, Alert, Building, EnergyReading, Prediction, TrafficReading

DEFAULT_SOURCE = "data/osm_faridabad_curated.csv"

# Mirrors the approved curation vocabulary. Import refuses anything outside it
# rather than quietly loading a type the dashboard has no handling for.
ALLOWED_TYPES = {
    "hospital", "clinic", "education", "government", "industrial",
    "commercial", "residential", "transport", "other",
}


def _optional_int(value: str) -> Optional[int]:
    value = (value or "").strip()
    return int(float(value)) if value else None


def _optional_float(value: str) -> Optional[float]:
    value = (value or "").strip()
    return float(value) if value else None


def _optional_str(value: str, limit: int) -> Optional[str]:
    value = (value or "").strip()
    if not value:
        return None
    return value[:limit]


def load_rows(path: Path) -> List[Dict[str, object]]:
    """Parse the curated CSV into insert-ready dicts, validating as we go."""
    with path.open(newline="", encoding="utf-8") as handle:
        raw = list(csv.DictReader(handle))

    rows: List[Dict[str, object]] = []
    problems: List[str] = []

    for record in raw:
        osm_id = record["osm_id"].strip()
        lat = _optional_float(record["latitude"])
        lon = _optional_float(record["longitude"])
        building_type = record["building_type"].strip()

        if not osm_id:
            problems.append(f"{record['source_id']}: missing osm_id")
            continue
        if lat is None or lon is None:
            problems.append(f"{record['source_id']}: missing coordinates")
            continue
        if building_type not in ALLOWED_TYPES:
            problems.append(f"{record['source_id']}: unknown type {building_type!r}")
            continue

        rows.append({
            "osm_id": int(osm_id),
            "osm_type": _optional_str(record["osm_type"], 10),
            "name": record["name"].strip()[:100],
            "address": _optional_str(record["address"], 255),
            "building_type": building_type,
            "floors": _optional_int(record["floors"]),
            "area": _optional_float(record["area"]),
            "latitude": lat,
            "longitude": lon,
        })

    if problems:
        print(f"  REFUSED {len(problems)} row(s):")
        for line in problems[:10]:
            print(f"    {line}")
        raise SystemExit("Input failed validation; nothing was written.")

    return rows


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Import curated OSM buildings into PostgreSQL.")
    parser.add_argument("--source", default=DEFAULT_SOURCE)
    parser.add_argument("--dry-run", action="store_true", help="Parse and report; write nothing.")
    parser.add_argument(
        "--purge-synthetic",
        action="store_true",
        help="Delete buildings with no osm_id (and their readings) before importing.",
    )
    args = parser.parse_args(argv)

    path = Path(args.source)
    if not path.exists():
        print(f"ERROR: {path} not found. Run scripts.curate_osm_buildings first.")
        return 1

    rows = load_rows(path)
    print("IMPORT CURATED FARIDABAD BUILDINGS")
    print(f"  source : {path}")
    print(f"  parsed : {len(rows)} rows, all validated")
    print(f"  floors known : {sum(1 for r in rows if r['floors'] is not None)}")
    print(f"  area known   : {sum(1 for r in rows if r['area'] is not None)}")
    print(f"  address known: {sum(1 for r in rows if r['address'] is not None)}")

    if args.dry_run:
        print("\n--dry-run: nothing written.")
        return 0

    session = SessionLocal()
    try:
        existing = {
            osm_id: bid
            for bid, osm_id in session.execute(
                select(Building.id, Building.osm_id).where(Building.osm_id.is_not(None))
            ).all()
        }

        if args.purge_synthetic:
            synthetic = [
                bid for (bid,) in session.execute(
                    select(Building.id).where(Building.osm_id.is_(None))
                ).all()
            ]
            if synthetic:
                # Readings cascade via the ORM relationships, but Alert.building_id
                # is nullable with no delete-orphan, so its rows would be orphaned
                # with a dangling reference. Remove them explicitly first.
                for model in (EnergyReading, TrafficReading, AirQuality, Prediction, Alert):
                    session.execute(
                        delete(model).where(model.building_id.in_(synthetic))
                    )
                session.execute(delete(Building).where(Building.id.in_(synthetic)))
                session.flush()
                print(f"\n  purged {len(synthetic)} synthetic building(s) and their telemetry")

        inserted = updated = 0
        for row in rows:
            building_id = existing.get(row["osm_id"])
            if building_id is None:
                session.add(Building(**row))
                inserted += 1
            else:
                building = session.get(Building, building_id)
                for key, value in row.items():
                    setattr(building, key, value)
                updated += 1

        session.commit()

        total = session.scalar(select(func.count()).select_from(Building))
        no_osm = session.scalar(
            select(func.count()).select_from(Building).where(Building.osm_id.is_(None))
        )
        by_type = session.execute(
            select(Building.building_type, func.count())
            .group_by(Building.building_type)
            .order_by(func.count().desc())
        ).all()

        print(f"\n  inserted : {inserted}")
        print(f"  updated  : {updated}")
        print(f"  buildings in table : {total}")
        print(f"  without osm_id     : {no_osm}")
        print("\n  BY TYPE")
        for name, count in by_type:
            print(f"    {name:<14}{count:>5}")
        return 0
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


if __name__ == "__main__":
    raise SystemExit(main())
