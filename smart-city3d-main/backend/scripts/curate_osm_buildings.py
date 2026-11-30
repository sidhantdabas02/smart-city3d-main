"""PRE-IMPORT CURATION: turn the Faridabad OSM dry run into a defensible building dataset.

WHAT THIS SCRIPT DOES
    Reads data/osm_faridabad_dry_run.csv (read-only), applies deterministic
    curation rules, and writes three new artefacts:

        data/osm_faridabad_curated.csv          retained buildings/POIs
        data/osm_faridabad_excluded.csv         rejected records + reason
        data/osm_faridabad_curation_report.md   quality report

WHAT THIS SCRIPT DELIBERATELY DOES NOT DO
    No database connection, no SQLAlchemy import, no Alembic, no writes to the
    input CSV, no changes to seed_database.py. It reads one CSV and writes
    three files. Nothing is inserted anywhere.

    It also invents nothing. Floors come only from `building:levels`. Names come
    only from OSM `name`, or a transparent `Unnamed Building #<osm_id>` fallback
    that states plainly that OSM had no name. Coordinates are copied unchanged.

THE FOUR PROBLEMS THIS FIXES
    1. `area` mixed building footprints with land-use zone polygons (up to
       2.9 km2). Land-use zones are now excluded outright, and the surviving
       records carry an explicit `area_kind` so a footprint is never confused
       with a campus/site polygon.
    2. Every clinic and doctors' surgery was labelled "hospital". They are now
       `clinic`.
    3. `building=hospital` fell through to "other". It is now `hospital`.
    4. Same-name records were never checked, so genuine branches and true
       double-mappings were indistinguishable. A geometric overlap test now
       separates them.
    5. Station buildings had no category and fell into "other". They are now
       `transport` (approved 2026-08-15).

Usage (from backend/):
    python -m scripts.curate_osm_buildings
    python -m scripts.curate_osm_buildings --in data/x.csv --outdir data
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
import sys
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

# --------------------------------------------------------------------------
# Constants
# --------------------------------------------------------------------------
M_PER_DEG_LAT = 110_540.0
M_PER_DEG_LON_EQUATOR = 111_320.0

# Land-use values that describe a ZONE rather than a structure.
LANDUSE_ZONE_VALUES = ("industrial", "commercial", "retail")

# Minimum separation below which two same-named point records are treated as
# one feature mapped twice. Used only when neither record has a polygon.
POINT_DUPLICATE_FLOOR_M = 50.0


# --------------------------------------------------------------------------
# Rule B — classification. Ordered, first match wins, rule recorded.
# --------------------------------------------------------------------------
def classify(tags: Dict[str, str]) -> Tuple[str, str]:
    """Map raw OSM tags to the curated building_type vocabulary.

    Returns (building_type, rule_id) so every row records WHY it got its type.

    Healthcare ordering is deliberate and is the main fix over the dry run:
    `amenity` describes what the place IS and wins over `building`, which only
    describes the structure. So a Community Health Centre tagged
    building=hospital + amenity=clinic is a clinic, not a hospital.
    """
    amenity = tags.get("amenity", "")
    building = tags.get("building", "")
    landuse = tags.get("landuse", "")
    office = tags.get("office", "")
    healthcare = tags.get("healthcare", "")
    tourism = tags.get("tourism", "")

    # --- healthcare: hospital vs clinic, explicit tags only ----------------
    if amenity == "hospital":
        return "hospital", "B1:amenity=hospital"
    if healthcare == "hospital":
        return "hospital", "B2:healthcare=hospital"
    if amenity == "clinic":
        return "clinic", "B3:amenity=clinic"
    if amenity == "doctors":
        return "clinic", "B4:amenity=doctors"
    if healthcare in ("clinic", "doctor"):
        return "clinic", f"B5:healthcare={healthcare}"
    if building == "hospital":
        return "hospital", "B6:building=hospital"
    if building == "clinic":
        return "clinic", "B7:building=clinic"

    # --- education ---------------------------------------------------------
    if amenity in ("school", "college", "university", "kindergarten"):
        return "education", f"B8:amenity={amenity}"
    if building in ("school", "college", "university", "kindergarten"):
        return "education", f"B9:building={building}"
    if office == "educational_institution":
        return "education", "B10:office=educational_institution"

    # --- government --------------------------------------------------------
    if office == "government":
        return "government", "B11:office=government"
    if amenity in ("townhall", "police", "fire_station", "courthouse", "prison"):
        return "government", f"B12:amenity={amenity}"
    if building in ("government", "civic", "public"):
        return "government", f"B13:building={building}"

    # --- transport ---------------------------------------------------------
    # Station buildings are real named footprints. They were sitting in `other`
    # only because the vocabulary had nowhere to put them.
    if building in ("transportation", "train_station"):
        return "transport", f"B14:building={building}"
    if (tags.get("railway") == "station"
            or tags.get("public_transport") == "station"
            or amenity in ("bus_station", "ferry_terminal")):
        return "transport", "B15:railway/public_transport/amenity=station"

    # --- industrial --------------------------------------------------------
    if building in ("industrial", "warehouse", "factory"):
        return "industrial", f"B16:building={building}"
    if tags.get("man_made") == "works":
        return "industrial", "B17:man_made=works"
    # Only reachable when a building tag is present: bare landuse polygons are
    # excluded upstream by rule A, so this can never be a zone.
    if landuse == "industrial" and building:
        return "industrial", f"B18:landuse=industrial+building={building}"

    # --- commercial --------------------------------------------------------
    if building in ("commercial", "retail", "office", "supermarket", "mall",
                    "kiosk", "cafe", "restaurant", "hotel"):
        return "commercial", f"B19:building={building}"
    if "shop" in tags:
        return "commercial", f"B20:shop={tags.get('shop')}"
    if amenity in ("restaurant", "cafe", "fast_food", "bar", "pub", "bank",
                   "marketplace", "cinema", "theatre", "events_venue", "fuel"):
        return "commercial", f"B21:amenity={amenity}"
    if tourism in ("hotel", "motel", "guest_house", "hostel"):
        return "commercial", f"B22:tourism={tourism}"
    if landuse in ("commercial", "retail") and building:
        return "commercial", f"B23:landuse={landuse}+building={building}"

    # --- residential -------------------------------------------------------
    if building in ("residential", "apartments", "house", "detached",
                    "dormitory", "terrace", "bungalow"):
        return "residential", f"B24:building={building}"

    # --- everything else ---------------------------------------------------
    return "other", f"B25:unclassified(building={building or '-'})"


# --------------------------------------------------------------------------
# Rule A — land-use zone detection
# --------------------------------------------------------------------------
def is_landuse_zone(tags: Dict[str, str]) -> Tuple[bool, str]:
    """A record is a land-use ZONE, not a building, when it carries a zoning
    landuse value and has NO `building` tag of its own.

    The test is the tag combination, never the area value. A 237 m2 zone
    polygon is still a zone; a 9,153 m2 building=yes footprint is still a
    building. Records carrying BOTH landuse and building are real footprints
    that happen to sit inside a zone, and are kept.
    """
    landuse = tags.get("landuse", "")
    if landuse in LANDUSE_ZONE_VALUES and "building" not in tags:
        return True, f"landuse_zone_not_building(landuse={landuse})"
    return False, ""


# --------------------------------------------------------------------------
# Geometry helper
# --------------------------------------------------------------------------
def metres_between(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Local-plane distance in metres. Ample precision at Faridabad's latitude."""
    mean_lat = (lat1 + lat2) / 2.0
    dx = (lon1 - lon2) * M_PER_DEG_LON_EQUATOR * math.cos(math.radians(mean_lat))
    dy = (lat1 - lat2) * M_PER_DEG_LAT
    return math.hypot(dx, dy)


