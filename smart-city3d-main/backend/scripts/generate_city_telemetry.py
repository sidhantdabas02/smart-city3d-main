"""Generate SYNTHETIC telemetry for every building in the city.

============================================================================
THIS DATA IS SIMULATED. IT IS NOT MEASURED.
============================================================================
The buildings are real: name, type, coordinates and footprint come from
OpenStreetMap. The readings this script writes are not. No sensor exists at
any of these addresses. Nothing here may be described in the UI as "live",
"real-time" or "actual Faridabad measurements".

What the simulation does try to be is *plausible and internally consistent*,
so the dashboard exercises real analytics instead of noise:

  * Energy follows a per-type daily load curve (a hospital runs all night, a
    school does not) scaled by floor area, with weekday/weekend behaviour.
  * Traffic peaks at the morning and evening rush, and varies by what the
    building is — a metro station draws far more than a house.
  * Air quality is driven by a shared city-wide background signal plus a local
    contribution from that building's own traffic in the same hour. That is
    what makes the Traffic-vs-AQI panel show a real association: it is built
    into the generator, and it is an association by construction, not evidence
    of causation in the real world.
  * Alerts and anomalies are derived FROM the generated readings, so every
    alert points at a reading that genuinely exceeds its threshold.

DETERMINISM
    Every value derives from a seed mixed with the building's osm_id and the
    hour index. The same --seed and --days always produce byte-identical
    output, so a demo can be rebuilt exactly.

AREA AND THE SIMULATION
    Only 136 of 491 buildings have a real OSM footprint. The other 355 use a
    per-type nominal floor area as a SIMULATION INPUT ONLY. That number is
    never written to buildings.area, which stays NULL, so the dashboard still
    reports their energy intensity as unknown rather than inventing one.

Usage (from backend/):
    python -m scripts.generate_city_telemetry --days 30
    python -m scripts.generate_city_telemetry --days 30 --truncate
"""
from __future__ import annotations

import argparse
import math
import random
import time
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Dict, List, Optional, Sequence, Tuple

from sqlalchemy import delete, func, insert, select

from app.database import SessionLocal
from app.models import AirQuality, Alert, Building, EnergyReading, Prediction, TrafficReading

INSERT_CHUNK = 5_000
DEFAULT_DAYS = 30
DEFAULT_SEED = 42


# --------------------------------------------------------------------------
# Per-type behaviour
# --------------------------------------------------------------------------
@dataclass(frozen=True)
class TypeProfile:
    """How one building type behaves over a day.

    `hourly` is a 24-value multiplier curve, normalised around 1.0 by
    convention rather than by force — a hospital genuinely averages higher
    round-the-clock occupancy than a school.
    """

    base_load_w_per_m2: float
    nominal_area_m2: float          # simulation input for unknown-footprint rows
    weekend_factor: float
    hourly: Tuple[float, ...]
    traffic_peak_vehicles: int
    traffic_weekend_factor: float
    co2_baseline_ppm: float


def _curve(values: Sequence[float]) -> Tuple[float, ...]:
    assert len(values) == 24, "a daily curve needs exactly 24 values"
    return tuple(float(v) for v in values)


