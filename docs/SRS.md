# Smart City 3D — Software Requirements Specification

**Reference baseline:** 1 December 2026. Requirements describe the academic demonstration scope; implementation evidence refers to the enriched local deployment before the GitHub merge.

## 1. Introduction

### 1.1 Purpose and scope

Provide an interactive urban analytics prototype for Faridabad that combines a geographically grounded 3D building visualization, historical simulated telemetry, alerts and machine-learning forecasts. The application demonstrates how city infrastructure information can be explored through a unified interface.

### 1.2 Problem statement

Urban infrastructure generates heterogeneous energy, mobility and environmental information. A common visualization and analytical interface can help users explore usage patterns, compare infrastructure and identify unusual conditions. The prototype demonstrates these workflows without claiming live sensor integration or authoritative operational predictions.

## 2. Objectives

Support building-level exploration, historical analysis, cross-domain comparison, short-horizon forecasting and anomaly detection. Preserve and communicate data provenance. Provide a maintainable REST-backed application and repeatable local demonstration.

## 3. Intended users

| User | Intended workflow |
|---|---|
| City administrator | Review infrastructure, aggregate metrics and alerts |
| Data analyst | Explore time series, category comparisons and forecasts |
| System operator | Inspect alert states and application health |
| Academic evaluator | Demonstrate functionality and assess limitations |

These are conceptual user roles, not a guarantee that every role has a dedicated authenticated frontend workflow.

## 4. Functional requirements

| ID | Requirement | Reference status |
|---|---|---|
| FR-01 | Render an interactive 3D view of imported building locations and support individual selection. | Demonstrated |
| FR-02 | Present building category, dimensions and provenance labels. | Demonstrated |
| FR-03 | Store and retrieve historical energy, traffic and AQI telemetry. | Demonstrated |
| FR-04 | Display energy trends, peaks and footprint-normalized power intensity. | Demonstrated |
| FR-05 | Display traffic counts, speed and congestion trends. | Demonstrated |
| FR-06 | Display AQI and available pollution readings. | Demonstrated |
| FR-07 | Provide category comparisons and traffic/AQI association analysis. | Demonstrated |
| FR-08 | Present alert summaries and energy anomalies. | Demonstrated |
| FR-09 | Serve energy, traffic and AQI forecasts using trained artifacts. | Demonstrated |
| FR-10 | Identify telemetry as simulated and distinguish source dimensions from estimates. | Demonstrated |
| FR-11 | Expose REST interfaces and API documentation. | Existing backend; merged interfaces to reverify |
| FR-12 | Provide controlled local setup and database backup/restore procedures. | Existing deployment verified; clean installation pending |
| FR-13 | Deliver validated operational optimization recommendations. | Future scope |

## 5. Data requirements

The reference demonstration contains 491 OSM buildings in nine categories, with 353,520 simulated observations in each of the three telemetry domains and 220 alerts. The hourly window spans 30 days from 1 November 2026 at 09:00. All buildings have positive footprint and floor values: 355 areas and 468 floor counts are estimated. Original valid values must be preserved. Estimated dimensions must not be represented as surveyed facts. Attribute OpenStreetMap contributors and observe applicable data licensing obligations.

## 6. External interfaces and architecture

The React/TypeScript/Vite interface with Three.js communicates with FastAPI REST endpoints. SQLAlchemy and Alembic manage PostgreSQL; scikit-learn model artifacts support inference. Docker Compose runs the database and backend locally, with the frontend served separately. The live OpenAPI specification is authoritative for endpoint schemas and access requirements. Environment-specific credentials must not be committed.

## 7. Non-functional requirements

| Area | Requirement / acceptance approach |
|---|---|
| Performance | Handle the reference dataset and provide usable dashboard interactions; formal latency targets and load tests remain undefined. |
| Reliability | Healthy containers, successful migration and validation checks; restore reference counts from backups. |
| Security | Protect credentials, enforce applicable authorization and review dependencies and Git history before public deployment. |
| Maintainability | Modular source, typed interfaces, migration history, model metadata and updated documentation. |
| Reproducibility | Document dependencies, initialization and data preparation; independently test a fresh checkout. |
| Transparency | Disclose simulated telemetry, dimension assumptions and model evaluation limitations. |
| Scalability | Assess larger datasets separately; no production-scale capacity is claimed. |

## 8. Acceptance and validation

The reference local deployment passed 37 city-import checks, completed a frontend build, produced forecasts and restored a private backup with matching reference counts. These results support the local demonstration only. Repeat validation after the merge and verify a clean installation before declaring a reproducible release. Forecast scores are measured on synthetic data and are not evidence of real-world predictive accuracy.

## 9. Constraints and future scope

No live sensor feed, independently calibrated forecast confidence, production security certification or cloud availability guarantee is asserted. Future work may include IoT integration, streaming, real-world validation, access-control hardening, automated deployment and mobile interfaces. Keep operational recommendations separate from demonstrated analytical output.

See [database design](database_design.md), [roadmap](project_roadmap.md) and [project state](../PROJECT_STATE.md) for implementation detail.