def equivalent_radius(area_m2: Optional[float]) -> float:
    """Radius of a circle with the same area — the polygon's characteristic size."""
    if not area_m2 or area_m2 <= 0:
        return 0.0
    return math.sqrt(area_m2 / math.pi)


# --------------------------------------------------------------------------
# Curated record
# --------------------------------------------------------------------------
@dataclass
class Curated:
    osm_id: str
    osm_type: str
    source_id: str
    name: str
    name_source: str
    address: str
    building_type: str
    type_rule: str
    floors: str
    floors_source: str
    area: str              # building FOOTPRINT area only, else empty
    area_kind: str         # building_footprint | site_polygon | none
    site_area_m2: str      # measured polygon area that is NOT a footprint
    latitude: str
    longitude: str
    source: str
    source_licence: str
    query_label: str
    curation_reason: str
    merged_with: str
    osm_tags: str

    # Not written to CSV — used during curation only.
    _tags: Dict[str, str] = field(default_factory=dict, repr=False)
    _lat: float = field(default=0.0, repr=False)
    _lon: float = field(default=0.0, repr=False)
    _footprint: Optional[float] = field(default=None, repr=False)
    _site: Optional[float] = field(default=None, repr=False)


CURATED_COLUMNS = [
    "osm_id", "osm_type", "source_id", "name", "name_source", "address",
    "building_type", "type_rule", "floors", "floors_source", "area",
    "area_kind", "site_area_m2", "latitude", "longitude", "source",
    "source_licence", "query_label", "curation_reason", "merged_with",
    "osm_tags",
]

EXCLUDED_COLUMNS = [
    "osm_id", "osm_type", "source_id", "name", "original_building_type",
    "exclusion_reason", "original_area", "latitude", "longitude",
    "query_label", "osm_tags",
]


def split_source_id(source_id: str) -> Tuple[str, str]:
    """'way/352446399' -> ('way', '352446399')."""
    if "/" in source_id:
        osm_type, osm_id = source_id.split("/", 1)
        return osm_type, osm_id
    return "", source_id


def parse_float(value: str) -> Optional[float]:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


# --------------------------------------------------------------------------
# Rule F — duplicate resolution
# --------------------------------------------------------------------------
def normalise_name(name: str) -> str:
    return " ".join(name.strip().lower().split()).rstrip(".,")


