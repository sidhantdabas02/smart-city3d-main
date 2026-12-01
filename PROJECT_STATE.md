# Smart City 3D — Project State

Reference baseline: 1 December 2026, enriched local deployment. The subsequent merge into `main` (2f8c718, as shown by GitHub) selected the local ML binaries and migration and flattened the repository structure. The checks below refer to the pre-merge local deployment, not an independently verified fresh checkout.

## 1. Scope

Faridabad-oriented 3D urban analytics prototype. Its purpose is to demonstrate building-level energy, traffic and air-quality monitoring, alerts, cross-domain analytics and short-horizon forecasting using geographically grounded buildings and simulated telemetry.

## 2. System design

- Frontend: React, TypeScript, Vite, Three.js, React Three Fiber, Drei and Zustand. Single dashboard with selection state, city overview, leaderboard, forecast panel, trends, alerts and anomalies. Charts use SVG components.
- Backend: Python, FastAPI, SQLAlchemy, Pydantic, Alembic and PostgreSQL 17. JWT/PyJWT and bcrypt implement backend authentication. ML uses scikit-learn, pandas, NumPy and joblib.
- Deployment: Docker Compose services `db` and `backend`; frontend is a separate npm process. API port 8000, Vite port 5173, local database port 5433. Verify exact package versions from the current manifests and lockfiles rather than assuming older documented pins remain valid.
- Analytics are served through APIs; the UI shares typed API definitions and a common analytics time range. Model binaries are supplied through a read-only bind mount during inference.

## 3. Backend interfaces

The existing documentation identifies the following API families; the running OpenAPI specification is authoritative for current request schemas and authorization.

| Area | Routes |
|---|---|
| Auth | `/auth/register`, `/auth/login`, `/auth/me`, `/auth/users` |
| CRUD | `/buildings`, `/energy-readings`, `/traffic-readings`, `/air-quality`, `/alerts`, `/predictions` |
| Overview | `/analytics/dashboard` |
| Analytics | `/analytics/energy/…`, `/analytics/traffic/…`, `/analytics/air-quality/…`, `/analytics/cross/traffic-vs-air-quality`, `/analytics/alerts/summary` |
| ML | `/ml/models`, `/ml/energy/forecast`, `/ml/traffic/predict`, `/ml/air-quality/predict`, `/ml/anomalies/energy` |

Swagger UI: http://localhost:8000/docs. Registration must not grant admin privileges; selected building mutations require authentication and deletion requires admin according to the prior documentation. Do not assume all endpoints are protected. The frontend is a monitoring interface, not a complete administrative console.

## 4. Database and provenance

| Table | Reference rows |
|---|---:|
| buildings | 491 |
| energy_readings | 353,520 |
| traffic_readings | 353,520 |
| air_quality_readings | 353,520 |
| alerts | 220 |

Prediction and user counts were not reverified for the enriched dataset. Hourly interval: 1 November 2026 09:00 inclusive to 1 December 2026 09:00 exclusive (491 × 720 per telemetry domain). Dashboard configuration must match this interval.

Building locations and available source dimensions originate from OpenStreetMap (© OpenStreetMap contributors). All telemetry is synthetic. Nine categories: clinic, commercial, education, government, hospital, industrial, other, residential, transport.

| Dimension | Original | Estimated | Missing after enrichment |
|---|---:|---:|---:|
| Footprint area | 136 | 355 | 0 |
| Floors | 23 | 468 | 0 |

Missing/invalid dimensions were filled with category-based assumptions. Existing valid values were preserved, verified against a pre-enrichment snapshot. Estimated floor defaults: clinic 1, commercial 3, education 4, government 3, hospital 4, industrial 2, residential 3, transport 2, default 3. Area estimates are category-dependent; hospital example 3,500 m². These are not surveyed dimensions.