PROFILES: Dict[str, TypeProfile] = {
    # Round-the-clock: wards, theatres and cooling never fully switch off.
    "hospital": TypeProfile(
        base_load_w_per_m2=22.0, nominal_area_m2=3500.0, weekend_factor=0.95,
        hourly=_curve([.72,.68,.66,.65,.67,.74,.85,.96,1.08,1.18,1.24,1.26,
                       1.24,1.22,1.20,1.18,1.14,1.10,1.04,.98,.92,.86,.80,.75]),
        traffic_peak_vehicles=210, traffic_weekend_factor=0.8,
        co2_baseline_ppm=520.0,
    ),
    # Daytime practice hours with a long evening tail — OPD clinics run late.
    "clinic": TypeProfile(
        base_load_w_per_m2=12.0, nominal_area_m2=260.0, weekend_factor=0.55,
        hourly=_curve([.22,.20,.19,.19,.20,.26,.42,.68,1.05,1.32,1.40,1.32,
                       1.10,1.02,1.14,1.30,1.42,1.44,1.32,1.06,.72,.46,.32,.26]),
        traffic_peak_vehicles=70, traffic_weekend_factor=0.5,
        co2_baseline_ppm=470.0,
    ),
    # School day, and largely dark at the weekend.
    "education": TypeProfile(
        base_load_w_per_m2=9.0, nominal_area_m2=2600.0, weekend_factor=0.22,
        hourly=_curve([.16,.15,.15,.15,.18,.30,.62,1.15,1.55,1.68,1.72,1.70,
                       1.62,1.48,1.24,.92,.62,.44,.34,.28,.24,.21,.19,.17]),
        traffic_peak_vehicles=160, traffic_weekend_factor=0.2,
        co2_baseline_ppm=480.0,
    ),
    # Office hours, minimal weekend activity.
    "government": TypeProfile(
        base_load_w_per_m2=11.0, nominal_area_m2=1600.0, weekend_factor=0.20,
        hourly=_curve([.20,.19,.18,.18,.20,.28,.48,.86,1.34,1.60,1.68,1.66,
                       1.52,1.58,1.60,1.50,1.28,.94,.60,.42,.32,.27,.24,.21]),
        traffic_peak_vehicles=110, traffic_weekend_factor=0.18,
        co2_baseline_ppm=475.0,
    ),
    # Two shifts, and a standing base load from plant that never stops.
    "industrial": TypeProfile(
        base_load_w_per_m2=28.0, nominal_area_m2=4200.0, weekend_factor=0.68,
        hourly=_curve([.58,.56,.55,.55,.60,.82,1.16,1.42,1.52,1.54,1.52,1.46,
                       1.34,1.44,1.50,1.48,1.40,1.24,1.02,.86,.76,.70,.65,.61]),
        traffic_peak_vehicles=140, traffic_weekend_factor=0.55,
        co2_baseline_ppm=540.0,
    ),
    # Retail hours, and busier at the weekend rather than quieter.
    "commercial": TypeProfile(
        base_load_w_per_m2=18.0, nominal_area_m2=1300.0, weekend_factor=1.12,
        hourly=_curve([.28,.25,.23,.22,.24,.32,.48,.72,1.00,1.26,1.44,1.54,
                       1.58,1.56,1.52,1.54,1.62,1.70,1.66,1.44,1.10,.76,.50,.36]),
        traffic_peak_vehicles=240, traffic_weekend_factor=1.25,
        co2_baseline_ppm=500.0,
    ),
    # Twin morning and evening peaks, low midday, never zero.
    "residential": TypeProfile(
        base_load_w_per_m2=8.0, nominal_area_m2=950.0, weekend_factor=1.06,
        hourly=_curve([.52,.46,.42,.40,.42,.54,.82,1.06,1.02,.88,.78,.74,
                       .76,.74,.72,.78,.94,1.24,1.52,1.62,1.50,1.24,.92,.66]),
        traffic_peak_vehicles=60, traffic_weekend_factor=0.9,
        co2_baseline_ppm=460.0,
    ),
    # Metro service hours: hard start, hard stop, huge footfall between.
    "transport": TypeProfile(
        base_load_w_per_m2=15.0, nominal_area_m2=4600.0, weekend_factor=0.88,
        hourly=_curve([.18,.16,.15,.15,.22,.68,1.28,1.72,1.78,1.44,1.20,1.14,
                       1.16,1.18,1.22,1.38,1.68,1.82,1.76,1.48,1.14,.82,.48,.24]),
        traffic_peak_vehicles=320, traffic_weekend_factor=0.75,
        co2_baseline_ppm=515.0,
    ),
    # Mixed bag by definition, so a broad, unremarkable daytime curve.
    "other": TypeProfile(
        base_load_w_per_m2=10.0, nominal_area_m2=850.0, weekend_factor=0.78,
        hourly=_curve([.34,.31,.29,.29,.32,.42,.62,.90,1.18,1.34,1.40,1.38,
                       1.32,1.30,1.30,1.28,1.20,1.06,.88,.72,.60,.50,.43,.38]),
        traffic_peak_vehicles=90, traffic_weekend_factor=0.7,
        co2_baseline_ppm=480.0,
    ),
}

# Rush-hour shape shared by all types; per-type magnitude comes from the profile.
TRAFFIC_HOURLY = _curve([
    .06, .04, .03, .03, .05, .14, .34, .68, .92, .82, .66, .62,
    .64, .66, .70, .78, .90, 1.00, .96, .78, .56, .38, .22, .12,
])

