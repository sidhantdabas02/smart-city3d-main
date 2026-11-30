"""VALIDATION: independently re-check the curated Faridabad CSV.

Deliberately written against the OUTPUT files, not against the curation code's
internals, so it can catch a mistake the curator made rather than repeating it.
Read-only: opens three CSVs and prints results. No database, no writes.

Usage (from backend/):
    python -m scripts.validate_curated_osm
"""
from __future__ import annotations

import csv
import hashlib
import json
import math
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Dict, List, Tuple

DRY_RUN = Path("data/osm_faridabad_dry_run.csv")
CURATED = Path("data/osm_faridabad_curated.csv")
EXCLUDED = Path("data/osm_faridabad_excluded.csv")

# Recorded when the dry run was audited, before any curation work started.
EXPECTED_DRY_RUN_SHA256 = "8c33da47960a09524162068b13b54add35056403bc51a73176be0e4ff5c1b740"
EXPECTED_DRY_RUN_ROWS = 586

# The approved final vocabulary, including `transport` for station buildings.
VALID_TYPES = {"hospital", "clinic", "education", "government", "industrial",
               "commercial", "residential", "transport", "other"}
LANDUSE_ZONE_VALUES = ("industrial", "commercial", "retail")

FARIDABAD_BOUNDS = (28.20, 28.65, 77.15, 77.55)  # minlat, maxlat, minlon, maxlon

results: List[Tuple[bool, str, str]] = []


def check(passed: bool, title: str, detail: str = "") -> None:
    results.append((passed, title, detail))


