"""Seed the Smart City Analytics database with realistic, reproducible demo data.

This is a standalone developer tool. It lives outside `app/` on purpose: it
imports the application's models and DB config, but no application code ever
imports it, so seeding logic can never leak into routers or services.

Run from the backend/ directory:

    python -m scripts.seed_database                  # seed an empty database
    python -m scripts.seed_database --reset --yes    # wipe seedable tables, reseed
    python -m scripts.seed_database --verify-only    # check an already-seeded DB

Determinism: a given (--seed, --days, --buildings, --end-date) always produces
byte-identical data. --end-date defaults to today (UTC) so dashboards show
recent data; pass it explicitly to pin runs across days.
"""
from __future__ import annotations

import argparse
import math
import random
import sys
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

# Support `python scripts/seed_database.py` as well as `python -m scripts.seed_database`.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import func, insert, select, text
from sqlalchemy.orm import Session

from app.database import SessionLocal
from app.models import (
    AirQuality,
    Alert,
    Building,
    EnergyReading,
    Prediction,
    TrafficReading,
)

# --------------------------------------------------------------------------
# Vocabularies. These MUST match the Literal types in app/schemas/, otherwise
# the API would 500 while serializing seeded rows (the DB columns themselves
# are plain String and would happily accept anything).
# --------------------------------------------------------------------------
CONGESTION_LOW, CONGESTION_MEDIUM, CONGESTION_HIGH = "low", "medium", "high"

SEVERITY_LOW = "low"
SEVERITY_MEDIUM = "medium"
SEVERITY_HIGH = "high"
SEVERITY_CRITICAL = "critical"

# alert_type / prediction_type have no enum in the schemas; these are the
# conventions this project seeds with.
ALERT_HIGH_ENERGY = "high_energy_consumption"
ALERT_SEVERE_CONGESTION = "severe_congestion"
ALERT_POOR_AIR_QUALITY = "poor_air_quality"
ALERT_CITYWIDE_ADVISORY = "citywide_advisory"

PREDICTION_ENERGY = "energy_consumption"
PREDICTION_TRAFFIC = "traffic_volume"

DEFAULT_SEED = 42
DEFAULT_DAYS = 30
DEFAULT_BUILDINGS = 20
INSERT_CHUNK = 1000

# Tables this script owns. Order matters for deletion: children before parents.
SEEDABLE_MODELS = (EnergyReading, TrafficReading, AirQuality, Alert, Prediction, Building)


@dataclass(frozen=True)
class BuildingProfile:
    """Per-building-type physical + behavioural characteristics.

    `curve` is a 24-slot hour-of-day occupancy multiplier (0..1) that drives
    energy demand and indoor CO2. It is what makes an office look different
    from a hospital in the data instead of every building being noise.
    """

    building_type: str
    base_load_w_per_m2: float
    weekend_factor: float
    power_factor_range: Tuple[float, float]
    floors_range: Tuple[int, int]
    area_range: Tuple[float, float]
    peak_vehicles_range: Tuple[int, int]
    aqi_bias: float
    curve: Tuple[float, ...]