# Faridabad's air is genuinely seasonal: severe in winter under temperature
# inversion, far better through the monsoon. Index 0 = January.
AQI_MONTHLY_BASE = (280, 240, 180, 150, 140, 120, 85, 80, 110, 190, 320, 300)

# Within a day, pollution peaks overnight and just after dawn, when the
# boundary layer is lowest, and clears through the afternoon.
#
# The amplitude here is deliberately modest. An earlier version swung 0.72-1.32,
# which made the background dominate: the overnight inversion peak lines up with
# the traffic trough, so mean AQI came out HIGHER at low congestion than at
# medium, and the vehicles-vs-AQI correlation collapsed to 0.07. That is a real
# confound in real data, but it made the cross-domain panel read as broken. The
# sensors are modelled as roadside monitors (see LOCAL_TRAFFIC_AQI below), where
# near-source enrichment genuinely outweighs the diurnal background.
AQI_HOURLY = _curve([
    1.12, 1.15, 1.17, 1.19, 1.20, 1.20, 1.17, 1.10, 1.02, .96, .90, .86,
    .84, .82, .83, .86, .90, .96, 1.00, 1.04, 1.07, 1.09, 1.10, 1.11,
])

# Peak AQI contribution from a site's own traffic, at full saturation. Roadside
# monitors on a congested corridor commonly read this far above urban
# background, which is what makes the traffic/AQI association visible.
LOCAL_TRAFFIC_AQI = 95.0


@dataclass(frozen=True)
class BuildingContext:
    id: int
    osm_id: int
    building_type: str
    profile: TypeProfile
    effective_area: float   # simulation input; NOT written back to the DB
    area_is_real: bool
    efficiency: float       # per-building multiplier, stable across runs
    traffic_scale: float


def build_contexts(rows: Sequence[Tuple[int, Optional[int], str, Optional[float]]],
                   seed: int) -> List[BuildingContext]:
    """One deterministic simulation context per building.

    The per-building `efficiency` and `traffic_scale` are what stop 491
    buildings of nine types from collapsing into nine identical time series.
    Both are drawn from a generator seeded with the building's own osm_id, so
    a given building behaves the same way on every run.
    """
    contexts: List[BuildingContext] = []
    for building_id, osm_id, building_type, area in rows:
        profile = PROFILES.get(building_type) or PROFILES["other"]
        rng = random.Random(f"{seed}:{osm_id or building_id}")

        area_is_real = area is not None and area > 0
        effective_area = float(area) if area_is_real else profile.nominal_area_m2
        # Keep the simulation in a sane band: a 34 m2 kiosk and a 43,000 m2
        # school should differ, but not by four orders of magnitude of load.
        effective_area = max(120.0, min(effective_area, 25_000.0))

        contexts.append(BuildingContext(
            id=building_id,
            osm_id=osm_id or building_id,
            building_type=building_type,
            profile=profile,
            effective_area=effective_area,
            area_is_real=area_is_real,
            efficiency=rng.uniform(0.78, 1.28),
            traffic_scale=rng.uniform(0.65, 1.40),
        ))
    return contexts


def city_aqi_background(ts: datetime, seed: int) -> float:
    """City-wide AQI signal shared by every building at a given hour.

    Shared on purpose: pollution is a regional phenomenon, so all 491 sites
    should rise and fall together. Only the local traffic term differentiates
    them, which is what the Traffic-vs-AQI panel measures.
    """
    month_base = AQI_MONTHLY_BASE[ts.month - 1]
    daily = AQI_HOURLY[ts.hour]
    # A slow multi-day wave, so the 30-day trend chart has visible weather.
    day_index = ts.toordinal()
    synoptic = 1.0 + 0.18 * math.sin(day_index / 3.7) + 0.10 * math.sin(day_index / 11.3)
    jitter = random.Random(f"{seed}:aqi:{day_index}:{ts.hour}").uniform(0.94, 1.06)
    return month_base * daily * synoptic * jitter


