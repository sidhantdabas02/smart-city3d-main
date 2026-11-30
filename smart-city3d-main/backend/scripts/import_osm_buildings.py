"""READ-ONLY dry run: fetch real Faridabad buildings/POIs from OpenStreetMap.

WHAT THIS SCRIPT DOES
    Queries the Overpass API for meaningful, identifiable Faridabad features,
    normalises them into one flat structure, deduplicates, and writes a CSV for
    human review.

WHAT THIS SCRIPT DELIBERATELY DOES NOT DO
    It does not import anything from app/, does not open a database connection,
    does not create migrations, and does not touch seed_database.py. There is
    no SQLAlchemy import anywhere in this file, so it cannot write to
    PostgreSQL even by accident. Its only output is a CSV file.

WHY IT DOES NOT FETCH EVERY BUILDING
    The urban core holds ~39,538 `building=*` footprints, but only ~130 are
    named and ~29 carry `building:levels`. Importing all of them would add tens
    of thousands of anonymous polygons with no type and no name. Instead this
    script targets features that are actually identifiable — hospitals,
    schools, colleges, government, industrial, commercial and named buildings —
    which the research put at roughly 300-600 records.

DATA HONESTY
    Nothing is invented. Names, addresses and coordinates come straight from
    OSM. Footprint area is derived mathematically from real polygon geometry.
    Floor counts are copied from `building:levels` when present and left EMPTY
    otherwise — never guessed. Every row keeps its raw OSM tags so any value
    can be audited back to source.

LICENCE
    OpenStreetMap data is ODbL. Attribution is required wherever it is used:
    "© OpenStreetMap contributors".

Usage (from backend/):
    python -m scripts.import_osm_buildings
    python -m scripts.import_osm_buildings --out data/custom.csv --sleep 5
"""
from __future__ import annotations

import argparse
import csv
import json
import math
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

# --------------------------------------------------------------------------
# Verified constants (see the Faridabad data-source research report)
# --------------------------------------------------------------------------
OVERPASS_ENDPOINT = "https://overpass-api.de/api/interpreter"

# Faridabad district, OSM relation 10398275 -> Overpass area id.
FARIDABAD_DISTRICT_AREA = 3610398275

# Verified urban-core bounding box (south, west, north, east).
CORE_BBOX = (28.35, 77.28, 28.47, 77.36)

SOURCE = "osm"
SOURCE_LICENCE = "ODbL"

# Metres per degree. Good to well under 1% at Faridabad's latitude, which is
# far more precision than a footprint area needs.
M_PER_DEG_LAT = 110_540.0
M_PER_DEG_LON_EQUATOR = 111_320.0


# --------------------------------------------------------------------------
# Building type mapping — deterministic, ordered, first match wins
# --------------------------------------------------------------------------
def classify(tags: Dict[str, str]) -> Tuple[str, str]:
    """Map raw OSM tags to our building_type vocabulary.

    Returns (building_type, matched_rule) so the CSV records WHY each row got
    its type — no silent reclassification.
    """
    amenity = tags.get("amenity", "")
    building = tags.get("building", "")
    landuse = tags.get("landuse", "")
    office = tags.get("office", "")
    healthcare = tags.get("healthcare", "")

    if amenity in ("hospital", "clinic", "doctors") or healthcare in (
        "hospital",
        "clinic",
    ):
        return "hospital", f"amenity/healthcare={amenity or healthcare}"

    if amenity in ("school", "college", "university", "kindergarten"):
        return "education", f"amenity={amenity}"
    if building in ("school", "college", "university"):
        return "education", f"building={building}"

    if (
        office == "government"
        or amenity in ("townhall", "police", "fire_station", "courthouse")
        or building in ("government", "civic", "public")
    ):
        return "government", f"office/amenity/building={office or amenity or building}"

    if (
        landuse == "industrial"
        or building in ("industrial", "warehouse", "factory")
        or tags.get("man_made") == "works"
    ):
        return "industrial", f"landuse/building/man_made={landuse or building or 'works'}"

    if (
        landuse in ("commercial", "retail")
        or building in ("commercial", "retail", "office", "supermarket", "mall")
        or "shop" in tags
    ):
        return "commercial", f"landuse/building/shop={landuse or building or tags.get('shop')}"

    if building in ("residential", "apartments", "house", "detached", "dormitory"):
        return "residential", f"building={building}"

    return "other", f"unmatched(building={building or '-'})"