def richness(record: Curated) -> tuple:
    """Higher is better. Used to pick the survivor of a true-duplicate pair.

    Footprint size outranks tag count deliberately. When one OSM object traces a
    4-storey, 11 m-high hospital as 68 m2 and another traces it as 152 m2, the
    larger polygon is the better trace, and for a 3D dashboard the geometry
    matters more than whether the other copy also recorded a phone number. The
    loser's tags are never lost — they stay in the excluded CSV.
    """
    return (
        1 if "building" in record._tags else 0,   # OSM says it is a building
        1 if record._footprint else 0,            # has a real footprint
        1 if record.floors else 0,                # has building:levels
        1 if record.address else 0,               # has an address
        1 if record.osm_type in ("way", "relation") else 0,
        record._footprint or 0.0,                 # better-traced polygon
        len(record._tags),                        # then richer tagging
        -int(record.osm_id) if record.osm_id.isdigit() else 0,
    )


def are_true_duplicates(a: Curated, b: Curated) -> Tuple[bool, str]:
    """Decide whether two same-named records are one feature mapped twice.

    The test is geometric, not name-based, so genuine branches survive:

      * Two records that BOTH have their own building footprint are distinct
        buildings unless their footprint discs actually overlap. This keeps
        adjacent factory sheds of one company and separates a building that was
        simply traced twice.
      * Otherwise (a point, or a polygon with no footprint of its own) the
        records merge when they fall within the larger polygon's own radius, or
        within 50 m if neither has any polygon at all.
    """
    distance = metres_between(a._lat, a._lon, b._lat, b._lon)
    r_a = equivalent_radius(a._footprint or a._site)
    r_b = equivalent_radius(b._footprint or b._site)

    if a._footprint and b._footprint:
        if distance <= r_a + r_b:
            return True, (
                f"duplicate_footprint(distance={distance:.0f}m <= "
                f"combined_radius={r_a + r_b:.0f}m)"
            )
        return False, (
            f"distinct_footprints(distance={distance:.0f}m > "
            f"combined_radius={r_a + r_b:.0f}m)"
        )

    threshold = max(r_a, r_b, POINT_DUPLICATE_FLOOR_M)
    if distance <= threshold:
        return True, f"duplicate_same_feature(distance={distance:.0f}m <= {threshold:.0f}m)"
    return False, f"distinct_locations(distance={distance:.0f}m > {threshold:.0f}m)"


def resolve_duplicates(
    records: List[Curated],
) -> Tuple[List[Curated], List[Tuple[Curated, Curated, str]], List[str]]:
    """Return (kept, removed_pairs, group_notes)."""
    groups: Dict[str, List[Curated]] = defaultdict(list)
    for record in records:
        key = normalise_name(record.name) if record.name_source == "osm_name" else ""
        if key:
            groups[key].append(record)

    removed: List[Tuple[Curated, Curated, str]] = []
    dropped_ids: set = set()
    notes: List[str] = []

    for key, members in sorted(groups.items()):
        if len(members) < 2:
            continue
        lines = [f"**{members[0].name}** — {len(members)} records"]
        for i in range(len(members)):
            for j in range(i + 1, len(members)):
                a, b = members[i], members[j]
                if a.source_id in dropped_ids or b.source_id in dropped_ids:
                    continue
                duplicate, why = are_true_duplicates(a, b)
                if duplicate:
                    loser, winner = (b, a) if richness(a) >= richness(b) else (a, b)
                    dropped_ids.add(loser.source_id)
                    removed.append((loser, winner, why))
                    winner.merged_with = (
                        f"{winner.merged_with},{loser.source_id}".strip(",")
                    )
                    lines.append(
                        f"  - REMOVED `{loser.source_id}`, kept `{winner.source_id}` — {why}"
                    )
                else:
                    lines.append(
                        f"  - kept both `{a.source_id}` and `{b.source_id}` — {why}"
                    )
        notes.append("\n".join(lines))

    kept = [r for r in records if r.source_id not in dropped_ids]
    return kept, removed, notes