PROFILES: Tuple[BuildingProfile, ...] = (
    BuildingProfile(
        building_type="residential",
        base_load_w_per_m2=9.0,
        weekend_factor=1.05,
        power_factor_range=(0.90, 0.96),
        floors_range=(3, 18),
        area_range=(1200.0, 14000.0),
        peak_vehicles_range=(380, 900),
        aqi_bias=-4.0,
        # Morning + evening peaks, midday dip: people leave for work.
        curve=(0.45, 0.40, 0.38, 0.36, 0.38, 0.50, 0.70, 0.90, 0.85, 0.65, 0.55, 0.52,
               0.55, 0.55, 0.58, 0.62, 0.72, 0.88, 1.00, 0.98, 0.92, 0.82, 0.68, 0.55),
    ),
    BuildingProfile(
        building_type="commercial",
        base_load_w_per_m2=20.0,
        weekend_factor=0.90,
        power_factor_range=(0.86, 0.94),
        floors_range=(1, 6),
        area_range=(2000.0, 22000.0),
        peak_vehicles_range=(700, 1600),
        aqi_bias=3.0,
        # Retail hours: ramps up late morning, sustained through evening.
        curve=(0.22, 0.20, 0.18, 0.18, 0.20, 0.25, 0.35, 0.50, 0.70, 0.85, 0.92, 0.95,
               0.98, 1.00, 0.98, 0.96, 0.94, 0.92, 0.88, 0.80, 0.65, 0.45, 0.32, 0.26),
    ),
    BuildingProfile(
        building_type="industrial",
        base_load_w_per_m2=35.0,
        weekend_factor=0.50,
        power_factor_range=(0.80, 0.90),
        floors_range=(1, 3),
        area_range=(5000.0, 40000.0),
        peak_vehicles_range=(300, 800),
        aqi_bias=12.0,
        # Shift work: never fully off, strong day shift.
        curve=(0.58, 0.56, 0.55, 0.55, 0.58, 0.68, 0.85, 0.95, 1.00, 0.98, 0.96, 0.94,
               0.90, 0.94, 0.96, 0.95, 0.90, 0.80, 0.72, 0.68, 0.65, 0.62, 0.60, 0.59),
    ),
    BuildingProfile(
        building_type="hospital",
        base_load_w_per_m2=30.0,
        weekend_factor=0.95,
        power_factor_range=(0.88, 0.95),
        floors_range=(4, 12),
        area_range=(8000.0, 45000.0),
        peak_vehicles_range=(500, 1200),
        aqi_bias=0.0,
        # 24/7 operation: shallow night dip only.
        curve=(0.78, 0.75, 0.73, 0.72, 0.74, 0.80, 0.88, 0.94, 0.98, 1.00, 0.99, 0.97,
               0.95, 0.96, 0.97, 0.95, 0.92, 0.90, 0.88, 0.86, 0.84, 0.82, 0.81, 0.79),
    ),
    BuildingProfile(
        building_type="school",
        base_load_w_per_m2=12.0,
        weekend_factor=0.20,
        power_factor_range=(0.88, 0.95),
        floors_range=(1, 5),
        area_range=(2500.0, 18000.0),
        peak_vehicles_range=(250, 700),
        aqi_bias=-2.0,
        # Sharp school-day window, near-dark overnight and at weekends.
        curve=(0.14, 0.12, 0.12, 0.12, 0.13, 0.18, 0.35, 0.65, 0.92, 1.00, 0.98, 0.96,
               0.94, 0.92, 0.85, 0.70, 0.48, 0.32, 0.24, 0.20, 0.18, 0.16, 0.15, 0.14),
    ),
    BuildingProfile(
        building_type="office",
        base_load_w_per_m2=18.0,
        weekend_factor=0.15,
        power_factor_range=(0.87, 0.95),
        floors_range=(5, 30),
        area_range=(3000.0, 35000.0),
        peak_vehicles_range=(600, 1500),
        aqi_bias=2.0,
        # Classic 9-5 with a slight lunch dip.
        curve=(0.18, 0.16, 0.15, 0.15, 0.16, 0.20, 0.30, 0.55, 0.85, 0.95, 1.00, 0.98,
               0.92, 0.95, 0.98, 0.95, 0.88, 0.70, 0.45, 0.30, 0.24, 0.21, 0.20, 0.19),
    ),
)

# City-wide traffic shape: twin rush-hour peaks on weekdays, flat midday bump
# at weekends.
TRAFFIC_CURVE_WEEKDAY = (
    0.10, 0.06, 0.05, 0.05, 0.08, 0.18, 0.42, 0.78, 1.00, 0.82, 0.62, 0.58,
    0.62, 0.60, 0.62, 0.70, 0.85, 1.00, 0.92, 0.72, 0.55, 0.42, 0.28, 0.17,
)
TRAFFIC_CURVE_WEEKEND = (
    0.22, 0.15, 0.10, 0.08, 0.08, 0.10, 0.16, 0.24, 0.36, 0.50, 0.66, 0.78,
    0.85, 0.88, 0.90, 0.88, 0.82, 0.75, 0.68, 0.60, 0.52, 0.44, 0.36, 0.28,
)