# --------------------------------------------------------------------------
# Geometry helpers — real maths on real coordinates, nothing invented
# --------------------------------------------------------------------------
def _projected(coords: List[Tuple[float, float]]) -> List[Tuple[float, float]]:
    """Project lat/lon to local metres (equirectangular about the mean lat)."""
    mean_lat = sum(c[0] for c in coords) / len(coords)
    mx = M_PER_DEG_LON_EQUATOR * math.cos(math.radians(mean_lat))
    return [(lon * mx, lat * M_PER_DEG_LAT) for lat, lon in coords]


def polygon_area_m2(coords: List[Tuple[float, float]]) -> Optional[float]:
    """Shoelace area of a closed ring, in square metres."""
    if len(coords) < 3:
        return None
    pts = _projected(coords)
    total = 0.0
    for i in range(len(pts)):
        x1, y1 = pts[i]
        x2, y2 = pts[(i + 1) % len(pts)]
        total += x1 * y2 - x2 * y1
    area = abs(total) / 2.0
    return area if area > 0 else None


def polygon_centroid(coords: List[Tuple[float, float]]) -> Optional[Tuple[float, float]]:
    """Area-weighted centroid, falling back to the vertex mean for degenerate rings."""
    if not coords:
        return None
    if len(coords) < 3:
        return (
            sum(c[0] for c in coords) / len(coords),
            sum(c[1] for c in coords) / len(coords),
        )

    mean_lat = sum(c[0] for c in coords) / len(coords)
    mx = M_PER_DEG_LON_EQUATOR * math.cos(math.radians(mean_lat))
    pts = [(lon * mx, lat * M_PER_DEG_LAT) for lat, lon in coords]

    cross_sum = cx = cy = 0.0
    for i in range(len(pts)):
        x1, y1 = pts[i]
        x2, y2 = pts[(i + 1) % len(pts)]
        cross = x1 * y2 - x2 * y1
        cross_sum += cross
        cx += (x1 + x2) * cross
        cy += (y1 + y2) * cross

    if abs(cross_sum) < 1e-9:  # degenerate / collinear
        return (
            sum(c[0] for c in coords) / len(coords),
            sum(c[1] for c in coords) / len(coords),
        )

    cx /= 3.0 * cross_sum
    cy /= 3.0 * cross_sum
    return (cy / M_PER_DEG_LAT, cx / mx)


# --------------------------------------------------------------------------
# Normalised record
# --------------------------------------------------------------------------
@dataclass
class Record:
    name: str
    address: str
    building_type: str
    latitude: Optional[float]
    longitude: Optional[float]
    floors: Optional[int]
    area: Optional[float]
    source: str
    source_id: str
    source_licence: str
    geometry_type: str
    floors_estimated: bool
    area_estimated: bool
    # Audit trail
    type_rule: str = ""
    osm_tags: str = ""
    query_label: str = ""


def build_address(tags: Dict[str, str]) -> str:
    """Assemble an address from whatever addr:* parts OSM actually has.

    Returns "" when OSM has nothing — an empty string, never a placeholder.
    """
    parts = [
        tags.get("addr:housenumber", ""),
        tags.get("addr:street", ""),
        tags.get("addr:suburb", ""),
        tags.get("addr:city", ""),
        tags.get("addr:postcode", ""),
    ]
    return ", ".join(p for p in parts if p).strip()


def parse_levels(tags: Dict[str, str]) -> Optional[int]:
    """Read building:levels only when it is a clean number. Never guess."""
    raw = tags.get("building:levels") or tags.get("levels")
    if not raw:
        return None
    try:
        value = float(str(raw).strip().split(";")[0])
    except (ValueError, AttributeError):
        return None
    if value <= 0 or value > 200:  # implausible -> treat as unknown
        return None
    return int(round(value))