`area_is_estimated` and `floors_are_estimated` are boolean provenance fields in the ORM, response schema and frontend types. Migration `bldg_est_flags_01` follows `03bde297c373` in the tested local chain. Its upgrade adds the two flags with false defaults; it does not perform the dimension enrichment. A false flag alone is not proof of independent source verification. Downgrade removes flags, not estimated values.

## 5. Dashboard and analytics

Building selection shows source/estimated dimension labels; the header identifies data as simulated. Intensity is derived using footprint area and simulated energy, not measured energy efficiency. All 491 buildings had computable intensity in the reference validation. The display includes energy/traffic/AQI trends, congestion distribution, cross-domain association, alert summaries and anomalies.

Reference snapshot: average energy 32.1 kW; average speed 37.5 km/h; mean AQI 338.01; total simulated vehicle counts 22,475,884; 51 open alerts. Congestion counts: low 180,672; medium 125,842; high 47,006. Mean AQI by congestion: 332.31, 334.57 and 369.13 respectively; correlation approximately 0.1651. This association reflects simulated data and is not a causal real-world finding.

## 6. Models and evaluation

| Artifact stem | Estimator | Target | MAE | RMSE | R² |
|---|---|---|---:|---:|---:|
| energy_forecaster | HistGradientBoostingRegressor | kW | 1.72 | 3.89 | 0.992 |
| traffic_predictor | HistGradientBoostingRegressor | vehicles/hour | 8.1619 | 14.3156 | 0.9473 |
| aqi_predictor | Ridge | AQI | 14.8727 | 18.6509 | 0.6449 |

AQI metadata in the reference training run recorded 33 features; training 239,117, validation 51,064 and test 51,555 rows (341,736 total). Skill against seasonal-naive 0.2926 and persistence 0.0416. These are synthetic-data held-out scores. Earlier documentation describes chronological splitting, lagged and rolling features and train-only preprocessing; consult current training code and metadata for exact feature lists and audit results. No calibrated confidence intervals are claimed. Recursive multi-step forecasts can accumulate errors.

The three `.joblib` files and matching `.json` metadata belong in `backend/ml_models/`. Reference binary sizes: AQI 5,358 bytes; energy 1,471,827 bytes; traffic 1,489,663 bytes. The energy interface was tested at 1/6/12/24 hours; six-hour validation covered nine building categories. The inference volume must remain read-only outside authorized training. Only deserialize trusted artifacts.

## 7. Validation and backups

Reference local results: 37/37 city import validation checks passed; frontend `npm run build` succeeded; migration head confirmed; both containers healthy; forecast checks passed. Validation covered counts, dimensions, provenance, analytics, alert summaries, anomaly output and six-hour forecasts. A private enriched PostgreSQL dump was restored into a temporary database; building/telemetry/alert and estimated-dimension counts matched, and archive extraction preserved the dump SHA-256. This was not a full field-by-field restore audit.

Recheck after merge:

```powershell
docker compose ps
docker compose exec backend alembic current
docker compose exec backend python -m scripts.validate_city_import
```

Run frontend build from `frontend`. The validation assumes the enriched reference database and its timestamps. Before starting from the flattened root, check configuration, bind mount paths and database volume identity. Do not delete the older folder or private backups until the new deployment has been verified.

## 8. Reproducibility and remaining work

- Verify the merged migration chain, model/metadata pairing, API functionality and frontend build.
- Establish a sanitized, distributable reference dataset or scripted import/enrichment flow; the private database dump is not included in Git. A fresh schema migration alone will not recreate the demonstration.
- Document and test a portable launcher and clean installation on another machine.
- Review tracked files and Git history for secrets; rotate any exposed credentials. Ignore rules do not remove already tracked files or history.
- Update supporting database design, roadmap and SRS after reviewing their current contents.
- Validate against real sensor data before operational use; review access controls, deployment hardening and monitoring before public hosting.

## 9. Documentation authority

This file records the tested local baseline and known limitations. Current code, dependency manifests, migration files, model metadata and live OpenAPI output are authoritative for implementation details. Older dataset figures and model scores are historical, not current reference values.