STREETS = (
    "Aurora Ave", "Birchwood Rd", "Copperfield Ln", "Dunbar St", "Elmgrove Way",
    "Fairmont Blvd", "Granite Row", "Harborview Dr", "Ironbridge St", "Juniper Cres",
    "Kingsley Ave", "Lakeshore Blvd", "Maplewood Dr", "Northgate St", "Orchard Rise",
    "Pinecrest Ave", "Quarry Bend", "Riverside Walk", "Summit Ridge", "Thornfield Rd",
)
DISTRICTS = ("Northside", "Riverbend", "Old Town", "Harbor District", "Westfield", "Midtown")

NAME_PARTS: Dict[str, Tuple[str, ...]] = {
    "residential": ("Willow Court", "Cedar Heights", "Marina Residences", "Parkview Apartments"),
    "commercial": ("Grand Bazaar", "Crossroads Retail", "Lantern Market Hall", "Union Arcade"),
    "industrial": ("Foundry Works", "Delta Logistics Hub", "Ironline Plant", "Cargo Terminal"),
    "hospital": ("St. Aurelia Hospital", "Riverbend Medical Center", "Northgate Clinic", "Mercy General"),
    "school": ("Fielding Primary", "Hollow Brook School", "Summit Academy", "Lakeside College"),
    "office": ("Meridian Tower", "Beacon Offices", "Atlas Business Center", "Quantum Works"),
}


def seasonal_factor(day_of_year: int) -> float:
    """Mild annual heating/cooling swing (±12%) so long-range trends exist."""
    return 1.0 + 0.12 * math.cos(2 * math.pi * (day_of_year - 15) / 365.0)


def clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