def normalise(element: Dict[str, Any], query_label: str) -> Optional[Record]:
    osm_type = element.get("type")
    osm_id = element.get("id")
    if osm_type not in ("node", "way", "relation") or osm_id is None:
        return None

    tags: Dict[str, str] = element.get("tags", {}) or {}
    lat = lon = None
    area: Optional[float] = None
    area_estimated = True

    if osm_type == "node":
        lat, lon = element.get("lat"), element.get("lon")
        # A node is a point: OSM gives no footprint, so area is simply unknown.
        area, area_estimated = None, True
    else:
        geometry = element.get("geometry")
        if geometry:
            coords = [
                (g["lat"], g["lon"])
                for g in geometry
                if g.get("lat") is not None and g.get("lon") is not None
            ]
            if coords:
                centroid = polygon_centroid(coords)
                if centroid:
                    lat, lon = centroid
                computed = polygon_area_m2(coords)
                if computed:
                    # Derived from the real polygon, so this is measured, not guessed.
                    area, area_estimated = round(computed, 1), False

        if lat is None:
            centre = element.get("center")
            if centre:
                lat, lon = centre.get("lat"), centre.get("lon")
        if lat is None:
            bounds = element.get("bounds")
            if bounds:
                lat = (bounds["minlat"] + bounds["maxlat"]) / 2
                lon = (bounds["minlon"] + bounds["maxlon"]) / 2

    building_type, rule = classify(tags)
    floors = parse_levels(tags)

    return Record(
        name=tags.get("name", "").strip(),
        address=build_address(tags),
        building_type=building_type,
        latitude=round(lat, 7) if lat is not None else None,
        longitude=round(lon, 7) if lon is not None else None,
        floors=floors,
        area=area,
        source=SOURCE,
        source_id=f"{osm_type}/{osm_id}",
        source_licence=SOURCE_LICENCE,
        geometry_type=osm_type,
        floors_estimated=floors is None,
        area_estimated=area_estimated,
        type_rule=rule,
        osm_tags=json.dumps(tags, ensure_ascii=False, sort_keys=True),
        query_label=query_label,
    )


# --------------------------------------------------------------------------
# Overpass access
# --------------------------------------------------------------------------
@dataclass
class Query:
    label: str
    body: str
    note: str = ""


def build_queries(timeout: int) -> List[Query]:
    """Targeted queries instead of one district-wide building=* fetch.

    The district-wide building query was verified to time out on the public
    endpoint, and would return ~39.5k mostly-anonymous polygons anyway. These
    six queries each return tens-to-low-hundreds of identifiable features.
    """
    area = f"area({FARIDABAD_DISTRICT_AREA})->.a;"
    s, w, n, e = CORE_BBOX
    bbox = f"{s},{w},{n},{e}"

    return [
        Query(
            "healthcare",
            f'[out:json][timeout:{timeout}];{area}'
            f'(nwr["amenity"~"^(hospital|clinic|doctors)$"](area.a););out geom;',
            "hospitals, clinics, doctors — district",
        ),
        Query(
            "education",
            f'[out:json][timeout:{timeout}];{area}'
            f'(nwr["amenity"~"^(school|college|university|kindergarten)$"](area.a););out geom;',
            "schools, colleges, universities — district",
        ),
        Query(
            "government",
            f'[out:json][timeout:{timeout}];{area}'
            f'(nwr["office"="government"](area.a);'
            f'nwr["amenity"~"^(townhall|police|fire_station|courthouse)$"](area.a););out geom;',
            "government offices, townhall, police, fire, courts — district",
        ),
        Query(
            "industrial",
            f'[out:json][timeout:{timeout}];{area}'
            f'(nwr["landuse"="industrial"](area.a););out geom;',
            "industrial land use — district",
        ),
        Query(
            "commercial",
            f'[out:json][timeout:{timeout}];{area}'
            f'(nwr["landuse"~"^(commercial|retail)$"](area.a););out geom;',
            "commercial and retail land use — district",
        ),
        Query(
            "named_buildings",
            f'[out:json][timeout:{timeout}];'
            f'(way["building"]["name"]({bbox});'
            f'relation["building"]["name"]({bbox}););out geom;',
            "named building footprints — urban-core bbox",
        ),
    ]