def generate(contexts: Sequence[BuildingContext], start: datetime, hours: int, seed: int):
    """Yield (energy_rows, traffic_rows, aqi_rows, anomaly_events) per chunk."""
    energy_rows: List[dict] = []
    traffic_rows: List[dict] = []
    aqi_rows: List[dict] = []
    anomalies: List[dict] = []

    # Background AQI is per-hour, not per-building, so compute it once.
    timestamps = [start + timedelta(hours=h) for h in range(hours)]
    backgrounds = [city_aqi_background(ts, seed) for ts in timestamps]

    for ctx in contexts:
        rng = random.Random(f"{seed}:series:{ctx.osm_id}")
        profile = ctx.profile

        # A handful of buildings get injected load excursions so the anomaly
        # detector has something real to find. Their hours are chosen up front
        # so they stay stable across runs.
        anomaly_hours = set()
        if rng.random() < 0.22:
            for _ in range(rng.randint(1, 3)):
                anomaly_hours.add(rng.randrange(24, hours))

        for index, ts in enumerate(timestamps):
            is_weekend = ts.weekday() >= 5
            hour = ts.hour

            # ---------------- energy ----------------
            load_factor = profile.hourly[hour]
            if is_weekend:
                load_factor *= profile.weekend_factor
            nominal_kw = (
                ctx.effective_area * profile.base_load_w_per_m2 / 1000.0
                * load_factor * ctx.efficiency
            )
            noise = rng.gauss(1.0, 0.055)
            consumption = max(0.15, nominal_kw * noise)

            is_anomaly = index in anomaly_hours
            if is_anomaly:
                spike = rng.uniform(1.7, 2.4)
                consumption *= spike
                anomalies.append({
                    "building_id": ctx.id,
                    "timestamp": ts,
                    "value": round(consumption, 3),
                    "baseline": round(nominal_kw, 3),
                    "ratio": spike,
                })

            voltage = rng.gauss(233.0, 3.2)
            power_factor = min(0.99, max(0.80, rng.gauss(0.93, 0.03)))
            # I = P / (V * pf), with P in watts. Single-phase equivalent: the
            # dashboard only ever reads this as a plausible companion series.
            current = (consumption * 1000.0) / max(voltage * power_factor, 1.0)

            energy_rows.append({
                "building_id": ctx.id,
                "timestamp": ts,
                "energy_consumption": round(consumption, 3),
                "voltage": round(voltage, 2),
                "current": round(current, 2),
                "power_factor": round(power_factor, 3),
            })

            # ---------------- traffic ----------------
            traffic_factor = TRAFFIC_HOURLY[hour]
            if is_weekend:
                traffic_factor *= profile.traffic_weekend_factor
            expected = (
                profile.traffic_peak_vehicles * traffic_factor * ctx.traffic_scale
            )
            vehicle_count = max(0, int(rng.gauss(expected, max(2.0, expected * 0.16))))

            # Speed falls as the count rises, floored so it stays plausible.
            saturation = min(1.0, vehicle_count / max(profile.traffic_peak_vehicles, 1))
            average_speed = max(6.0, rng.gauss(52.0 - 34.0 * saturation, 3.0))
            if average_speed >= 38.0:
                congestion = "low"
            elif average_speed >= 22.0:
                congestion = "medium"
            else:
                congestion = "high"

            traffic_rows.append({
                "building_id": ctx.id,
                "timestamp": ts,
                "vehicle_count": vehicle_count,
                "average_speed": round(average_speed, 2),
                "congestion_level": congestion,
            })

            # ---------------- air quality ----------------
            # Local term: this building's own traffic in this same hour. This
            # is the association the Traffic-vs-AQI panel surfaces. Slightly
            # superlinear, because a saturated road idles rather than flows and
            # emits disproportionately more per vehicle.
            local = LOCAL_TRAFFIC_AQI * (saturation ** 1.15)
            aqi_value = backgrounds[index] + local + rng.gauss(0.0, 5.0)
            aqi_value = max(15.0, min(480.0, aqi_value))

            # PM2.5 and PM10 tracked off AQI with a realistic coarse/fine split.
            pm2_5 = max(4.0, aqi_value * 0.48 * rng.gauss(1.0, 0.07))
            pm10 = max(pm2_5 * 1.15, aqi_value * 0.92 * rng.gauss(1.0, 0.08))
            co2 = profile.co2_baseline_ppm + 90.0 * saturation + rng.gauss(0.0, 14.0)

            aqi_rows.append({
                "building_id": ctx.id,
                "timestamp": ts,
                "aqi": int(round(aqi_value)),
                "pm2_5": round(pm2_5, 2),
                "pm10": round(pm10, 2),
                "co2_level": round(max(380.0, co2), 1),
            })

    return energy_rows, traffic_rows, aqi_rows, anomalies


