"""Train and evaluate the Smart City ML models against live PostgreSQL.

Training is a development / operations task, deliberately NOT exposed as an
API endpoint: it is slow, it reads the whole history, and it overwrites
artifacts that every subsequent inference request depends on.

Run from the backend/ directory:

    python -m scripts.train_models --model all
    python -m scripts.train_models --model energy
    python -m scripts.train_models --model all --audit
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Dict, Optional, Sequence

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import numpy as np
import pandas as pd

from app.database import SessionLocal
from app.ml.aqi_predictor import AqiPredictor
from app.ml.config import LAGS, MODEL_DIR, RANDOM_SEED
from app.ml.energy_forecaster import EnergyForecaster
from app.ml.evaluation import chronological_split
from app.ml.features import lag_feature_columns
from app.ml.traffic_predictor import TrafficPredictor

FORECASTERS = {
    "energy": EnergyForecaster,
    "traffic": TrafficPredictor,
    "aqi": AqiPredictor,
}


def _fmt(metrics: Optional[Dict]) -> str:
    if not metrics:
        return "n/a"
    return (
        f"MAE={metrics['mae']:>10.4f}  RMSE={metrics['rmse']:>10.4f}  "
        f"R2={metrics['r2']:>8.4f}  nMAE={metrics['n_mae_pct']:>6.2f}%  n={metrics['n']}"
    )


def print_report(meta: Dict) -> None:
    print()
    print("=" * 78)
    print(f"MODEL      {meta['model_name']} ({meta['version_tag']})")
    print(f"TARGET     {meta['target']}  [{meta['unit']}]")
    print(f"SELECTED   {meta['selected_estimator']}  ({meta['estimator_class']})")
    print(f"FEATURES   {meta['n_features']}")
    print(
        f"ROWS       total={meta['rows_total']}  train={meta['rows_train']}  "
        f"val={meta['rows_validation']}  test={meta['rows_test']}"
    )
    split = meta["split"]
    print(f"SPLIT      {split['strategy']}: train<= {split['train_end']}  test {split['test_start']} .. {split['test_end']}")
    print("-" * 78)
    print("BASELINES (test window)")
    print(f"  persistence   (y[t-1])   {_fmt(meta['baselines']['persistence_lag1'])}")
    print(f"  seasonal naive(y[t-24])  {_fmt(meta['baselines']['seasonal_naive_lag24'])}")
    print("MODELS")
    for name, m in meta["metrics"].items():
        marker = " <= selected" if name == meta["selected_estimator"] else ""
        print(f"  {name:<24} val   {_fmt(m['validation'])}")
        print(f"  {'':<24} test  {_fmt(m['test'])}{marker}")
    print("-" * 78)
    print(f"SKILL vs seasonal naive : {meta['skill_vs_seasonal_naive']}")
    print(f"SKILL vs persistence    : {meta['skill_vs_persistence']}")
    print("=" * 78)


def leakage_audit(session) -> None:
    """Mechanical checks that the feature matrix cannot see the future."""
    print()
    print("#" * 78)
    print("DATA LEAKAGE AUDIT")
    print("#" * 78)

    for key, cls in FORECASTERS.items():
        fc = cls()
        raw = fc.load_training_frame(session)
        df, feature_columns = fc.build_features(raw)
        df = df.dropna(subset=lag_feature_columns(fc.target_col, LAGS) + [fc.target_col])
        train, val, test = chronological_split(df)

        problems = []

        # 1. Target must not appear among the features.
        if fc.target_col in feature_columns:
            problems.append(f"target '{fc.target_col}' present in feature list")

        # 2. No same-timestamp derivative of the target sneaking in. Every
        #    feature referencing the target must be a lag/rolling of it.
        for col in feature_columns:
            if col.startswith(fc.target_col) and not (
                "_lag_" in col or "_rollmean_" in col or "_rollstd_" in col
            ):
                problems.append(f"suspicious target-derived feature '{col}'")

        # 3. Chronology: train strictly before val strictly before test.
        if not val.empty and train["timestamp"].max() >= val["timestamp"].min():
            problems.append("train overlaps validation in time")
        if not test.empty and not val.empty and val["timestamp"].max() >= test["timestamp"].min():
            problems.append("validation overlaps test in time")

        # 4. Lag correctness: lag_1 must equal the previous row's target value
        #    within each building. Verified directly against the data.
        check = df.sort_values(["building_id", "timestamp"]).copy()
        expected_lag1 = check.groupby("building_id", observed=True)[fc.target_col].shift(1)
        lag1 = check[f"{fc.target_col}_lag_1"]
        both = expected_lag1.notna() & lag1.notna()
        if both.any() and not np.allclose(lag1[both], expected_lag1[both]):
            problems.append("lag_1 does not match the previous observation")

        # 5. Rolling features must not include the current value: a rolling
        #    mean computed over the shifted series can never equal the current
        #    value across a whole constant-free column.
        roll_col = f"{fc.target_col}_rollmean_3"
        if roll_col in check.columns:
            identical = np.isclose(check[roll_col], check[fc.target_col]).mean()
            if identical > 0.05:
                problems.append(f"{roll_col} suspiciously tracks the current value")

        # 6. Any contemporaneous non-lagged sensor column left in the matrix?
        raw_sensor_cols = {"pm2_5", "pm10", "co2_level", "vehicle_count", "average_speed",
                           "voltage", "power_factor", "aqi", "energy_consumption"}
        contemporaneous = [c for c in feature_columns if c in raw_sensor_cols]
        if contemporaneous:
            problems.append(f"contemporaneous sensor features present: {contemporaneous}")

        status = "PASS" if not problems else "FAIL"
        print(f"\n[{status}] {fc.model_name}")
        print(f"   features={len(feature_columns)}  rows={len(df)}")
        print(f"   train_end={train['timestamp'].max()}  test_start={test['timestamp'].min()}")
        if problems:
            for p in problems:
                print(f"   !! {p}")
        else:
            print("   no target leakage, no future information, chronological split verified")


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Train Smart City ML models.")
    parser.add_argument(
        "--model",
        choices=list(FORECASTERS.keys()) + ["all"],
        default="all",
        help="Which model to train (default: all).",
    )
    parser.add_argument("--audit", action="store_true", help="Run the data-leakage audit too.")
    args = parser.parse_args(argv)

    np.random.seed(RANDOM_SEED)
    targets = list(FORECASTERS) if args.model == "all" else [args.model]

    session = SessionLocal()
    try:
        print(f"Artifacts -> {MODEL_DIR}")
        print(f"Random seed: {RANDOM_SEED}")
        for key in targets:
            forecaster = FORECASTERS[key]()
            print(f"\nTraining {forecaster.model_name} ...")
            metadata = forecaster.train(session)
            print_report(metadata)

        if args.audit:
            leakage_audit(session)
        return 0
    finally:
        session.close()


if __name__ == "__main__":
    raise SystemExit(main())
