# Faridabad OSM — Pre-Import Curation Report

Curation only. No database was contacted, no migration was run, no API or
frontend code was touched. The dry-run CSV was opened read-only.

Data © OpenStreetMap contributors, ODbL.

## Source

- Input: `data/osm_faridabad_dry_run.csv`
- Input SHA-256: `8c33da47960a09524162068b13b54add35056403bc51a73176be0e4ff5c1b740`
- Raw records in: **586**

## Headline numbers

| Stage | Records |
| --- | ---: |
| Raw dry-run records | 586 |
| Excluded — land-use zones | 92 |
| Excluded — missing coordinates | 0 |
| Duplicates removed | 3 |
| **Final curated** | **491** |
| Total excluded rows | 95 |

## Count by building_type

| building_type | curated | was in dry run |
| --- | ---: | ---: |
| hospital | 116 | 235 |
| clinic | 121 | 0 |
| education | 120 | 120 |
| government | 18 | 18 |
| industrial | 27 | 94 |
| commercial | 21 | 38 |
| residential | 25 | 25 |
| transport | 8 | 0 |
| other | 35 | 56 |
| **total** | **491** | **586** |

## Completeness of the curated set

| Field | Present | Unknown |
| --- | ---: | ---: |
| Real OSM name | 446 | 45 (transparent `Unnamed Building #<osm_id>`) |
| Floors (`building:levels`) | 23 | 468 (left NULL, never invented) |
| Building footprint area | 136 | 355 |
| Site/campus polygon area (not a footprint) | 112 | — |
| Coordinates | 491 | 0 |
| Address | 256 | 235 |

`area` holds **building footprint area only**. Campus and site outlines are
kept separately in `site_area_m2` with `area_kind=site_polygon`, so the two
semantics can never be averaged together again. Land-use polygon area appears
in neither column — those records are gone.

| area_kind | records |
| --- | ---: |
| none | 243 |
| building_footprint | 136 |
| site_polygon | 112 |

## A — Land-use zones excluded

**Rule.** A record is a land-use zone when `landuse` is one of
`industrial` / `commercial` / `retail` **and the record carries no `building`
tag of its own**. The decision is made on tags, never on the area value —
area is the symptom, not the test.

Excluded on this rule: **92**

| landuse | excluded |
| --- | ---: |
| industrial | 67 |
| commercial | 25 |

Their polygon areas ran from 235 m2 to **2,948,994 m2** — the largest being the ~2.9 km2 Sector 24
industrial zone. None of these are buildings.

Largest 10 excluded zones:

| area m2 | name | source_id | landuse |
| ---: | --- | --- | --- |
| 2,948,994 | Sector 24 | `way/172544803` | industrial |
| 2,064,706 | Sector 25 | `way/172532169` | industrial |
| 1,913,057 | _(unnamed)_ | `way/143605499` | industrial |
| 1,722,497 | Sector 59 | `way/172511908` | industrial |
| 1,297,830 | Sector 32 | `way/188594023` | industrial |
| 1,030,764 | _(unnamed)_ | `way/1164730850` | industrial |
| 1,025,748 | Sector 6 | `way/172497990` | industrial |
| 761,826 | _(unnamed)_ | `way/1164730851` | industrial |
| 585,884 | Pali Stone Crusher Zone II | `way/81511974` | industrial |
| 564,850 | _(unnamed)_ | `way/1164730849` | industrial |

**Counter-rule — what was NOT excluded.** Three records carry `landuse=industrial`
*and* a `building` tag. Those are real footprints that happen to sit inside a
zoned area, so they were kept and classified as `industrial`:

- `way/143856295` Anil Rubber — `building=industrial`, 2188.4 m2 footprint
- `way/157387104` Husaka Refractoris — `building=yes`, 237.0 m2 footprint
- `way/157393250` Krishna Fabricators — `building=industrial`, 1030.7 m2 footprint

## B — Classification

Ordered rules, first match wins. `amenity` outranks `building` because
`amenity` states what a place *is* while `building` only describes the
structure. Every curated row records the exact rule that fired in `type_rule`.