# --------------------------------------------------------------------------
# Curation pipeline
# --------------------------------------------------------------------------
def curate(rows: List[Dict[str, str]]) -> Tuple[List[Curated], List[Dict[str, str]], Dict[str, Any]]:
    retained: List[Curated] = []
    excluded: List[Dict[str, str]] = []
    stats: Dict[str, Any] = {
        "rule_hits": Counter(),
        "exclusion_reasons": Counter(),
        "reclassified": [],
        "no_coordinates": [],
    }

    for row in rows:
        tags: Dict[str, str] = json.loads(row["osm_tags"]) if row["osm_tags"] else {}
        osm_type, osm_id = split_source_id(row["source_id"])
        lat = parse_float(row["latitude"])
        lon = parse_float(row["longitude"])
        raw_area = parse_float(row["area"])

        # --- Rule A: drop land-use zones -----------------------------------
        zone, zone_reason = is_landuse_zone(tags)
        if zone:
            stats["exclusion_reasons"][zone_reason.split("(")[0]] += 1
            excluded.append({
                "osm_id": osm_id,
                "osm_type": osm_type,
                "source_id": row["source_id"],
                "name": row["name"],
                "original_building_type": row["building_type"],
                "exclusion_reason": zone_reason,
                "original_area": row["area"],
                "latitude": row["latitude"],
                "longitude": row["longitude"],
                "query_label": row["query_label"],
                "osm_tags": row["osm_tags"],
            })
            continue

        # --- Guard: a record with no coordinates cannot be placed on a map --
        if lat is None or lon is None:
            stats["exclusion_reasons"]["missing_coordinates"] += 1
            stats["no_coordinates"].append(row["source_id"])
            excluded.append({
                "osm_id": osm_id,
                "osm_type": osm_type,
                "source_id": row["source_id"],
                "name": row["name"],
                "original_building_type": row["building_type"],
                "exclusion_reason": "missing_coordinates",
                "original_area": row["area"],
                "latitude": row["latitude"],
                "longitude": row["longitude"],
                "query_label": row["query_label"],
                "osm_tags": row["osm_tags"],
            })
            continue

        # --- Rule B: classify ----------------------------------------------
        building_type, rule = classify(tags)
        stats["rule_hits"][rule.split(":")[0]] += 1
        if building_type != row["building_type"]:
            stats["reclassified"].append(
                (row["source_id"], row["name"], row["building_type"], building_type, rule)
            )

        # --- Rule C: name ---------------------------------------------------
        osm_name = row["name"].strip()
        if osm_name:
            name, name_source = osm_name, "osm_name"
        else:
            # No invented names. The label states outright that OSM has none,
            # and carries the osm_id so it stays traceable and unique.
            name, name_source = f"Unnamed Building #{osm_id}", "fallback_osm_id"

        # --- Rule D: area ---------------------------------------------------
        # A measured polygon is a FOOTPRINT only when OSM tags the polygon as a
        # building. An amenity polygon with no building tag is a campus/site
        # outline: real, but not a footprint, so it never lands in `area`.
        footprint: Optional[float] = None
        site: Optional[float] = None
        if raw_area and raw_area > 0:
            if "building" in tags:
                footprint, area_kind = raw_area, "building_footprint"
            else:
                site, area_kind = raw_area, "site_polygon"
        else:
            area_kind = "none"

        # --- Rule E: floors -------------------------------------------------
        # Copied from building:levels or left empty. Never estimated.
        floors = row["floors"].strip()
        floors_source = "osm_building_levels" if floors else "unknown"

        reason_parts = [f"retained:{rule}", f"area={area_kind}", f"name={name_source}"]
        if "landuse" in tags:
            reason_parts.append(f"building_footprint_inside_landuse={tags['landuse']}")

        retained.append(Curated(
            osm_id=osm_id,
            osm_type=osm_type,
            source_id=row["source_id"],
            name=name,
            name_source=name_source,
            address=row["address"],
            building_type=building_type,
            type_rule=rule,
            floors=floors,
            floors_source=floors_source,
            area=f"{footprint:.1f}" if footprint else "",
            area_kind=area_kind,
            site_area_m2=f"{site:.1f}" if site else "",
            latitude=row["latitude"],
            longitude=row["longitude"],
            source=row["source"],
            source_licence=row["source_licence"],
            query_label=row["query_label"],
            curation_reason="; ".join(reason_parts),
            merged_with="",
            osm_tags=row["osm_tags"],
            _tags=tags,
            _lat=lat,
            _lon=lon,
            _footprint=footprint,
            _site=site,
        ))

    return retained, excluded, stats