def run_query(
    query: Query, endpoint: str, attempts: int = 3, backoff: int = 20
) -> Tuple[Optional[List[Dict[str, Any]]], str]:
    """Execute one Overpass query. Returns (elements, status_message).

    Overpass answers "server busy" with an HTML error page rather than an HTTP
    error, so the response is checked for JSON rather than trusting the status.
    """
    data = urllib.parse.urlencode({"data": query.body}).encode()

    for attempt in range(1, attempts + 1):
        try:
            request = urllib.request.Request(
                endpoint,
                data=data,
                headers={
                    # Overpass asks for an identifying UA.
                    "User-Agent": "smart-city-3d-dryrun/1.0 (OSM import prototype)",
                    "Accept": "application/json",
                },
            )
            with urllib.request.urlopen(request, timeout=300) as response:
                raw = response.read().decode("utf-8", errors="replace")
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            if attempt < attempts:
                print(f"    attempt {attempt} network error ({exc}); retrying in {backoff}s")
                time.sleep(backoff)
                continue
            return None, f"network error after {attempts} attempts: {exc}"

        stripped = raw.lstrip()
        if not stripped.startswith("{"):
            snippet = " ".join(raw.split())[:160]
            if attempt < attempts:
                print(f"    attempt {attempt} non-JSON (server busy); retrying in {backoff}s")
                time.sleep(backoff)
                continue
            return None, f"Overpass returned non-JSON after {attempts} attempts: {snippet}"

        try:
            payload = json.loads(raw)
        except json.JSONDecodeError as exc:
            return None, f"JSON decode failed: {exc}"

        return payload.get("elements", []), "ok"

    return None, "exhausted attempts"


# --------------------------------------------------------------------------
# Deduplication
# --------------------------------------------------------------------------
def deduplicate(records: List[Record]) -> Tuple[List[Record], int, int]:
    """Remove exact and near duplicates.

    Two passes:
      1. identical source_id (the same feature returned by two queries)
      2. same name at effectively the same spot (~11 m), which happens when a
         POI node sits inside a mapped building way. The richer record wins:
         a polygon (with real area) beats a bare point.
    """
    by_id: Dict[str, Record] = {}
    exact_dupes = 0
    for record in records:
        if record.source_id in by_id:
            exact_dupes += 1
            continue
        by_id[record.source_id] = record

    def richness(r: Record) -> tuple:
        return (
            0 if r.area is None else 1,
            0 if r.floors is None else 1,
            1 if r.address else 0,
            1 if r.geometry_type in ("way", "relation") else 0,
        )

    best: Dict[tuple, Record] = {}
    passthrough: List[Record] = []
    near_dupes = 0

    for record in by_id.values():
        if not record.name or record.latitude is None:
            passthrough.append(record)  # cannot safely compare — keep as-is
            continue
        key = (
            record.name.strip().lower(),
            round(record.latitude, 4),
            round(record.longitude, 4),
        )
        existing = best.get(key)
        if existing is None:
            best[key] = record
        else:
            near_dupes += 1
            if richness(record) > richness(existing):
                best[key] = record

    return list(best.values()) + passthrough, exact_dupes, near_dupes


# --------------------------------------------------------------------------
# Reporting
# --------------------------------------------------------------------------
def print_report(
    raw_total: int,
    normalised: List[Record],
    final: List[Record],
    exact_dupes: int,
    near_dupes: int,
    per_query: List[Tuple[str, str, int]],
) -> None:
    line = "=" * 74
    print()
    print(line)
    print("OSM FARIDABAD DRY RUN — REPORT")
    print(line)

    print("\nPER-QUERY RESULTS")
    for label, status, count in per_query:
        flag = "ok " if status == "ok" else "FAIL"
        print(f"  [{flag}] {label:<18} records={count:<6} {'' if status=='ok' else status}")

    print("\nTOTALS")
    print(f"  Total raw OSM records        {raw_total}")
    print(f"  Total normalized records     {len(normalised)}")
    print(f"  Duplicates removed (exact)   {exact_dupes}")
    print(f"  Duplicates removed (near)    {near_dupes}")
    print(f"  Total after deduplication    {len(final)}")

    print("\nCOUNT BY building_type")
    counts: Dict[str, int] = {}
    for r in final:
        counts[r.building_type] = counts.get(r.building_type, 0) + 1
    for key in sorted(counts, key=lambda k: -counts[k]):
        print(f"  {key:<14} {counts[key]:>5}")

    named = sum(1 for r in final if r.name)
    floors_known = sum(1 for r in final if r.floors is not None)
    area_known = sum(1 for r in final if r.area is not None)
    with_coords = sum(1 for r in final if r.latitude is not None and r.longitude is not None)
    with_address = sum(1 for r in final if r.address)

    print("\nDATA COMPLETENESS")
    print(f"  Named                        {named:>5}   /  unnamed {len(final)-named}")
    print(f"  Floors from OSM              {floors_known:>5}   /  estimated(unknown) {len(final)-floors_known}")
    print(f"  Area from real geometry      {area_known:>5}   /  estimated(unknown) {len(final)-area_known}")
    print(f"  With coordinates             {with_coords:>5}")
    print(f"  With usable name             {named:>5}")
    print(f"  With any address             {with_address:>5}")

    print("\nGEOMETRY TYPE")
    geo: Dict[str, int] = {}
    for r in final:
        geo[r.geometry_type] = geo.get(r.geometry_type, 0) + 1
    for key in ("node", "way", "relation"):
        print(f"  {key:<10} {geo.get(key, 0):>5}")

    print("\nFIRST 20 NORMALIZED RECORDS")
    header = f"  {'name':<34}{'type':<12}{'lat':>10}{'lon':>10}{'floors':>7}{'area m2':>10}  source_id"
    print(header)
    print("  " + "-" * (len(header) - 2))
    for r in final[:20]:
        name = (r.name or "(unnamed)")[:32]
        floors = "-" if r.floors is None else str(r.floors)
        area = "-" if r.area is None else f"{r.area:,.0f}"
        lat = "-" if r.latitude is None else f"{r.latitude:.5f}"
        lon = "-" if r.longitude is None else f"{r.longitude:.5f}"
        print(f"  {name:<34}{r.building_type:<12}{lat:>10}{lon:>10}{floors:>7}{area:>10}  {r.source_id}")
    print(line)