| Rule | Test | Result | Fired |
| --- | --- | --- | ---: |
| B1 | `amenity=hospital` | hospital | 113 |
| B2 | `healthcare=hospital` | hospital | 0 |
| B3 | `amenity=clinic` | clinic | 110 |
| B4 | `amenity=doctors` | clinic | 11 |
| B5 | `healthcare=clinic|doctor` | clinic | 0 |
| B6 | `building=hospital` | hospital | 3 |
| B7 | `building=clinic` | clinic | 0 |
| B8 | `amenity=school|college|university|kindergarten` | education | 108 |
| B9 | `building=school|college|university|kindergarten` | education | 11 |
| B10 | `office=educational_institution` | education | 1 |
| B11 | `office=government` | government | 11 |
| B12 | `amenity=townhall|police|fire_station|courthouse|prison` | government | 7 |
| B13 | `building=government|civic|public` | government | 0 |
| B14 | `building=transportation|train_station` | transport | 8 |
| B15 | `railway=station` / `public_transport=station` / `amenity=bus_station|ferry_terminal` | transport | 0 |
| B16 | `building=industrial|warehouse|factory` | industrial | 26 |
| B17 | `man_made=works` | industrial | 0 |
| B18 | `landuse=industrial` + `building` | industrial | 1 |
| B19 | `building=commercial|retail|office|supermarket|mall|kiosk|cafe|restaurant|hotel` | commercial | 8 |
| B20 | `shop=*` | commercial | 6 |
| B21 | `amenity=restaurant|cafe|fast_food|bar|pub|bank|marketplace|cinema|theatre|events_venue|fuel` | commercial | 6 |
| B22 | `tourism=hotel|motel|guest_house|hostel` | commercial | 1 |
| B23 | `landuse=commercial|retail` + `building` | commercial | 0 |
| B24 | `building=residential|apartments|house|detached|dormitory|terrace|bungalow` | residential | 25 |
| B25 | no rule matched | other | 35 |

### The three classification bugs this fixes

1. **Clinics were called hospitals.** The dry run collapsed
   `amenity=hospital|clinic|doctors` into a single `hospital` bucket, giving a
   false count of 235. Splitting them by explicit tag gives the real figures
   below — a clinic is now a `clinic`.

| Source tag | Curated type | Records |
| --- | --- | ---: |
| `amenity=hospital` | hospital | 113 |
| `amenity=clinic` | clinic | 110 |
| `amenity=doctors` | clinic | 11 |
| `building=hospital` | hospital | 3 |

2. **`building=hospital` fell through to `other`.** The dry-run classifier had
   no `building=hospital` branch at all, so real hospitals were binned as
   unclassified. Rule B6 now catches them:

- `way/895301163` CHAWALA HOSPITAL — was `other`, now `hospital`
- `way/895298001` RAJ MRI CENTRE — was `other`, now `hospital`
- `way/352511601` SIROHI HOSPITAL — was `other`, now `hospital`

3. **Commercial and civic POIs sat in `other`.** Restaurants, cafes, hotels,
   theatres and shops carry unambiguous tags and are now `commercial`
   (rules B17–B21).

### All reclassifications: 141

Counted over the 491 surviving records, so these reconcile with the table above.

| from | to | records |
| --- | --- | ---: |
| hospital | clinic | 121 |
| other | commercial | 8 |
| other | transport | 8 |
| other | hospital | 3 |
| other | education | 1 |

## C — Naming

No name was invented. Two sources only:

- `osm_name` — the OSM `name` tag, used verbatim: **446** records.
- `fallback_osm_id` — `Unnamed Building #<osm_id>`: **45** records.

The fallback states plainly that OSM holds no name and carries the osm_id, so
it is unique, traceable and implies nothing. The sector-label option
(`Industrial Zone - Sector 24`) turned out to be moot: every record that could
have supported such a label was a land-use zone removed by rule A. The unnamed
records that remain are schools, police stations and clinics with no `addr:*`,
`ref` or sector tag to derive anything from — so a deterministic id label is the
only honest option.

| Unnamed by type | records |
| --- | ---: |
| education | 33 |
| government | 9 |
| hospital | 2 |
| clinic | 1 |

## D — Area