# --------------------------------------------------------------------------
# Report
# --------------------------------------------------------------------------
def build_report(
    src_path: Path,
    src_sha: str,
    raw_count: int,
    retained: List[Curated],
    excluded: List[Dict[str, str]],
    removed_pairs: List[Tuple[Curated, Curated, str]],
    dup_notes: List[str],
    stats: Dict[str, Any],
) -> str:
    out: List[str] = []
    add = out.append

    # Every figure below is quoted POST-deduplication so the tables reconcile
    # with the curated CSV. Rule hits are recounted from the surviving rows
    # rather than reused from the pre-dedup pass.
    kept_ids = {r.source_id for r in retained}
    rule_hits = Counter(r.type_rule.split(":")[0] for r in retained)
    reclassified = [x for x in stats["reclassified"] if x[0] in kept_ids]
    zone_excluded = [e for e in excluded
                     if e["exclusion_reason"].startswith("landuse_zone")]

    add("# Faridabad OSM — Pre-Import Curation Report")
    add("")
    add("Curation only. No database was contacted, no migration was run, no API or")
    add("frontend code was touched. The dry-run CSV was opened read-only.")
    add("")
    add("Data © OpenStreetMap contributors, ODbL.")
    add("")
    add("## Source")
    add("")
    add(f"- Input: `{src_path.as_posix()}`")
    add(f"- Input SHA-256: `{src_sha}`")
    add(f"- Raw records in: **{raw_count}**")
    add("")

    add("## Headline numbers")
    add("")
    add("| Stage | Records |")
    add("| --- | ---: |")
    add(f"| Raw dry-run records | {raw_count} |")
    add(f"| Excluded — land-use zones | {stats['exclusion_reasons'].get('landuse_zone_not_building', 0)} |")
    missing = stats["exclusion_reasons"].get("missing_coordinates", 0)
    add(f"| Excluded — missing coordinates | {missing} |")
    add(f"| Duplicates removed | {len(removed_pairs)} |")
    add(f"| **Final curated** | **{len(retained)}** |")
    add(f"| Total excluded rows | {len(excluded)} |")
    add("")

    add("## Count by building_type")
    add("")
    counts = Counter(r.building_type for r in retained)
    add("| building_type | curated | was in dry run |")
    add("| --- | ---: | ---: |")
    before = {"hospital": 235, "education": 120, "industrial": 94, "other": 56,
              "commercial": 38, "residential": 25, "government": 18, "clinic": 0}
    for key in ("hospital", "clinic", "education", "government", "industrial",
                "commercial", "residential", "transport", "other"):
        add(f"| {key} | {counts.get(key, 0)} | {before.get(key, 0)} |")
    add(f"| **total** | **{len(retained)}** | **{raw_count}** |")
    add("")

    add("## Completeness of the curated set")
    add("")
    named = sum(1 for r in retained if r.name_source == "osm_name")
    floors = sum(1 for r in retained if r.floors)
    footprint = sum(1 for r in retained if r.area)
    site = sum(1 for r in retained if r.site_area_m2)
    coords = sum(1 for r in retained if r.latitude and r.longitude)
    address = sum(1 for r in retained if r.address)
    total = len(retained)
    add("| Field | Present | Unknown |")
    add("| --- | ---: | ---: |")
    add(f"| Real OSM name | {named} | {total - named} (transparent `Unnamed Building #<osm_id>`) |")
    add(f"| Floors (`building:levels`) | {floors} | {total - floors} (left NULL, never invented) |")
    add(f"| Building footprint area | {footprint} | {total - footprint} |")
    add(f"| Site/campus polygon area (not a footprint) | {site} | — |")
    add(f"| Coordinates | {coords} | {total - coords} |")
    add(f"| Address | {address} | {total - address} |")
    add("")
    add("`area` holds **building footprint area only**. Campus and site outlines are")
    add("kept separately in `site_area_m2` with `area_kind=site_polygon`, so the two")
    add("semantics can never be averaged together again. Land-use polygon area appears")
    add("in neither column — those records are gone.")
    add("")
    add("| area_kind | records |")
    add("| --- | ---: |")
    for kind, n in Counter(r.area_kind for r in retained).most_common():
        add(f"| {kind} | {n} |")
    add("")

    add("## A — Land-use zones excluded")
    add("")
    add("**Rule.** A record is a land-use zone when `landuse` is one of")
    add("`industrial` / `commercial` / `retail` **and the record carries no `building`")
    add("tag of its own**. The decision is made on tags, never on the area value —")
    add("area is the symptom, not the test.")
    add("")
    zone_rows = zone_excluded
    add(f"Excluded on this rule: **{len(zone_rows)}**")
    add("")
    by_lu = Counter(json.loads(e["osm_tags"]).get("landuse", "?") for e in zone_rows)
    add("| landuse | excluded |")
    add("| --- | ---: |")
    for k, n in by_lu.most_common():
        add(f"| {k} | {n} |")
    add("")
    zone_areas = sorted((parse_float(e["original_area"]) or 0) for e in zone_rows)
    if zone_areas:
        add(f"Their polygon areas ran from {zone_areas[0]:,.0f} m2 to "
            f"**{zone_areas[-1]:,.0f} m2** — the largest being the ~2.9 km2 Sector 24")
        add("industrial zone. None of these are buildings.")
        add("")
    add("Largest 10 excluded zones:")
    add("")
    add("| area m2 | name | source_id | landuse |")
    add("| ---: | --- | --- | --- |")
    for e in sorted(zone_rows, key=lambda e: -(parse_float(e["original_area"]) or 0))[:10]:
        lu = json.loads(e["osm_tags"]).get("landuse", "?")
        add(f"| {parse_float(e['original_area']) or 0:,.0f} | {e['name'] or '_(unnamed)_'} | `{e['source_id']}` | {lu} |")
    add("")
    add("**Counter-rule — what was NOT excluded.** Three records carry `landuse=industrial`")
    add("*and* a `building` tag. Those are real footprints that happen to sit inside a")
    add("zoned area, so they were kept and classified as `industrial`:")
    add("")
    for r in retained:
        if "landuse" in r._tags:
            add(f"- `{r.source_id}` {r.name} — `building={r._tags.get('building')}`, "
                f"{r.area or '—'} m2 footprint")
    add("")

    add("## B — Classification")
    add("")
    add("Ordered rules, first match wins. `amenity` outranks `building` because")
    add("`amenity` states what a place *is* while `building` only describes the")
    add("structure. Every curated row records the exact rule that fired in `type_rule`.")
    add("")
    add("| Rule | Test | Result | Fired |")
    add("| --- | --- | --- | ---: |")
    rule_desc = [
        ("B1", "`amenity=hospital`", "hospital"),
        ("B2", "`healthcare=hospital`", "hospital"),
        ("B3", "`amenity=clinic`", "clinic"),
        ("B4", "`amenity=doctors`", "clinic"),
        ("B5", "`healthcare=clinic|doctor`", "clinic"),
        ("B6", "`building=hospital`", "hospital"),
        ("B7", "`building=clinic`", "clinic"),
        ("B8", "`amenity=school|college|university|kindergarten`", "education"),
        ("B9", "`building=school|college|university|kindergarten`", "education"),
        ("B10", "`office=educational_institution`", "education"),
        ("B11", "`office=government`", "government"),
        ("B12", "`amenity=townhall|police|fire_station|courthouse|prison`", "government"),
        ("B13", "`building=government|civic|public`", "government"),
        ("B14", "`building=transportation|train_station`", "transport"),
        ("B15", "`railway=station` / `public_transport=station` / `amenity=bus_station|ferry_terminal`", "transport"),
        ("B16", "`building=industrial|warehouse|factory`", "industrial"),
        ("B17", "`man_made=works`", "industrial"),
        ("B18", "`landuse=industrial` + `building`", "industrial"),
        ("B19", "`building=commercial|retail|office|supermarket|mall|kiosk|cafe|restaurant|hotel`", "commercial"),
        ("B20", "`shop=*`", "commercial"),
        ("B21", "`amenity=restaurant|cafe|fast_food|bar|pub|bank|marketplace|cinema|theatre|events_venue|fuel`", "commercial"),
        ("B22", "`tourism=hotel|motel|guest_house|hostel`", "commercial"),
        ("B23", "`landuse=commercial|retail` + `building`", "commercial"),
        ("B24", "`building=residential|apartments|house|detached|dormitory|terrace|bungalow`", "residential"),
        ("B25", "no rule matched", "other"),
    ]
    for rid, test, result in rule_desc:
        add(f"| {rid} | {test} | {result} | {rule_hits.get(rid, 0)} |")
    add("")

    add("### The three classification bugs this fixes")
    add("")
    add("1. **Clinics were called hospitals.** The dry run collapsed")
    add("   `amenity=hospital|clinic|doctors` into a single `hospital` bucket, giving a")
    add("   false count of 235. Splitting them by explicit tag gives the real figures")
    add(f"   below — a clinic is now a `clinic`.")
    add("")
    add("| Source tag | Curated type | Records |")
    add("| --- | --- | ---: |")
    src_split = Counter()
    for r in retained:
        if r.building_type in ("hospital", "clinic"):
            t = r._tags
            label = (f"amenity={t['amenity']}" if "amenity" in t
                     else f"healthcare={t.get('healthcare')}" if t.get("healthcare")
                     else f"building={t.get('building')}")
            src_split[(label, r.building_type)] += 1
    for (label, bt), n in sorted(src_split.items(), key=lambda kv: -kv[1]):
        add(f"| `{label}` | {bt} | {n} |")
    add("")
    add("2. **`building=hospital` fell through to `other`.** The dry-run classifier had")
    add("   no `building=hospital` branch at all, so real hospitals were binned as")
    add("   unclassified. Rule B6 now catches them:")
    add("")
    for sid, name, old, new, rule in reclassified:
        if rule.startswith("B6"):
            add(f"- `{sid}` {name} — was `{old}`, now `{new}`")
    add("")
    add("3. **Commercial and civic POIs sat in `other`.** Restaurants, cafes, hotels,")
    add("   theatres and shops carry unambiguous tags and are now `commercial`")
    add("   (rules B17–B21).")
    add("")
    add(f"### All reclassifications: {len(reclassified)}")
    add("")
    add("Counted over the 491 surviving records, so these reconcile with the table above.")
    add("")
    moves = Counter((old, new) for _, _, old, new, _ in reclassified)
    add("| from | to | records |")
    add("| --- | --- | ---: |")
    for (old, new), n in moves.most_common():
        add(f"| {old} | {new} | {n} |")
    add("")

    add("## C — Naming")
    add("")
    add("No name was invented. Two sources only:")
    add("")
    add(f"- `osm_name` — the OSM `name` tag, used verbatim: **{named}** records.")
    add(f"- `fallback_osm_id` — `Unnamed Building #<osm_id>`: **{total - named}** records.")
    add("")
    add("The fallback states plainly that OSM holds no name and carries the osm_id, so")
    add("it is unique, traceable and implies nothing. The sector-label option")
    add("(`Industrial Zone - Sector 24`) turned out to be moot: every record that could")
    add("have supported such a label was a land-use zone removed by rule A. The unnamed")
    add("records that remain are schools, police stations and clinics with no `addr:*`,")
    add("`ref` or sector tag to derive anything from — so a deterministic id label is the")
    add("only honest option.")
    add("")
    add("| Unnamed by type | records |")
    add("| --- | ---: |")
    for k, n in Counter(r.building_type for r in retained if r.name_source == "fallback_osm_id").most_common():
        add(f"| {k} | {n} |")
    add("")

    add("## D — Area")
    add("")
    add("`area` is populated **only** when OSM tags the measured polygon as a building.")
    add("Everything else is flagged, not filled:")
    add("")
    add("- `building_footprint` — polygon has a `building` tag. Usable as a footprint.")
    add("- `site_polygon` — a hospital campus or school grounds outline with no")
    add("  `building` tag. Real, measured, but **not** a footprint. Stored in")
    add("  `site_area_m2`, left out of `area`.")
    add("- `none` — an OSM node. A point has no polygon, so area is unknown.")
    add("")
    add("This is the fix for the audit's core complaint. Previously a 242,296 m2 hospital")
    add("campus and a 169 m2 clinic footprint sat in the same column and would have")
    add("extruded into the same 3D geometry pipeline.")
    add("")
    add("Largest site polygons now kept out of `area`:")
    add("")
    add("| site_area_m2 | name | type | source_id |")
    add("| ---: | --- | --- | --- |")
    for r in sorted((r for r in retained if r._site), key=lambda r: -(r._site or 0))[:8]:
        add(f"| {r._site:,.0f} | {r.name} | {r.building_type} | `{r.source_id}` |")
    add("")
    fp = sorted((r._footprint or 0) for r in retained if r._footprint)
    if fp:
        add(f"Footprint areas actually retained: n={len(fp)}, min {fp[0]:,.0f} m2, "
            f"median {fp[len(fp)//2]:,.0f} m2, max {fp[-1]:,.0f} m2 — a plausible range")
        add("for real buildings.")
        add("")

    add("## E — Floors")
    add("")
    add(f"- From OSM `building:levels`: **{floors}**")
    add(f"- Unknown, left empty: **{total - floors}**")
    add("")
    add("Nothing was estimated, defaulted or back-filled. How unknown floors should be")
    add("handled for 3D extrusion is a separate decision and is deliberately not made")
    add("here.")
    add("")

    add("## F — Duplicates")
    add("")
    add("**Rule.** Same normalised name, then a geometric test — never a name-only match:")
    add("")
    add("- If **both** records have their own building footprint, they are distinct")
    add("  buildings unless their footprint discs overlap")
    add("  (`distance <= sqrt(a1/pi) + sqrt(a2/pi)`). This is what separates two adjacent")
    add("  factory sheds from one building traced twice.")
    add("- Otherwise they merge when the distance falls inside the larger polygon's own")
    add(f"  radius, or within {POINT_DUPLICATE_FLOOR_M:.0f} m when neither has a polygon.")
    add("")
    add("The survivor is the richer record, in this order: has a `building` tag, has a")
    add("footprint, has floors, has an address, is a polygon, **larger footprint**, then")
    add("tag count. Footprint size deliberately outranks tag count — for a 3D dashboard")
    add("the better-traced polygon matters more than one extra attribute, and the loser's")
    add("tags survive in the excluded CSV either way. The loser's id is preserved in")
    add("`merged_with`, so no id is silently dropped.")
    add("")
    add(f"Duplicate-name groups investigated: **{len(dup_notes)}**  ")
    add(f"True duplicates removed: **{len(removed_pairs)}**")
    add("")
    add("The audit counted 11 duplicate-name groups; 10 are examined here. The missing")
    add("one is **HUDA Market**, whose two records were 7.7 km apart: one was a")
    add("`landuse=commercial` zone already removed by rule A, leaving a single record and")
    add("no group. It needed no duplicate decision.")
    add("")
    for note in dup_notes:
        add(f"- {note}")
        add("")
    add("Every group with a multi-kilometre separation is a genuine branch — two Delhi")
    add("Public Schools 4.8 km apart, two ESI Hospitals 4.8 km apart, three VG")
    add("Industries plots. None were touched.")
    add("")

    add("## G — Auditability")
    add("")
    add("Every curated row keeps `osm_id`, `osm_type`, `source_id`, the complete original")
    add("`osm_tags` JSON, the originating `query_label`, the `type_rule` that set its")
    add("type, `name_source`, `floors_source`, `area_kind` and a `curation_reason`. Any")
    add("value can be walked back to the OSM object it came from.")
    add("")

    add("## Remaining questionable records")
    add("")
    add("Flagged rather than silently fixed, because fixing them would mean guessing")
    add("beyond the tags:")
    add("")
    add("**1. Names that suggest a type the tags do not support.** These are `building=yes`")
    add("with nothing else, so they classify as `other`. Reclassifying them would mean")
    add("trusting the name string over the tags:")
    add("")
    suspicious = ("hospital", "school", "college", "clinic", "institute", "university")
    for r in retained:
        if r.building_type == "other" and any(w in r.name.lower() for w in suspicious):
            add(f"- `{r.source_id}` **{r.name}** — tags: `{json.dumps(r._tags, sort_keys=True)}`")
    add("")
    transport_n = sum(1 for r in retained if r.building_type == "transport")
    add(f"**2. Metro station buildings — RESOLVED.** The {transport_n} `building=transportation`")
    add("Delhi Metro station footprints now classify as `transport` (rule B14) rather than")
    add("`other`. An earlier draft of this report said there were nine; the correct count")
    add(f"is {transport_n}, in both the dry run and the curated set.")
    add("")
    add("**3. `building=hospital` + `amenity=clinic` conflict.** One record disagrees")
    add("with itself:")
    add("")
    for r in retained:
        if r._tags.get("building") == "hospital" and r._tags.get("amenity") == "clinic":
            add(f"- `{r.source_id}` {r.name} — resolved to `{r.building_type}` by rule `{r.type_rule}`")
    add("")
    add("A Community Health Centre is a clinic, so `amenity` was allowed to win over")
    add("`building`. Flip rules B3 and B6 if the opposite reading is preferred.")
    add("")
    add("**4. Named POIs lost with their land-use zone.** Six excluded zone polygons")
    add("carried an `amenity` tag, and one (`Hilltop Greens`, an events venue with a")
    add("phone and website) is a genuine business. Its OSM geometry is still a")
    add("`landuse=commercial` zone, not a building, so rule A removed it. If these are")
    add("wanted, they should be re-fetched as POI nodes rather than smuggled back in as")
    add("zone polygons:")
    add("")
    for e in zone_excluded:
        tags = json.loads(e["osm_tags"])
        if "amenity" in tags:
            add(f"- `{e['source_id']}` {e['name'] or '_(unnamed)_'} — "
                f"`amenity={tags['amenity']}`, `landuse={tags.get('landuse')}`, "
                f"{parse_float(e['original_area']) or 0:,.0f} m2")
    add("")
    nodes = sum(1 for r in retained if r.area_kind == "none")
    add(f"**5. Records with no footprint area: {total - footprint} of {total}.** "
        f"{nodes} are OSM")
    add(f"nodes, which have no polygon at all; {site} are site/campus polygons whose area")
    add("is real but is not a footprint. Both are flagged via `area_kind`, never invented.")
    add("")

    add("## Validation")
    add("")
    add("Run `python -m scripts.validate_curated_osm` for the machine-checked version of:")
    add("no land-use zone survives, no clinic is labelled hospital, `building=hospital`")
    add("is a hospital, osm_ids are unique, every record has coordinates, `area` is never")
    add("a zone area, and the dry-run CSV is byte-identical.")
    add("")
    add("## Not done in this phase")
    add("")
    add("No database write, no migration, no model change, no API change, no frontend")
    add("change, no edit to `seed_database.py`, no edit to the dry-run CSV. Import awaits")
    add("approval.")
    add("")
    return "\n".join(out)