# --------------------------------------------------------------------------
# Generation
# --------------------------------------------------------------------------
def build_buildings(rng: random.Random, count: int) -> List[dict]:
    """One row per building, cycling through every profile type."""
    rows: List[dict] = []
    for i in range(count):
        profile = PROFILES[i % len(PROFILES)]
        base_name = NAME_PARTS[profile.building_type][
            (i // len(PROFILES)) % len(NAME_PARTS[profile.building_type])
        ]
        name = f"{base_name} {i + 1}"
        address = (
            f"{rng.randint(1, 480)} {STREETS[i % len(STREETS)]}, "
            f"{DISTRICTS[i % len(DISTRICTS)]}"
        )
        rows.append(
            {
                "name": name[:100],
                "address": address[:255],
                "building_type": profile.building_type,
                "floors": rng.randint(*profile.floors_range),
                "area": round(rng.uniform(*profile.area_range), 1),
            }
        )
    return rows


@dataclass
class BuildingContext:
    """Per-building constants held stable across the whole time series, so a
    given building behaves consistently instead of re-rolling every hour."""

    building_id: int
    profile: BuildingProfile
    area: float
    peak_vehicles: int
    efficiency: float          # persistent building-specific offset
    power_factor: float


def build_contexts(rng: random.Random, buildings: Sequence[dict], ids: Sequence[int]) -> List[BuildingContext]:
    contexts: List[BuildingContext] = []
    by_type = {p.building_type: p for p in PROFILES}
    for row, building_id in zip(buildings, ids):
        profile = by_type[row["building_type"]]
        contexts.append(
            BuildingContext(
                building_id=building_id,
                profile=profile,
                area=row["area"],
                peak_vehicles=rng.randint(*profile.peak_vehicles_range),
                efficiency=rng.uniform(0.85, 1.18),
                power_factor=round(rng.uniform(*profile.power_factor_range), 3),
            )
        )
    return contexts


def generate_timeseries(
    rng: random.Random,
    contexts: Sequence[BuildingContext],
    start: datetime,
    hours: int,
) -> Tuple[List[dict], List[dict], List[dict], List[dict]]:
    """Generate energy, traffic and air-quality rows plus alert candidates.

    All three streams are produced in the same loop so they stay physically
    correlated: traffic load feeds outdoor AQI, and building occupancy feeds
    indoor CO2. That correlation is the whole point — Phase 9 needs signal to
    learn, not three independent noise generators.
    """
    energy_rows: List[dict] = []
    traffic_rows: List[dict] = []
    air_rows: List[dict] = []
    alert_candidates: List[dict] = []

    for ctx in contexts:
        profile = ctx.profile
        # Expected mean demand for this building, used as the alert threshold
        # reference so "high consumption" means high *for this building*.
        mean_curve = sum(profile.curve) / 24.0
        nominal_kw = ctx.area * profile.base_load_w_per_m2 / 1000.0 * mean_curve * ctx.efficiency

        for step in range(hours):
            ts = start + timedelta(hours=step)
            hour = ts.hour
            is_weekend = ts.weekday() >= 5
            season = seasonal_factor(ts.timetuple().tm_yday)

            # ---------------- Energy ----------------
            occupancy = profile.curve[hour]
            weekend_adj = profile.weekend_factor if is_weekend else 1.0
            kw = (
                ctx.area
                * profile.base_load_w_per_m2
                / 1000.0
                * occupancy
                * weekend_adj
                * season
                * ctx.efficiency
                * rng.gauss(1.0, 0.045)
            )
            kw = round(max(kw, 0.05), 3)

            voltage = round(clamp(rng.gauss(230.0, 3.0), 212.0, 246.0), 2)
            power_factor = round(clamp(rng.gauss(ctx.power_factor, 0.012), 0.80, 0.99), 3)
            # Physically consistent: P = V * I * pf  =>  I = P / (V * pf)
            current = round((kw * 1000.0) / (voltage * power_factor), 2)

            energy_rows.append(
                {
                    "building_id": ctx.building_id,
                    "timestamp": ts,
                    "energy_consumption": kw,
                    "voltage": voltage,
                    "current": current,
                    "power_factor": power_factor,
                }
            )

            # ---------------- Traffic ----------------
            traffic_curve = TRAFFIC_CURVE_WEEKEND if is_weekend else TRAFFIC_CURVE_WEEKDAY
            load = traffic_curve[hour] * rng.gauss(1.0, 0.10)
            load = clamp(load, 0.0, 1.25)
            vehicle_count = max(0, int(ctx.peak_vehicles * load))

            # Speed falls as the road loads up; never below a crawl.
            average_speed = round(clamp(58.0 * (1.0 - 0.72 * min(load, 1.05)) + rng.gauss(0, 2.0), 8.0, 75.0), 2)

            if load < 0.35:
                congestion = CONGESTION_LOW
            elif load < 0.72:
                congestion = CONGESTION_MEDIUM
            else:
                congestion = CONGESTION_HIGH

            traffic_rows.append(
                {
                    "building_id": ctx.building_id,
                    "timestamp": ts,
                    "vehicle_count": vehicle_count,
                    "average_speed": average_speed,
                    "congestion_level": congestion,
                    "created_at": ts,
                }
            )

            # ---------------- Air quality ----------------
            # Outdoor AQI tracks traffic load; indoor CO2 tracks occupancy.
            aqi_value = (
                42.0
                + profile.aqi_bias
                + 58.0 * load
                + 10.0 * (season - 1.0) * 8.0
                + rng.gauss(0, 7.0)
            )
            aqi = int(clamp(aqi_value, 8, 290))
            pm2_5 = round(clamp(aqi * 0.45 + rng.gauss(0, 2.5), 0.5, 200.0), 2)
            pm10 = round(clamp(pm2_5 * rng.uniform(1.4, 2.3), 1.0, 420.0), 2)
            co2 = round(clamp(400.0 + 280.0 * occupancy + rng.gauss(0, 22.0), 380.0, 1400.0), 1)

            air_rows.append(
                {
                    "building_id": ctx.building_id,
                    "timestamp": ts,
                    "aqi": aqi,
                    "pm2_5": pm2_5,
                    "pm10": pm10,
                    "co2_level": co2,
                    "created_at": ts,
                }
            )

            # ---------------- Alert candidates ----------------
            if nominal_kw > 0 and kw > 1.75 * nominal_kw:
                ratio = kw / nominal_kw
                alert_candidates.append(
                    {
                        "building_id": ctx.building_id,
                        "alert_type": ALERT_HIGH_ENERGY,
                        "severity": SEVERITY_CRITICAL if ratio > 2.3 else SEVERITY_HIGH,
                        "message": (
                            f"Energy demand {kw:.1f} kW is {ratio:.1f}x the expected "
                            f"baseline for this building."
                        ),
                        "timestamp": ts,
                    }
                )
            if congestion == CONGESTION_HIGH and load > 0.95:
                alert_candidates.append(
                    {
                        "building_id": ctx.building_id,
                        "alert_type": ALERT_SEVERE_CONGESTION,
                        "severity": SEVERITY_HIGH if load < 1.12 else SEVERITY_CRITICAL,
                        "message": (
                            f"Severe congestion: {vehicle_count} vehicles/h at "
                            f"{average_speed:.0f} km/h."
                        ),
                        "timestamp": ts,
                    }
                )
            if aqi > 165:
                alert_candidates.append(
                    {
                        "building_id": ctx.building_id,
                        "alert_type": ALERT_POOR_AIR_QUALITY,
                        "severity": SEVERITY_CRITICAL if aqi > 220 else SEVERITY_HIGH,
                        "message": f"Air quality unhealthy: AQI {aqi}, PM2.5 {pm2_5:.1f} ug/m3.",
                        "timestamp": ts,
                    }
                )

    return energy_rows, traffic_rows, air_rows, alert_candidates


def build_alerts(
    rng: random.Random,
    candidates: List[dict],
    end: datetime,
    target: int = 180,
    minimum: int = 100,
) -> List[dict]:
    """Turn threshold breaches into alert rows, plus a few city-wide notices.

    Candidates are sampled down so alerts stay a curated signal rather than
    one row per breach (which would produce thousands).
    """
    rows: List[dict] = []

    if candidates:
        take = min(max(target, minimum), len(candidates))
        chosen = rng.sample(candidates, take)
        chosen.sort(key=lambda c: c["timestamp"])
        for cand in chosen:
            created = cand["timestamp"]
            age_hours = (end - created).total_seconds() / 3600.0
            # Older alerts are more likely to have been dealt with.
            resolved = rng.random() < clamp(age_hours / (24 * 21), 0.0, 0.85)
            resolved_at = (
                created + timedelta(hours=rng.uniform(0.5, 60.0)) if resolved else None
            )
            if resolved_at is not None and resolved_at > end:
                resolved_at, resolved = None, False
            rows.append(
                {
                    "building_id": cand["building_id"],
                    "alert_type": cand["alert_type"],
                    "severity": cand["severity"],
                    "message": cand["message"][:500],
                    "is_resolved": resolved,
                    "resolved_at": resolved_at,
                    "created_at": created,
                    "updated_at": resolved_at or created,
                }
            )

    # City-wide advisories exercise the nullable building_id path.
    citywide = (
        (SEVERITY_MEDIUM, "City-wide smog advisory: limit outdoor activity this afternoon."),
        (SEVERITY_HIGH, "Regional air quality warning issued by the environment agency."),
        (SEVERITY_LOW, "Scheduled grid maintenance may affect metering overnight."),
        (SEVERITY_MEDIUM, "Major road closure downtown; expect elevated congestion."),
        (SEVERITY_HIGH, "Heat advisory: peak electrical demand expected across the network."),
        (SEVERITY_LOW, "Sensor firmware rollout completed across the monitoring fleet."),
    )
    for severity, message in citywide:
        created = end - timedelta(hours=rng.uniform(6, 24 * 20))
        resolved = rng.random() < 0.5
        rows.append(
            {
                "building_id": None,
                "alert_type": ALERT_CITYWIDE_ADVISORY,
                "severity": severity,
                "message": message,
                "is_resolved": resolved,
                "resolved_at": created + timedelta(hours=rng.uniform(2, 48)) if resolved else None,
                "created_at": created,
                "updated_at": created,
            }
        )

    return rows


def build_predictions(
    rng: random.Random,
    contexts: Sequence[BuildingContext],
    end: datetime,
) -> List[dict]:
    """Seed/demo forecast rows for the 24h after the historical window.

    NOTE: these are NOT machine-learning outputs. They are generated from the
    same deterministic curves as the historical data, with deliberate error
    injected, so the Prediction table and its API are exercisable before
    Phase 9 trains real models. Phase 9 should overwrite these.
    """
    rows: List[dict] = []
    for ctx in contexts:
        profile = ctx.profile

        for h in range(24):
            target_ts = end + timedelta(hours=h)
            occupancy = profile.curve[target_ts.hour]
            weekend_adj = profile.weekend_factor if target_ts.weekday() >= 5 else 1.0
            season = seasonal_factor(target_ts.timetuple().tm_yday)
            truth = (
                ctx.area * profile.base_load_w_per_m2 / 1000.0
                * occupancy * weekend_adj * season * ctx.efficiency
            )
            # Inject forecast error so predicted != actual, as with a real model.
            predicted = round(max(truth * rng.gauss(1.0, 0.08), 0.05), 3)
            rows.append(
                {
                    "building_id": ctx.building_id,
                    "prediction_type": PREDICTION_ENERGY,
                    "predicted_value": predicted,
                    "confidence_score": None if rng.random() < 0.10 else round(rng.uniform(0.62, 0.96), 3),
                    "target_timestamp": target_ts,
                    "created_at": end,
                    "updated_at": end,
                }
            )

        for h in range(0, 24, 2):
            target_ts = end + timedelta(hours=h)
            curve = TRAFFIC_CURVE_WEEKEND if target_ts.weekday() >= 5 else TRAFFIC_CURVE_WEEKDAY
            truth = ctx.peak_vehicles * curve[target_ts.hour]
            rows.append(
                {
                    "building_id": ctx.building_id,
                    "prediction_type": PREDICTION_TRAFFIC,
                    "predicted_value": round(max(truth * rng.gauss(1.0, 0.12), 0.0), 2),
                    "confidence_score": None if rng.random() < 0.10 else round(rng.uniform(0.55, 0.93), 3),
                    "target_timestamp": target_ts,
                    "created_at": end,
                    "updated_at": end,
                }
            )
    return rows


# --------------------------------------------------------------------------
# Persistence
# --------------------------------------------------------------------------
def chunked_insert(session: Session, model, rows: List[dict]) -> None:
    """executemany in chunks. Bulk Core insert rather than ORM objects: ~15k
    rows as ORM instances would mean 15k identity-map entries for no benefit,
    since nothing here needs post-insert object state."""
    if not rows:
        return
    for start in range(0, len(rows), INSERT_CHUNK):
        session.execute(insert(model), rows[start : start + INSERT_CHUNK])


def table_counts(session: Session) -> Dict[str, int]:
    return {
        model.__tablename__: session.scalar(select(func.count()).select_from(model))
        for model in SEEDABLE_MODELS
    }


def reset_tables(session: Session) -> None:
    """Empty the seedable tables and restart their identity sequences.

    TRUNCATE rather than DELETE so primary keys restart at 1: without this,
    ids keep climbing across reseeds and "building 1" means something
    different every run, which defeats the point of a reproducible dataset.
    Every table holding an FK into this set is listed explicitly, so no
    CASCADE is needed and nothing outside this set can be touched.
    """
    table_names = ", ".join(model.__tablename__ for model in SEEDABLE_MODELS)
    session.execute(text(f"TRUNCATE TABLE {table_names} RESTART IDENTITY"))
    session.commit()


# --------------------------------------------------------------------------
# Verification
# --------------------------------------------------------------------------
def verify_dataset(session: Session) -> bool:
    """Post-seed integrity checks. Returns True when everything passes."""
    ok = True
    print("\n--- Verification ---")

    counts = table_counts(session)
    for table, count in counts.items():
        print(f"  {table:<22} {count:>7}")

    expectations = {
        "buildings": 1,
        "energy_readings": 5000,
        "traffic_readings": 5000,
        "air_quality_readings": 5000,
        "alerts": 100,
        "predictions": 500,
    }
    print()
    for table, minimum in expectations.items():
        actual = counts.get(table, 0)
        status = "OK " if actual >= minimum else "LOW"
        if actual < minimum:
            ok = False
        print(f"  [{status}] {table:<22} {actual:>7} (expected >= {minimum})")

    # Orphans. Every child FK must resolve to a real building.
    building_ids = set(session.scalars(select(Building.id)).all())
    for model in (EnergyReading, TrafficReading, AirQuality, Prediction):
        bad = session.scalar(
            select(func.count()).select_from(model).where(model.building_id.notin_(building_ids))
        )
        if bad:
            ok = False
        print(f"  [{'OK ' if not bad else 'BAD'}] {model.__tablename__} orphan rows: {bad}")

    # Alerts may legitimately have building_id IS NULL, so exclude nulls.
    bad_alerts = session.scalar(
        select(func.count())
        .select_from(Alert)
        .where(Alert.building_id.isnot(None), Alert.building_id.notin_(building_ids))
    )
    if bad_alerts:
        ok = False
    print(f"  [{'OK ' if not bad_alerts else 'BAD'}] alerts orphan rows: {bad_alerts}")

    # Enum-equivalent values (enforced by Pydantic, not by the DB).
    bad_congestion = session.scalar(
        select(func.count())
        .select_from(TrafficReading)
        .where(TrafficReading.congestion_level.notin_([CONGESTION_LOW, CONGESTION_MEDIUM, CONGESTION_HIGH]))
    )
    bad_severity = session.scalar(
        select(func.count())
        .select_from(Alert)
        .where(Alert.severity.notin_([SEVERITY_LOW, SEVERITY_MEDIUM, SEVERITY_HIGH, SEVERITY_CRITICAL]))
    )
    if bad_congestion or bad_severity:
        ok = False
    print(f"  [{'OK ' if not bad_congestion else 'BAD'}] invalid congestion_level values: {bad_congestion}")
    print(f"  [{'OK ' if not bad_severity else 'BAD'}] invalid severity values: {bad_severity}")

    # Physical sanity, mirroring the Pydantic constraints.
    bad_pf = session.scalar(
        select(func.count()).select_from(EnergyReading).where(
            (EnergyReading.power_factor < 0) | (EnergyReading.power_factor > 1)
        )
    )
    bad_aqi = session.scalar(
        select(func.count()).select_from(AirQuality).where((AirQuality.aqi < 0) | (AirQuality.aqi > 500))
    )
    bad_negative = session.scalar(
        select(func.count()).select_from(EnergyReading).where(
            (EnergyReading.energy_consumption < 0) | (EnergyReading.voltage <= 0) | (EnergyReading.current < 0)
        )
    )
    bad_vehicles = session.scalar(
        select(func.count()).select_from(TrafficReading).where(TrafficReading.vehicle_count < 0)
    )
    if bad_pf or bad_aqi or bad_negative or bad_vehicles:
        ok = False
    print(f"  [{'OK ' if not bad_pf else 'BAD'}] power_factor outside 0..1: {bad_pf}")
    print(f"  [{'OK ' if not bad_aqi else 'BAD'}] aqi outside 0..500: {bad_aqi}")
    print(f"  [{'OK ' if not bad_negative else 'BAD'}] negative energy/voltage/current: {bad_negative}")
    print(f"  [{'OK ' if not bad_vehicles else 'BAD'}] negative vehicle_count: {bad_vehicles}")

    # Timestamp ranges.
    lo = session.scalar(select(func.min(EnergyReading.timestamp)))
    hi = session.scalar(select(func.max(EnergyReading.timestamp)))
    pred_lo = session.scalar(select(func.min(Prediction.target_timestamp)))
    pred_hi = session.scalar(select(func.max(Prediction.target_timestamp)))
    print(f"  readings span:    {lo}  ->  {hi}")
    print(f"  predictions span: {pred_lo}  ->  {pred_hi}")
    if lo is not None and hi is not None and lo >= hi:
        ok = False
        print("  [BAD] reading timestamps do not span a range")
    if pred_lo is not None and hi is not None and pred_lo < hi:
        print("  [WARN] predictions overlap historical window")

    # Resolved alerts must actually carry a resolution time.
    inconsistent = session.scalar(
        select(func.count()).select_from(Alert).where(
            ((Alert.is_resolved.is_(True)) & (Alert.resolved_at.is_(None)))
            | ((Alert.is_resolved.is_(False)) & (Alert.resolved_at.isnot(None)))
        )
    )
    if inconsistent:
        ok = False
    print(f"  [{'OK ' if not inconsistent else 'BAD'}] alerts with inconsistent resolved state: {inconsistent}")

    print(f"\n  RESULT: {'ALL CHECKS PASSED' if ok else 'CHECKS FAILED'}")
    return ok


# --------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------
def parse_args(argv: Optional[Sequence[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Seed the Smart City Analytics PostgreSQL database with demo data.",
    )
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED, help="RNG seed (default: 42).")
    parser.add_argument("--days", type=int, default=DEFAULT_DAYS, help="Days of history (default: 30).")
    parser.add_argument("--buildings", type=int, default=DEFAULT_BUILDINGS, help="Building count (default: 20).")
    parser.add_argument(
        "--end-date",
        type=lambda s: date.fromisoformat(s),
        default=None,
        help="Exclusive end date YYYY-MM-DD (default: today UTC). Pin this for byte-identical reruns.",
    )
    parser.add_argument(
        "--reset",
        action="store_true",
        help="Delete ALL rows from the six seedable tables before seeding.",
    )
    parser.add_argument("--yes", action="store_true", help="Skip the --reset confirmation prompt.")
    parser.add_argument("--verify-only", action="store_true", help="Run verification without seeding.")
    return parser.parse_args(argv)


def confirm_reset(counts: Dict[str, int], assume_yes: bool) -> bool:
    total = sum(counts.values())
    print("\n!! --reset will DELETE the following rows:")
    for table, count in counts.items():
        print(f"     {table:<22} {count:>7}")
    print(f"     {'TOTAL':<22} {total:>7}")
    if assume_yes:
        print("   --yes supplied; proceeding.")
        return True
    # isatty() is unreliable across shells (notably MSYS/Git Bash on Windows),
    # so treat an unreadable stdin as "no" rather than trusting the probe.
    try:
        answer = input("   Type 'yes' to confirm: ").strip().lower()
    except EOFError:
        print("\n   No interactive input available; re-run with --yes. Aborting.")
        return False
    return answer == "yes"


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = parse_args(argv)

    if args.days < 1 or args.buildings < 1:
        print("--days and --buildings must be >= 1")
        return 2

    end_date = args.end_date or datetime.now(timezone.utc).date()
    # Naive datetimes: the model columns are DateTime without timezone.
    end = datetime.combine(end_date, time.min)
    start = end - timedelta(days=args.days)
    hours = args.days * 24

    session: Session = SessionLocal()
    try:
        if args.verify_only:
            return 0 if verify_dataset(session) else 1

        counts = table_counts(session)
        existing = sum(counts.values())

        if args.reset:
            if existing:
                if not confirm_reset(counts, args.yes):
                    print("Aborted; nothing was deleted.")
                    return 1
                reset_tables(session)
                print("Existing rows deleted.")
            else:
                print("Nothing to reset; tables are already empty.")
        elif existing:
            # Guard against silently doubling the dataset on a second run.
            print("\nDatabase already contains data:")
            for table, count in counts.items():
                print(f"  {table:<22} {count:>7}")
            print(
                "\nRefusing to seed on top of existing rows (that would create "
                "duplicates).\nRe-run with --reset --yes to wipe and reseed, or "
                "--verify-only to inspect."
            )
            return 1

        print(
            f"\nSeeding: seed={args.seed} buildings={args.buildings} days={args.days} "
            f"window=[{start:%Y-%m-%d} .. {end:%Y-%m-%d})"
        )
        rng = random.Random(args.seed)

        building_rows = build_buildings(rng, args.buildings)
        buildings = [Building(**row) for row in building_rows]
        session.add_all(buildings)
        session.flush()  # assign primary keys without committing yet
        building_ids = [b.id for b in buildings]
        print(f"  buildings            {len(building_ids):>7}")

        contexts = build_contexts(rng, building_rows, building_ids)
        energy_rows, traffic_rows, air_rows, candidates = generate_timeseries(
            rng, contexts, start, hours
        )
        alert_rows = build_alerts(rng, candidates, end)
        prediction_rows = build_predictions(rng, contexts, end)

        chunked_insert(session, EnergyReading, energy_rows)
        print(f"  energy_readings      {len(energy_rows):>7}")
        chunked_insert(session, TrafficReading, traffic_rows)
        print(f"  traffic_readings     {len(traffic_rows):>7}")
        chunked_insert(session, AirQuality, air_rows)
        print(f"  air_quality_readings {len(air_rows):>7}")
        chunked_insert(session, Alert, alert_rows)
        print(f"  alerts               {len(alert_rows):>7}  ({len(candidates)} candidates)")
        chunked_insert(session, Prediction, prediction_rows)
        print(f"  predictions          {len(prediction_rows):>7}")

        session.commit()
        print("\nCommitted.")

        return 0 if verify_dataset(session) else 1

    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


if __name__ == "__main__":
    raise SystemExit(main())