# --------------------------------------------------------------------------
# Main
# --------------------------------------------------------------------------
CSV_COLUMNS = [
    "name",
    "address",
    "building_type",
    "latitude",
    "longitude",
    "floors",
    "area",
    "source",
    "source_id",
    "source_licence",
    "geometry_type",
    "floors_estimated",
    "area_estimated",
    "type_rule",
    "query_label",
    "osm_tags",
]


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="READ-ONLY: fetch Faridabad buildings/POIs from OSM to CSV. Writes no database."
    )
    parser.add_argument("--out", default="data/osm_faridabad_dry_run.csv")
    parser.add_argument("--endpoint", default=OVERPASS_ENDPOINT)
    parser.add_argument("--timeout", type=int, default=120, help="Overpass server-side timeout (s).")
    parser.add_argument("--sleep", type=int, default=6, help="Pause between queries, to be polite.")
    parser.add_argument("--attempts", type=int, default=3)
    args = parser.parse_args(argv)

    queries = build_queries(args.timeout)

    print("OSM FARIDABAD DRY RUN (read-only — no database access)")
    print(f"  endpoint : {args.endpoint}")
    print(f"  district : area({FARIDABAD_DISTRICT_AREA})  [OSM relation 10398275]")
    print(f"  core bbox: {CORE_BBOX}")
    print(f"  licence  : {SOURCE_LICENCE} — © OpenStreetMap contributors")
    print(f"  queries  : {len(queries)}\n")

    raw_total = 0
    normalised: List[Record] = []
    per_query: List[Tuple[str, str, int]] = []
    failures = 0

    for index, query in enumerate(queries, start=1):
        print(f"[{index}/{len(queries)}] {query.label} — {query.note}")
        elements, status = run_query(query, args.endpoint, args.attempts)

        if elements is None:
            print(f"    FAILED: {status}")
            per_query.append((query.label, status, 0))
            failures += 1
        else:
            raw_total += len(elements)
            kept = 0
            for element in elements:
                record = normalise(element, query.label)
                if record is not None:
                    normalised.append(record)
                    kept += 1
            print(f"    {len(elements)} raw -> {kept} normalized")
            per_query.append((query.label, "ok", kept))

        if index < len(queries):
            time.sleep(args.sleep)

    if not normalised:
        print("\nNo records retrieved. Nothing written.")
        return 1

    final, exact_dupes, near_dupes = deduplicate(normalised)
    final.sort(key=lambda r: (r.building_type, r.name.lower() or "zzz"))

    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with out_path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=CSV_COLUMNS)
        writer.writeheader()
        for record in final:
            writer.writerow({k: v for k, v in asdict(record).items() if k in CSV_COLUMNS})

    print_report(raw_total, normalised, final, exact_dupes, near_dupes, per_query)
    print(f"\nCSV written: {out_path.resolve()}")
    print(f"Rows: {len(final)}")
    if failures:
        print(f"\nWARNING: {failures} query/queries failed — the CSV is INCOMPLETE.")
    print("\nNo database was contacted. This script performs no writes beyond the CSV.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