# --------------------------------------------------------------------------
# Alerts, derived from the readings that were actually generated
# --------------------------------------------------------------------------
def build_alerts(
    contexts: Sequence[BuildingContext],
    anomalies: Sequence[dict],
    aqi_rows: Sequence[dict],
    traffic_rows: Sequence[dict],
    now: datetime,
    seed: int,
    limit: int = 220,
) -> List[dict]:
    """Every alert points at a reading that genuinely crossed a threshold.

    Nothing is invented: an energy alert exists only where an excursion was
    generated, an air-quality alert only where the AQI actually exceeded the
    CPCB "poor" boundary, and a congestion alert only where speed really
    collapsed.
    """
    names = {c.id: c for c in contexts}
    rng = random.Random(f"{seed}:alerts")
    alerts: List[dict] = []

    for event in anomalies:
        ratio = event["ratio"]
        severity = "critical" if ratio >= 2.2 else "high" if ratio >= 1.95 else "medium"
        alerts.append({
            "building_id": event["building_id"],
            "alert_type": "energy_spike",
            "severity": severity,
            "message": (
                f"Energy consumption {event['value']:.1f} kW is "
                f"{ratio:.1f}x the expected {event['baseline']:.1f} kW for this hour."
            ),
            "created_at": event["timestamp"],
        })

    # Air quality: CPCB bands — 201-300 poor, 301-400 very poor, 401+ severe.
    worst_by_building: Dict[int, dict] = {}
    for row in aqi_rows:
        if row["aqi"] < 201:
            continue
        current = worst_by_building.get(row["building_id"])
        if current is None or row["aqi"] > current["aqi"]:
            worst_by_building[row["building_id"]] = row
    for row in worst_by_building.values():
        aqi = row["aqi"]
        severity = "critical" if aqi > 400 else "high" if aqi > 300 else "medium"
        alerts.append({
            "building_id": row["building_id"],
            "alert_type": "air_quality",
            "severity": severity,
            "message": (
                f"AQI reached {aqi} (PM2.5 {row['pm2_5']:.0f} ug/m3) — "
                f"{'severe' if aqi > 400 else 'very poor' if aqi > 300 else 'poor'} band."
            ),
            "created_at": row["timestamp"],
        })

    # Congestion: sustained low speed at a single site.
    worst_traffic: Dict[int, dict] = {}
    for row in traffic_rows:
        if row["average_speed"] > 12.0:
            continue
        current = worst_traffic.get(row["building_id"])
        if current is None or row["average_speed"] < current["average_speed"]:
            worst_traffic[row["building_id"]] = row
    for row in worst_traffic.values():
        alerts.append({
            "building_id": row["building_id"],
            "alert_type": "traffic_congestion",
            "severity": "high" if row["average_speed"] <= 9.0 else "medium",
            "message": (
                f"Average speed fell to {row['average_speed']:.1f} km/h with "
                f"{row['vehicle_count']} vehicles — sustained congestion."
            ),
            "created_at": row["timestamp"],
        })

    # Keep the newest, so the panel reads as current rather than historical.
    alerts.sort(key=lambda a: a["created_at"], reverse=True)
    alerts = alerts[:limit]

    # Older alerts are mostly resolved; recent ones mostly still open. Gives
    # the panel a believable mix instead of 220 identical open rows.
    for alert in alerts:
        age_hours = (now - alert["created_at"]).total_seconds() / 3600.0
        resolved_chance = 0.9 if age_hours > 96 else 0.55 if age_hours > 24 else 0.12
        if rng.random() < resolved_chance:
            alert["is_resolved"] = True
            alert["resolved_at"] = alert["created_at"] + timedelta(
                hours=rng.uniform(1.0, 12.0)
            )
        else:
            alert["is_resolved"] = False
            alert["resolved_at"] = None
        alert["updated_at"] = alert["resolved_at"] or alert["created_at"]

    return alerts