def load(path: Path) -> List[Dict[str, str]]:
    with path.open(newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def main() -> int:
    for path in (DRY_RUN, CURATED, EXCLUDED):
        if not path.exists():
            print(f"ERROR: missing {path}")
            return 1

    raw = load(DRY_RUN)
    curated = load(CURATED)
    excluded = load(EXCLUDED)

    for row in curated:
        row["_tags"] = json.loads(row["osm_tags"]) if row["osm_tags"] else {}

    # -- 1. the original dry run must be byte-identical ---------------------
    sha = hashlib.sha256(DRY_RUN.read_bytes()).hexdigest()
    check(
        sha == EXPECTED_DRY_RUN_SHA256 and len(raw) == EXPECTED_DRY_RUN_ROWS,
        "Original dry-run CSV unchanged",
        f"sha256={sha} rows={len(raw)}",
    )

    # -- 2. no land-use zone survived --------------------------------------
    zones = [
        r for r in curated
        if r["_tags"].get("landuse") in LANDUSE_ZONE_VALUES
        and "building" not in r["_tags"]
    ]
    check(not zones, "No land-use zone in the curated set",
          f"{len(zones)} found" if zones else "0 records match landuse-zone-without-building")

    # -- 3. clinics and doctors are never called hospitals ------------------
    mislabelled = [
        r for r in curated
        if r["building_type"] == "hospital"
        and r["_tags"].get("amenity") in ("clinic", "doctors")
    ]
    check(not mislabelled, "No clinic/doctors record labelled `hospital`",
          f"{len(mislabelled)} found" if mislabelled
          else f"{sum(1 for r in curated if r['building_type']=='clinic')} records are `clinic`")

    # ...and the reverse: a real hospital must not have become a clinic.
    downgraded = [
        r for r in curated
        if r["building_type"] == "clinic"
        and (r["_tags"].get("amenity") == "hospital"
             or r["_tags"].get("healthcare") == "hospital")
    ]
    check(not downgraded, "No `amenity=hospital` record downgraded to `clinic`",
          f"{len(downgraded)} found" if downgraded else "0")

    # -- 4. building=hospital classified correctly --------------------------
    bh = [r for r in curated if r["_tags"].get("building") == "hospital"]
    wrong = [r for r in bh
             if r["building_type"] != "hospital"
             and r["_tags"].get("amenity") not in ("clinic", "doctors")]
    check(not wrong, "`building=hospital` classified as hospital",
          f"{len(bh)} records carry building=hospital; "
          f"{len(bh) - len(wrong)} correct, {len(wrong)} wrong")

    # None of them may still be sitting in `other`.
    still_other = [r for r in bh if r["building_type"] == "other"]
    check(not still_other, "No `building=hospital` left in `other`",
          f"{len(still_other)} found" if still_other else "0")

    # -- 4b. station buildings are `transport`, never `other` ---------------
    stations = [r for r in curated
                if r["_tags"].get("building") in ("transportation", "train_station")
                or r["_tags"].get("railway") == "station"
                or r["_tags"].get("public_transport") == "station"]
    not_transport = [r["source_id"] for r in stations if r["building_type"] != "transport"]
    check(stations and not not_transport, "Every station building is `transport`",
          f"{not_transport} still misclassified" if not_transport
          else f"{len(stations)} station buildings, all `transport`")

    # -- 5. osm_id uniqueness ------------------------------------------------
    ids = Counter(r["source_id"] for r in curated)
    dupes = [k for k, v in ids.items() if v > 1]
    check(not dupes, "No duplicate osm_id in the curated set",
          f"{dupes}" if dupes else f"{len(ids)} unique source_ids")

    numeric = Counter((r["osm_type"], r["osm_id"]) for r in curated)
    dupes2 = [k for k, v in numeric.items() if v > 1]
    check(not dupes2, "No duplicate (osm_type, osm_id) pair", f"{dupes2}" if dupes2 else "ok")

    # -- 6. every record has usable coordinates -----------------------------
    minlat, maxlat, minlon, maxlon = FARIDABAD_BOUNDS
    bad_coords = []
    for r in curated:
        try:
            lat, lon = float(r["latitude"]), float(r["longitude"])
        except (ValueError, TypeError):
            bad_coords.append((r["source_id"], "unparseable"))
            continue
        if not (minlat <= lat <= maxlat and minlon <= lon <= maxlon):
            bad_coords.append((r["source_id"], f"{lat},{lon} outside Faridabad"))
    check(not bad_coords, "Every curated record has coordinates inside Faridabad",
          f"{bad_coords[:5]}" if bad_coords else f"all {len(curated)} in bounds")

    # -- 7. area is never a land-use-zone area ------------------------------
    # `area` may only be populated when the record's own polygon is a building.
    zone_area = [
        r for r in curated
        if r["area"] and (
            "building" not in r["_tags"]
            or r["_tags"].get("landuse") in LANDUSE_ZONE_VALUES and "building" not in r["_tags"]
        )
    ]
    check(not zone_area, "`area` is populated only for building footprints",
          f"{len(zone_area)} violations" if zone_area
          else f"{sum(1 for r in curated if r['area'])} footprint areas, all building-tagged")

    kind_mismatch = [
        r for r in curated
        if (r["area_kind"] == "building_footprint") != bool(r["area"])
        or (r["area_kind"] == "site_polygon") != bool(r["site_area_m2"])
    ]
    check(not kind_mismatch, "`area_kind` agrees with `area` / `site_area_m2`",
          f"{len(kind_mismatch)} mismatches" if kind_mismatch else "consistent")

    # No curated area may be as large as the zone polygons we threw out.
    excluded_zone_areas = [
        float(e["original_area"]) for e in excluded
        if e["exclusion_reason"].startswith("landuse_zone") and e["original_area"]
    ]
    curated_areas = [float(r["area"]) for r in curated if r["area"]]
    biggest = max(curated_areas) if curated_areas else 0.0
    check(
        biggest < 50_000,
        "No curated footprint is zone-sized",
        f"largest curated footprint {biggest:,.0f} m2 vs largest excluded zone "
        f"{max(excluded_zone_areas):,.0f} m2",
    )

    # -- 8. nothing was invented -------------------------------------------
    raw_by_id = {r["source_id"]: r for r in raw}
    invented = []
    for r in curated:
        src = raw_by_id.get(r["source_id"])
        if src is None:
            invented.append((r["source_id"], "not in dry run"))
            continue
        if r["latitude"] != src["latitude"] or r["longitude"] != src["longitude"]:
            invented.append((r["source_id"], "coordinates altered"))
        if r["osm_tags"] != src["osm_tags"]:
            invented.append((r["source_id"], "tags altered"))
        if r["floors"] != src["floors"]:
            invented.append((r["source_id"], "floors altered"))
        if r["name_source"] == "osm_name" and r["name"] != src["name"].strip():
            invented.append((r["source_id"], "name altered"))
    check(not invented, "No coordinate, tag, floor or OSM name was altered",
          f"{invented[:5]}" if invented else f"all {len(curated)} match the dry run byte for byte")

    # Floors must come from building:levels or be empty. Never anything else.
    bad_floors = []
    for r in curated:
        if not r["floors"]:
            continue
        levels = r["_tags"].get("building:levels") or r["_tags"].get("levels")
        if levels is None:
            bad_floors.append(r["source_id"])
        elif int(float(str(levels).split(";")[0])) != int(r["floors"]):
            bad_floors.append(r["source_id"])
    check(not bad_floors, "Every floor value traces to `building:levels`",
          f"{bad_floors}" if bad_floors
          else f"{sum(1 for r in curated if r['floors'])} from OSM, "
               f"{sum(1 for r in curated if not r['floors'])} left unknown")

    # Fallback names must be the deterministic form and imply nothing.
    bad_names = [
        r["source_id"] for r in curated
        if r["name_source"] == "fallback_osm_id"
        and r["name"] != f"Unnamed Building #{r['osm_id']}"
    ]
    check(not bad_names, "Unnamed records use the deterministic fallback only",
          f"{bad_names}" if bad_names
          else f"{sum(1 for r in curated if r['name_source']=='fallback_osm_id')} fallback names")

    # A fallback name must never appear where OSM actually had a name.
    lost_names = [
        r["source_id"] for r in curated
        if r["name_source"] == "fallback_osm_id" and raw_by_id[r["source_id"]]["name"].strip()
    ]
    check(not lost_names, "No real OSM name replaced by a fallback",
          f"{lost_names}" if lost_names else "0")

    # -- 9. conservation: every input row is accounted for exactly once -----
    curated_ids = {r["source_id"] for r in curated}
    excluded_ids = [e["source_id"] for e in excluded]
    overlap = curated_ids & set(excluded_ids)
    missing = {r["source_id"] for r in raw} - curated_ids - set(excluded_ids)
    check(
        not overlap and not missing and len(curated) + len(excluded) == len(raw),
        "Every dry-run record is either curated or excluded, exactly once",
        f"{len(curated)} + {len(excluded)} = {len(curated) + len(excluded)} vs {len(raw)} raw; "
        f"overlap={len(overlap)} missing={len(missing)}",
    )
    check(len(set(excluded_ids)) == len(excluded_ids),
          "No record excluded twice",
          f"{len(excluded_ids)} excluded rows, {len(set(excluded_ids))} unique")

    # -- 10. vocabulary and traceability ------------------------------------
    bad_type = {r["building_type"] for r in curated} - VALID_TYPES
    check(not bad_type, "All building_type values are in the agreed vocabulary",
          f"{bad_type}" if bad_type else f"{sorted(set(r['building_type'] for r in curated))}")

    untraceable = [
        r["source_id"] for r in curated
        if not r["type_rule"] or not r["osm_tags"] or not r["query_label"]
        or not r["curation_reason"] or not r["osm_id"] or not r["osm_type"]
    ]
    check(not untraceable, "Every curated record keeps its full audit trail",
          f"{untraceable[:5]}" if untraceable
          else "osm_id, osm_type, tags, query_label, type_rule, curation_reason all present")

    every_excluded_has_reason = [e["source_id"] for e in excluded if not e["exclusion_reason"]]
    check(not every_excluded_has_reason, "Every excluded record carries a reason",
          f"{every_excluded_has_reason[:5]}" if every_excluded_has_reason
          else f"{Counter(e['exclusion_reason'].split('(')[0] for e in excluded).most_common()}")

    # -- 11. no same-name pair left inside its own footprint ---------------
    by_name: Dict[str, List[Dict[str, str]]] = defaultdict(list)
    for r in curated:
        by_name[" ".join(r["name"].strip().lower().split())].append(r)
    overlapping = []
    for name, group in by_name.items():
        if len(group) < 2:
            continue
        for i in range(len(group)):
            for j in range(i + 1, len(group)):
                a, b = group[i], group[j]
                la, lo = float(a["latitude"]), float(a["longitude"])
                lb, lob = float(b["latitude"]), float(b["longitude"])
                mean_lat = (la + lb) / 2
                d = math.hypot(
                    (lo - lob) * 111_320 * math.cos(math.radians(mean_lat)),
                    (la - lb) * 110_540,
                )
                ra = math.sqrt(float(a["area"]) / math.pi) if a["area"] else 0.0
                rb = math.sqrt(float(b["area"]) / math.pi) if b["area"] else 0.0
                if a["area"] and b["area"] and d <= ra + rb:
                    overlapping.append((name, a["source_id"], b["source_id"], round(d)))
    check(not overlapping, "No same-name pair with overlapping footprints remains",
          f"{overlapping}" if overlapping
          else f"{sum(1 for g in by_name.values() if len(g) > 1)} same-name groups, all geometrically distinct")

    # -- report --------------------------------------------------------------
    line = "=" * 78
    print(line)
    print("VALIDATION — curated Faridabad OSM dataset")
    print(line)
    print(f"  dry run : {len(raw)} rows")
    print(f"  curated : {len(curated)} rows")
    print(f"  excluded: {len(excluded)} rows")
    print()
    for passed, title, detail in results:
        print(f"  [{'PASS' if passed else 'FAIL'}] {title}")
        if detail:
            print(f"         {detail}")
    print()
    print("  COUNT BY building_type")
    for key, n in sorted(Counter(r["building_type"] for r in curated).items(), key=lambda kv: -kv[1]):
        print(f"    {key:<14}{n:>5}")
    print()

    failed = [t for p, t, _ in results if not p]
    if failed:
        print(f"{len(failed)} CHECK(S) FAILED: {failed}")
        print(line)
        return 1
    print(f"ALL {len(results)} CHECKS PASSED")
    print(line)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
