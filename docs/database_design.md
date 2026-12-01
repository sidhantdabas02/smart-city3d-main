# Smart City 3D — Database Design

**Reference baseline:** 1 December 2026, enriched local deployment. PostgreSQL 17, SQLAlchemy ORM and Alembic migrations. This document describes the logical design; current ORM definitions and migrations are authoritative for exact column names, constraints and indexes.

## 1. Buildings

Central infrastructure entity containing an identifier, name, category, geographical location, footprint area and floor count, together with available building metadata. Locations and available original dimensions originate from OpenStreetMap (© OpenStreetMap contributors).

| Dimension | Original | Estimated | Missing |
|---|---:|---:|---:|
| Footprint area (m²) | 136 | 355 | 0 |
| Floors | 23 | 468 | 0 |

Two boolean fields, `area_is_estimated` and `floors_are_estimated`, record dimension provenance. All 491 buildings have positive dimensions in the reference dataset. Estimates are category-based assumptions, not surveyed measurements. Nine categories: clinic, commercial, education, government, hospital, industrial, other, residential and transport.

## 2. Energy readings

Building-associated timestamped simulated energy observations support consumption trends, peak demand, forecasts and area-normalized power intensity (W/m²). Power in kW must not be confused with energy in kWh. The reference dataset contains 353,520 observations.

## 3. Traffic readings

Timestamped simulated vehicle counts, speeds and congestion observations support traffic trends, category-level aggregation and forecasts. Reference count: 353,520.

## 4. Air quality readings

Timestamped simulated AQI and pollutant observations support environmental analytics and predictions. Reference count: 353,520. These are not official monitoring measurements.

## 5. Alerts

Stores system events and their severity, descriptions and resolution state, with infrastructure associations where applicable. Reference count: 220, including 51 open alerts.

## 6. Predictions and users

The existing backend includes prediction and authentication interfaces. Forecasting uses trained model artifacts outside PostgreSQL. Prediction and user table counts were not reverified; consult the ORM for actual persisted fields. Forecast confidence must not be interpreted as a calibrated probability without separate validation.

## 7. Logical relationships

```mermaid
erDiagram
    BUILDING ||--o{ ENERGY_READING : associated_with
    BUILDING ||--o{ TRAFFIC_READING : associated_with
    BUILDING ||--o{ AIR_QUALITY_READING : associated_with
    BUILDING |o--o{ ALERT : associated_with
```

The diagram represents analytical associations, not a verified physical foreign-key specification.

## 8. Reference dataset

| Entity | Rows |
|---|---:|
| Buildings | 491 |
| Energy readings | 353,520 |
| Traffic readings | 353,520 |
| Air quality readings | 353,520 |
| Total telemetry | 1,060,560 |
| Alerts | 220 |

Hourly coverage: 1 November 2026 09:00 inclusive through 1 December 2026 09:00 exclusive (720 hours per building per domain). Maintain matching analytics date ranges. Preserve existing valid OSM dimensions when filling missing values.

## 9. Migrations and integrity

The tested migration `bldg_est_flags_01` follows `03bde297c373` and adds the two provenance flags with false defaults. It does not generate estimates or populate telemetry. Downgrading removes flags, not estimated dimensions. Validate positive dimensions, timestamp coverage, source flags, record counts and analytical consistency. Exact physical constraints must be checked against the merged migration chain.

## 10. Backup and security

The private enriched dump was restored to a temporary database and reference counts matched. Archive extraction also preserved the dump SHA-256. This does not establish full row-by-row equivalence. Keep credentials and private dumps outside Git; review already tracked files independently of ignore rules. A sanitized dataset or reproducible import/enrichment process is still required for a fresh checkout to reproduce this snapshot.

See [PROJECT_STATE.md](../PROJECT_STATE.md) for evaluation metrics and validation details. Post-merge deployment remains unverified.