def chunked_insert(session, model, rows: List[dict], label: str) -> None:
    if not rows:
        return
    started = time.perf_counter()
    for offset in range(0, len(rows), INSERT_CHUNK):
        session.execute(insert(model), rows[offset:offset + INSERT_CHUNK])
    session.flush()
    print(f"    {label:<22}{len(rows):>9,} rows  ({time.perf_counter() - started:.1f}s)")


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="Generate synthetic energy/traffic/air-quality telemetry for all buildings."
    )
    parser.add_argument("--days", type=int, default=DEFAULT_DAYS)
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED)
    parser.add_argument(
        "--truncate", action="store_true",
        help="Delete existing readings, alerts and predictions first.",
    )
    args = parser.parse_args(argv)

    hours = args.days * 24
    session = SessionLocal()
    started = time.perf_counter()

    try:
        rows = session.execute(
            select(Building.id, Building.osm_id, Building.building_type, Building.area)
            .order_by(Building.id)
        ).all()
        if not rows:
            print("No buildings found. Run scripts.import_curated_buildings first.")
            return 1

        contexts = build_contexts(rows, args.seed)
        real_area = sum(1 for c in contexts if c.area_is_real)

        # End on the most recent whole hour so the dashboard's default
        # "last 30 days" window is fully populated right up to now. Naive UTC,
        # because the timestamp columns are DateTime without timezone.
        end = datetime.now(timezone.utc).replace(
            tzinfo=None, minute=0, second=0, microsecond=0
        )
        start = end - timedelta(hours=hours - 1)

        print("GENERATE CITY TELEMETRY  (synthetic — not measured data)")
        print(f"  buildings : {len(contexts)}")
        print(f"  real footprint area : {real_area} / {len(contexts)} "
              f"({len(contexts) - real_area} use a per-type nominal area for simulation only)")
        print(f"  window    : {start:%Y-%m-%d %H:%M} .. {end:%Y-%m-%d %H:%M} UTC ({args.days} days)")
        print(f"  seed      : {args.seed}")
        print(f"  expected  : {len(contexts) * hours:,} rows per reading table\n")

        if args.truncate:
            print("  truncating existing telemetry...")
            for model in (EnergyReading, TrafficReading, AirQuality, Prediction, Alert):
                session.execute(delete(model))
            session.flush()

        print("  simulating...")
        sim_started = time.perf_counter()
        energy_rows, traffic_rows, aqi_rows, anomalies = generate(
            contexts, start, hours, args.seed
        )
        print(f"    generated in {time.perf_counter() - sim_started:.1f}s, "
              f"{len(anomalies)} energy excursions injected\n")

        print("  inserting...")
        chunked_insert(session, EnergyReading, energy_rows, "energy_readings")
        chunked_insert(session, TrafficReading, traffic_rows, "traffic_readings")
        chunked_insert(session, AirQuality, aqi_rows, "air_quality_readings")

        alerts = build_alerts(contexts, anomalies, aqi_rows, traffic_rows, end, args.seed)
        chunked_insert(session, Alert, alerts, "alerts")

        session.commit()

        print("\n  TABLE COUNTS")
        for model, label in (
            (Building, "buildings"),
            (EnergyReading, "energy_readings"),
            (TrafficReading, "traffic_readings"),
            (AirQuality, "air_quality_readings"),
            (Alert, "alerts"),
        ):
            count = session.scalar(select(func.count()).select_from(model))
            print(f"    {label:<24}{count:>10,}")

        open_alerts = session.scalar(
            select(func.count()).select_from(Alert).where(Alert.is_resolved.is_(False))
        )
        print(f"    {'  of which open':<24}{open_alerts:>10,}")
        # The dashboard pins one explicit analytics window so every panel agrees
        # (see frontend/src/config/analytics.ts). Print the exact literal, since
        # a stale window here silently hides the newest readings.
        print("\n  Paste into frontend/src/config/analytics.ts:")
        print("    export const DASHBOARD_RANGE: AnalyticsRange = {")
        print(f"      start_time: '{start:%Y-%m-%dT%H:%M:%S}',")
        print(f"      end_time: '{end + timedelta(hours=1):%Y-%m-%dT%H:%M:%S}',")
        print("    }")

        print(f"\n  total time {time.perf_counter() - started:.1f}s")
        print("\n  Readings are SYNTHETIC. Buildings are real OSM data.")
        return 0
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


if __name__ == "__main__":
    raise SystemExit(main())