`area` is populated **only** when OSM tags the measured polygon as a building.
Everything else is flagged, not filled:

- `building_footprint` — polygon has a `building` tag. Usable as a footprint.
- `site_polygon` — a hospital campus or school grounds outline with no
  `building` tag. Real, measured, but **not** a footprint. Stored in
  `site_area_m2`, left out of `area`.
- `none` — an OSM node. A point has no polygon, so area is unknown.

This is the fix for the audit's core complaint. Previously a 242,296 m2 hospital
campus and a 169 m2 clinic footprint sat in the same column and would have
extruded into the same 3D geometry pipeline.

Largest site polygons now kept out of `area`:

| site_area_m2 | name | type | source_id |
| ---: | --- | --- | --- |
| 242,296 | Amrita Hospital | hospital | `way/1256881801` |
| 187,196 | National Institute of Financial Management | education | `way/172671478` |
| 154,193 | Regional Centre for Biotechnology | education | `way/1164818058` |
| 136,581 | Manav Rachna | education | `way/172659426` |
| 80,329 | Young Man's Christian Association Institute of Engineering | education | `way/143865404` |
| 75,608 | Unnamed Building #802289914 | education | `way/802289914` |
| 67,297 | Lingaya's University, Faridabad | education | `way/210057206` |
| 60,617 | Aravali International School | education | `way/172659424` |

Footprint areas actually retained: n=136, min 34 m2, median 1,398 m2, max 43,316 m2 — a plausible range
for real buildings.

## E — Floors

- From OSM `building:levels`: **23**
- Unknown, left empty: **468**

Nothing was estimated, defaulted or back-filled. How unknown floors should be
handled for 3D extrusion is a separate decision and is deliberately not made
here.

## F — Duplicates

**Rule.** Same normalised name, then a geometric test — never a name-only match:

- If **both** records have their own building footprint, they are distinct
  buildings unless their footprint discs overlap
  (`distance <= sqrt(a1/pi) + sqrt(a2/pi)`). This is what separates two adjacent
  factory sheds from one building traced twice.
- Otherwise they merge when the distance falls inside the larger polygon's own
  radius, or within 50 m when neither has a polygon.

The survivor is the richer record, in this order: has a `building` tag, has a
footprint, has floors, has an address, is a polygon, **larger footprint**, then
tag count. Footprint size deliberately outranks tag count — for a 3D dashboard
the better-traced polygon matters more than one extra attribute, and the loser's
tags survive in the excluded CSV either way. The loser's id is preserved in
`merged_with`, so no id is silently dropped.

Duplicate-name groups investigated: **10**  
True duplicates removed: **3**

The audit counted 11 duplicate-name groups; 10 are examined here. The missing
one is **HUDA Market**, whose two records were 7.7 km apart: one was a
`landuse=commercial` zone already removed by rule A, leaving a single record and
no group. It needed no duplicate decision.

- **Dee Ess Buhin** — 2 records
  - kept both `way/157393038` and `way/157393039` — distinct_footprints(distance=43m > combined_radius=42m)

- **Delhi Public School** — 2 records
  - kept both `way/143735238` and `way/1257803138` — distinct_locations(distance=4833m > 117m)

- **Dr. Alokik Gupta** — 2 records
  - REMOVED `node/14048290236`, kept `node/14048290237` — duplicate_same_feature(distance=36m <= 50m)

- **Esi Hospital** — 2 records
  - kept both `way/143898693` and `way/172586584` — distinct_locations(distance=4821m > 105m)

- **K R Rubberite Ltd** — 2 records
  - kept both `way/137191764` and `way/143873990` — distinct_footprints(distance=173m > combined_radius=68m)

- **Omaxe Heights** — 2 records
  - kept both `way/352556823` and `relation/5260657` — distinct_locations(distance=89m > 54m)

- **SIROHI HOSPITAL** — 2 records
  - REMOVED `way/895298000`, kept `way/352511601` — duplicate_footprint(distance=11m <= combined_radius=12m)

- **St. Peters School** — 2 records
  - kept both `node/3841328720` and `way/560542424` — distinct_locations(distance=4231m > 50m)

