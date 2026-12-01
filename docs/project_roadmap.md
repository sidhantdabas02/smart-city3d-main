# Smart City 3D — Development Roadmap

**Baseline:** 1 December 2026. Completion below refers to the tested enriched local implementation unless explicitly stated otherwise. The merged GitHub version still requires regression testing.

## Phase 1 — Foundation and database

- [x] Modular React/TypeScript frontend and FastAPI backend.
- [x] PostgreSQL, SQLAlchemy, Pydantic and Alembic integration.
- [x] Local Docker Compose deployment and REST API foundation.
- [x] Backend authentication interfaces; full production security audit remains pending.

## Phase 2 — Data integration and simulation

- [x] Import 491 Faridabad building locations from OpenStreetMap.
- [x] Organize nine building categories.
- [x] Generate 30 days of hourly simulated energy, traffic and AQI telemetry (1,060,560 observations in total).
- [x] Generate 220 alerts.
- [x] Fill missing building dimensions using category-based assumptions, preserving valid original values.
- [x] Add provenance flags and display estimated dimensions explicitly.

## Phase 3 — Visualization and analytics

- [x] Interactive 3D city view and building selection.
- [x] Energy, traffic and air-quality dashboards and trends.
- [x] Area-normalized energy intensity and building/category comparisons.
- [x] Congestion distribution, cross-domain analytics and alert summary.
- [x] Energy anomaly detection and simulation disclosure.

## Phase 4 — Machine learning

- [x] Train energy and traffic gradient-boosting regressors and AQI Ridge regressor.
- [x] Evaluate on held-out simulated observations and retain metadata.
- [x] Store three trained joblib artifacts for inference.
- [x] Verify six-hour forecasts across nine building categories and energy horizon options.
- [ ] Validate against independent real-world sensor data and assess uncertainty calibration.

## Phase 5 — Local verification and repository integration

- [x] Pass 37 local city import validation checks.
- [x] Complete frontend production build.
- [x] Verify healthy local containers and enriched migration head.
- [x] Create private backup and perform sample restore verification.
- [x] Resolve merge conflicts and publish merge to main (commit `2f8c718`).
- [ ] Recheck the merged source, model/metadata pairing, migration chain and frontend build.
- [ ] Confirm existing database volume and configuration paths after folder reorganization.

## Phase 6 — Reproducibility and documentation

- [x] Prepare updated README, project state and supporting documentation.
- [ ] Publish documentation updates.
- [ ] Provide a sanitized reference dataset or repeatable import and enrichment scripts.
- [ ] Adapt the local launcher to portable repository paths.
- [ ] Verify installation on a clean computer without the original database.
- [ ] Review tracked files and repository history for credentials and other private content.

## Phase 7 — Future enhancements

Potential work, not implemented or certified by the current baseline:

- Live IoT telemetry ingestion, streaming and monitoring.
- Independent real-world model evaluation and drift monitoring.
- Stronger authentication, access control, automated testing and CI/CD.
- Controlled cloud deployment with TLS, logging, monitoring and backup policies.
- Mobile access and operational recommendation workflows.

## Release acceptance

A reproducible demonstration release requires a clean installation, compatible model artifacts, documented database initialization, successful backend validation and frontend build, and a public-repository security review. Operational smart-city deployment requires additional real-world evidence and security hardening.

See [README](../README.md) and [project state](../PROJECT_STATE.md) for setup and the reference metrics.
