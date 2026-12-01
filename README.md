# Smart City 3D

A full-stack urban monitoring and analytics prototype for Faridabad, India, combining an interactive 3D dashboard, OpenStreetMap building locations, simulated sensor telemetry, REST APIs and machine-learning forecasting.

## Demonstration dataset

The local reference deployment validated on 1 December 2026 contains:

| Data | Count |
|---|---:|
| Buildings | 491 |
| Energy readings | 353,520 |
| Traffic readings | 353,520 |
| Air-quality readings | 353,520 |
| Total telemetry readings | 1,060,560 |
| Alerts | 220 |
| Open alerts | 51 |

The dataset covers 30 days, from 1 November 2026 09:00 to 1 December 2026 09:00 (exclusive end). Building categories are clinic, commercial, education, government, hospital, industrial, other, residential and transport.

**Data provenance:** building locations originate from OpenStreetMap; energy, traffic and air-quality readings are simulated, not live measurements. Missing footprint areas and floor counts are filled with category-based estimates. Of 491 buildings, 136 have original areas and 355 estimated areas; 23 have original floor counts and 468 estimated floor counts. Original does not imply independently surveyed or verified. Attribution: © OpenStreetMap contributors (https://www.openstreetmap.org/copyright).

## Features

- Interactive 3D city, building selection and energy-intensity colouring.
- City and building KPIs, trends, traffic congestion, AQI categories and cross-domain analytics.
- Energy intensity leaderboard using original or estimated footprint area.
- Alert summaries and statistical energy anomaly detection.
- Energy, traffic and AQI prediction APIs; energy forecast interface with 1, 6, 12 and 24-hour horizons.
- Backend building and sensor CRUD, JWT authentication and role-based protection on selected building operations.

## Technology and architecture

React / TypeScript / Vite / Three.js frontend → FastAPI REST API → PostgreSQL 17. SQLAlchemy and Alembic manage persistence and schema changes; scikit-learn and joblib support inference. Docker Compose runs the database and backend; the frontend runs separately using Vite.

```text
backend/         API, migrations, scripts and ML artifacts
frontend/        Interactive dashboard
docs/            Supporting documentation
docker-compose.yml
.env.example
PROJECT_STATE.md
```

## Local installation (Windows PowerShell)

Install Docker Desktop and Node.js with npm (use a version compatible with the frontend package requirements). Git is optional if downloading the repository ZIP.

Clone with Git or GitHub Desktop, or extract the repository archive. Open a terminal at the directory containing `docker-compose.yml`.

```powershell
Copy-Item .env.example .env
```

Run the copy command only on a fresh installation; do not overwrite existing credentials. Edit `.env` to configure a strong JWT secret and database credentials. Never publish actual environment files.

```powershell
docker compose up -d --build
docker compose ps
```

Wait for the database and backend to become healthy. Migrations are applied at backend startup. Interactive API documentation: http://localhost:8000/docs ; OpenAPI: http://localhost:8000/openapi.json.

In a second terminal at the repository root:

```powershell
cd frontend
npm ci
npm run dev
```

If there is no lockfile, use `npm install` instead. Open http://localhost:5173. The frontend API base URL defaults to http://localhost:8000; override with `VITE_API_BASE_URL` if needed.

### Populate data

A source checkout alone does not reproduce the populated reference database. For the exact 491-building demonstration, restore an authorized reference database backup or reproduce the city import, telemetry generation and enrichment procedure using the matching repository scripts. Private backups are deliberately excluded from source control. A portable, independently tested dataset bootstrap is not yet established.

The legacy `docker compose exec backend python -m scripts.seed_database` command is a synthetic demo seed, not a substitute for the enriched Faridabad dataset. Do not run destructive reset options against an existing database. Inspect script help and configure the dashboard date range to match any alternative dataset.

## Machine learning

Reference held-out evaluation on synthetic data:

| Model | Estimator | MAE | RMSE | R² |
|---|---|---:|---:|---:|
| Energy (kW) | Histogram gradient boosting | 1.72 | 3.89 | 0.992 |
| Traffic (vehicles/hour) | Histogram gradient boosting | 8.16 | 14.32 | 0.947 |
| AQI (index) | Ridge regression | 14.87 | 18.65 | 0.645 |

Training artifacts and JSON metadata belong in `backend/ml_models/`. The final merge selected the locally trained binaries; verify all three pairs exist in your checkout. Load only trusted joblib artifacts and use compatible dependency versions. Forecasts require sufficient historical data. The inference mount is read-only; retraining requires temporarily configuring a writable model mount, running `docker compose exec backend python -m scripts.train_models --model all`, then restoring read-only access and restarting the backend. Retrain only against the intended dataset.

These scores are not evidence of real-world accuracy; forecasts have no calibrated uncertainty guarantee.

## Verification and normal operation

```powershell
docker compose exec backend alembic current
docker compose exec backend python -m scripts.validate_city_import
```

The reference local deployment passed 37 checks and the frontend production build (`npm run build` in `frontend`). The city validation expects the reference dataset. The merged repository and new-machine installation have not yet been independently retested.

For normal restarts, start Docker Desktop, run `docker compose up -d` at the root, then `npm run dev` in `frontend`. Stop the frontend with Ctrl+C and run `docker compose stop` at the root. Do not use `docker compose down -v` unless intentionally deleting stored database data. When migrating from the former nested folder, verify environment settings and the existing volume before starting the new root configuration.

## Limitations and security

This is a demonstration prototype, not an operational municipal monitoring system. No live sensor integration, calibrated forecast confidence or real-world model validation is claimed. Some API reads and prediction operations are open; review authorization, secrets, network exposure and operational controls before public deployment. Keep database dumps and credentials private. See [PROJECT_STATE.md](PROJECT_STATE.md) for technical details.