- **VG Industries International Pvt. Ltd.** — 3 records
  - kept both `way/144144737` and `way/170315685` — distinct_footprints(distance=1641m > combined_radius=94m)
  - kept both `way/144144737` and `way/170316005` — distinct_footprints(distance=1080m > combined_radius=76m)
  - kept both `way/170315685` and `way/170316005` — distinct_footprints(distance=568m > combined_radius=85m)

- **Womens Polytechnic College** — 2 records
  - REMOVED `way/172498344`, kept `relation/1944902` — duplicate_same_feature(distance=91m <= 121m)

Every group with a multi-kilometre separation is a genuine branch — two Delhi
Public Schools 4.8 km apart, two ESI Hospitals 4.8 km apart, three VG
Industries plots. None were touched.

## G — Auditability

Every curated row keeps `osm_id`, `osm_type`, `source_id`, the complete original
`osm_tags` JSON, the originating `query_label`, the `type_rule` that set its
type, `name_source`, `floors_source`, `area_kind` and a `curation_reason`. Any
value can be walked back to the OSM object it came from.

## Remaining questionable records

Flagged rather than silently fixed, because fixing them would mean guessing
beyond the tags:

**1. Names that suggest a type the tags do not support.** These are `building=yes`
with nothing else, so they classify as `other`. Reclassifying them would mean
trusting the name string over the tags:

- `way/351078619` **Capital Child Hospital** — tags: `{"building": "yes", "building:levels": "4", "name": "Capital Child Hospital"}`
- `way/352198779` **Institute of Hotel Management, Faridabad** — tags: `{"addr:street": "Badkhal Road", "building": "yes", "name": "Institute of Hotel Management, Faridabad"}`
- `way/350761544` **RK public School** — tags: `{"building": "yes", "building:levels": "6", "name": "RK public School"}`

**2. Metro station buildings — RESOLVED.** The 8 `building=transportation`
Delhi Metro station footprints now classify as `transport` (rule B14) rather than
`other`. An earlier draft of this report said there were nine; the correct count
is 8, in both the dry run and the curated set.

**3. `building=hospital` + `amenity=clinic` conflict.** One record disagrees
with itself:

- `way/570846274` CHC, Kherikalan — resolved to `clinic` by rule `B3:amenity=clinic`

A Community Health Centre is a clinic, so `amenity` was allowed to win over
`building`. Flip rules B3 and B6 if the opposite reading is preferred.

**4. Named POIs lost with their land-use zone.** Six excluded zone polygons
carried an `amenity` tag, and one (`Hilltop Greens`, an events venue with a
phone and website) is a genuine business. Its OSM geometry is still a
`landuse=commercial` zone, not a building, so rule A removed it. If these are
wanted, they should be re-fetched as POI nodes rather than smuggled back in as
zone polygons:

- `way/1164896487` Hilltop Greens — `amenity=events_venue`, `landuse=commercial`, 9,182 m2
- `way/144272804` _(unnamed)_ — `amenity=marketplace`, `landuse=commercial`, 17,204 m2
- `way/1165074749` _(unnamed)_ — `amenity=events_venue`, `landuse=commercial`, 7,261 m2
- `way/981300185` _(unnamed)_ — `amenity=parcel`, `landuse=industrial`, 227,832 m2
- `way/1164727869` _(unnamed)_ — `amenity=marketplace`, `landuse=industrial`, 93,172 m2
- `way/1164730844` _(unnamed)_ — `amenity=marketplace`, `landuse=industrial`, 93,639 m2

**5. Records with no footprint area: 355 of 491.** 243 are OSM
nodes, which have no polygon at all; 112 are site/campus polygons whose area
is real but is not a footprint. Both are flagged via `area_kind`, never invented.

## Validation

Run `python -m scripts.validate_curated_osm` for the machine-checked version of:
no land-use zone survives, no clinic is labelled hospital, `building=hospital`
is a hospital, osm_ids are unique, every record has coordinates, `area` is never
a zone area, and the dry-run CSV is byte-identical.

## Not done in this phase

No database write, no migration, no model change, no API change, no frontend
change, no edit to `seed_database.py`, no edit to the dry-run CSV. Import awaits
approval.