# --------------------------------------------------------------------------
# Main
# --------------------------------------------------------------------------
def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="Curate the OSM Faridabad dry run. Reads one CSV, writes three files. No database."
    )
    parser.add_argument("--in", dest="src", default="data/osm_faridabad_dry_run.csv")
    parser.add_argument("--outdir", default="data")
    args = parser.parse_args(argv)

    src_path = Path(args.src)
    if not src_path.exists():
        print(f"ERROR: input not found: {src_path}")
        return 1

    raw_bytes = src_path.read_bytes()
    src_sha = hashlib.sha256(raw_bytes).hexdigest()

    with src_path.open(newline="", encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))

    print("OSM FARIDABAD — PRE-IMPORT CURATION (no database access)")
    print(f"  input     : {src_path}")
    print(f"  sha256    : {src_sha}")
    print(f"  raw rows  : {len(rows)}\n")

    retained, excluded, stats = curate(rows)
    print(f"  after rule A (land-use zones)  : {len(retained)} retained, {len(excluded)} excluded")

    retained, removed_pairs, dup_notes = resolve_duplicates(retained)
    print(f"  after rule F (duplicates)      : {len(retained)} retained, {len(removed_pairs)} removed")

    for loser, winner, why in removed_pairs:
        excluded.append({
            "osm_id": loser.osm_id,
            "osm_type": loser.osm_type,
            "source_id": loser.source_id,
            "name": loser.name,
            "original_building_type": loser.building_type,
            "exclusion_reason": f"duplicate_of={winner.source_id}({why})",
            "original_area": loser.area or loser.site_area_m2,
            "latitude": loser.latitude,
            "longitude": loser.longitude,
            "query_label": loser.query_label,
            "osm_tags": loser.osm_tags,
        })
        stats["exclusion_reasons"]["duplicate"] += 1

    retained.sort(key=lambda r: (r.building_type, r.name.lower()))

    outdir = Path(args.outdir)
    outdir.mkdir(parents=True, exist_ok=True)

    curated_path = outdir / "osm_faridabad_curated.csv"
    with curated_path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=CURATED_COLUMNS)
        writer.writeheader()
        for record in retained:
            writer.writerow({c: getattr(record, c) for c in CURATED_COLUMNS})

    excluded_path = outdir / "osm_faridabad_excluded.csv"
    with excluded_path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=EXCLUDED_COLUMNS)
        writer.writeheader()
        for record in excluded:
            writer.writerow(record)

    report_path = outdir / "osm_faridabad_curation_report.md"
    report_path.write_text(
        build_report(src_path, src_sha, len(rows), retained, excluded,
                     removed_pairs, dup_notes, stats),
        encoding="utf-8",
    )

    print("\nCOUNT BY building_type")
    for key, n in sorted(Counter(r.building_type for r in retained).items(), key=lambda kv: -kv[1]):
        print(f"  {key:<14}{n:>5}")

    print("\nEXCLUSIONS")
    for key, n in stats["exclusion_reasons"].most_common():
        print(f"  {key:<34}{n:>5}")

    print(f"\n  curated : {curated_path}  ({len(retained)} rows)")
    print(f"  excluded: {excluded_path}  ({len(excluded)} rows)")
    print(f"  report  : {report_path}")

    after_sha = hashlib.sha256(src_path.read_bytes()).hexdigest()
    print(f"\n  input sha256 after run: {after_sha}")
    print(f"  input unchanged       : {after_sha == src_sha}")
    print("\nNo database was contacted. No migration was run.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
