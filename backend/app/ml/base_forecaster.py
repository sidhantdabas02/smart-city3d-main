"""Shared training / evaluation / inference machinery for the forecasters.

Energy, traffic and AQI are the same shape of problem: an hourly panel of
readings per building, forecast one step ahead from past values plus calendar
context. So the pipeline lives here once, and each concrete model supplies only
what actually differs — which table to read, which column is the target, and
which extra columns are worth lagging.

This mirrors how BaseService and create_crud_router are used elsewhere in the
project: one implementation, thin per-entity subclasses.
"""
from __future__ import annotations

from datetime import timedelta
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.impute import SimpleImputer
from sklearn.linear_model import Ridge
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler
from sqlalchemy.orm import Session

from .config import (
    LAGS,
    MODEL_VERSION,
    RANDOM_SEED,
    ROLLING_WINDOWS,
    TRAIN_FRACTION,
    VALIDATION_FRACTION,
    version_tag,
)
from .evaluation import (
    Metrics,
    chronological_split,
    compute_metrics,
    persistence_metrics,
    seasonal_naive_metrics,
    skill_score,
)
from .features import (
    building_feature_columns,
    create_building_features,
    create_lag_features,
    create_rolling_features,
    create_time_features,
    lag_feature_columns,
    rolling_feature_columns,
    time_feature_columns,
)
from .registry import Artifact, load_artifact, save_artifact


class TimeSeriesForecaster:
    """Base class. Subclasses set the class attributes and the loaders."""

    model_name: str = ""
    target_col: str = ""
    # Additional columns worth lagging (never used at time T itself).
    extra_lag_cols: Tuple[str, ...] = ()
    extra_lags: Tuple[int, ...] = (1, 24)
    unit: str = ""

    # ---- subclass hooks ----------------------------------------------------
    def load_training_frame(self, session: Session) -> pd.DataFrame:
        raise NotImplementedError

    def load_inference_frame(self, session: Session, building_id: int, before) -> pd.DataFrame:
        raise NotImplementedError

    def fit_extras(self, train_df: pd.DataFrame) -> Dict[str, Any]:
        """Optional per-model artifacts derived from TRAINING data only."""
        return {}

    def postprocess(self, value: float) -> float:
        return float(value)

    # ---- shared pipeline ---------------------------------------------------
    def build_features(self, df: pd.DataFrame) -> Tuple[pd.DataFrame, List[str]]:
        df = create_time_features(df)
        df = create_lag_features(df, self.target_col, LAGS)
        df = create_rolling_features(df, self.target_col, ROLLING_WINDOWS)

        extra_cols: List[str] = []
        for col in self.extra_lag_cols:
            if col not in df.columns:
                continue
            df = create_lag_features(df, col, self.extra_lags)
            extra_cols.extend(lag_feature_columns(col, self.extra_lags))

        df = create_building_features(df)

        feature_columns = (
            time_feature_columns()
            + lag_feature_columns(self.target_col, LAGS)
            + rolling_feature_columns(self.target_col, ROLLING_WINDOWS)
            + extra_cols
            + building_feature_columns()
        )
        return df, feature_columns

    def _prepare(self, session: Session) -> Tuple[pd.DataFrame, List[str]]:
        raw = self.load_training_frame(session)
        if raw.empty:
            raise ValueError(f"No rows available to train {self.model_name}.")
        df, feature_columns = self.build_features(raw)
        # Drop the per-building warm-up rows where lags are undefined.
        df = df.dropna(subset=lag_feature_columns(self.target_col, LAGS) + [self.target_col])
        return df, feature_columns

    def train(self, session: Session) -> Dict[str, Any]:
        df, feature_columns = self._prepare(session)
        train_df, val_df, test_df = chronological_split(df)

        if train_df.empty or test_df.empty:
            raise ValueError(f"Not enough data to split for {self.model_name}.")

        X_train, y_train = train_df[feature_columns], train_df[self.target_col]
        X_val, y_val = val_df[feature_columns], val_df[self.target_col]
        X_test, y_test = test_df[feature_columns], test_df[self.target_col]

        # Baseline 1/2: naive forecasts, evaluated on the test window.
        season_col = f"{self.target_col}_lag_24"
        lag1_col = f"{self.target_col}_lag_1"
        naive_seasonal = seasonal_naive_metrics(test_df, self.target_col, season_col)
        naive_persistence = persistence_metrics(test_df, self.target_col, lag1_col)

        # Baseline 3: regularised linear model. Scaler and imputer are fitted
        # INSIDE the pipeline on training data only -- never on val/test.
        linear = Pipeline(
            [
                ("impute", SimpleImputer(strategy="median")),
                ("scale", StandardScaler()),
                ("model", Ridge(alpha=1.0, random_state=RANDOM_SEED)),
            ]
        )
        linear.fit(X_train, y_train)

        # Stronger model: histogram gradient boosting (same family as XGBoost).
        # early_stopping is off so no internal random split touches the time
        # axis; model selection uses our chronological validation set instead.
        booster = HistGradientBoostingRegressor(
            random_state=RANDOM_SEED,
            max_iter=400,
            learning_rate=0.06,
            min_samples_leaf=20,
            early_stopping=False,
        )
        booster.fit(X_train, y_train)

        results: Dict[str, Any] = {}
        candidates = {"ridge": linear, "hist_gradient_boosting": booster}
        for name, est in candidates.items():
            val_metrics = compute_metrics(y_val, est.predict(X_val)) if not val_df.empty else None
            test_metrics = compute_metrics(y_test, est.predict(X_test))
            results[name] = {
                "validation": val_metrics.as_dict() if val_metrics else None,
                "test": test_metrics.as_dict(),
                "_val_mae": val_metrics.mae if val_metrics else test_metrics.mae,
                "_test": test_metrics,
            }

        # Select on VALIDATION, report on TEST. Choosing on test would make the
        # reported number optimistic.
        best_name = min(results, key=lambda n: results[n]["_val_mae"])
        best_model = candidates[best_name]
        best_test: Metrics = results[best_name]["_test"]

        extras = self.fit_extras(train_df)

        metadata = {
            "model_name": self.model_name,
            "model_version": MODEL_VERSION,
            "version_tag": version_tag(self.model_name),
            "target": self.target_col,
            "unit": self.unit,
            "selected_estimator": best_name,
            "estimator_class": type(best_model).__name__,
            "random_seed": RANDOM_SEED,
            "lags": list(LAGS),
            "rolling_windows": list(ROLLING_WINDOWS),
            "extra_lag_columns": list(self.extra_lag_cols),
            "n_features": len(feature_columns),
            "features": feature_columns,
            "rows_total": int(len(df)),
            "rows_train": int(len(train_df)),
            "rows_validation": int(len(val_df)),
            "rows_test": int(len(test_df)),
            "split": {
                "strategy": "chronological",
                "train_fraction": TRAIN_FRACTION,
                "validation_fraction": VALIDATION_FRACTION,
                "train_end": str(train_df["timestamp"].max()),
                "validation_end": str(val_df["timestamp"].max()) if not val_df.empty else None,
                "test_start": str(test_df["timestamp"].min()),
                "test_end": str(test_df["timestamp"].max()),
            },
            "metrics": {
                name: {"validation": r["validation"], "test": r["test"]}
                for name, r in results.items()
            },
            "baselines": {
                "seasonal_naive_lag24": naive_seasonal.as_dict() if naive_seasonal else None,
                "persistence_lag1": naive_persistence.as_dict() if naive_persistence else None,
            },
            "skill_vs_seasonal_naive": skill_score(best_test, naive_seasonal),
            "skill_vs_persistence": skill_score(best_test, naive_persistence),
            "data_note": (
                "Trained on SYNTHETIC data generated by scripts/seed_database.py. "
                "Metrics reflect a generator with known structure and ~4.5% noise, "
                "not real-world sensor behaviour."
            ),
        }

        save_artifact(self.model_name, best_model, feature_columns, metadata, extras)
        return metadata

    # ---- inference ---------------------------------------------------------
    def _artifact(self) -> Artifact:
        return load_artifact(self.model_name)

    def forecast(
        self,
        session: Session,
        building_id: int,
        origin,
        horizon_hours: int = 1,
    ) -> List[Dict[str, Any]]:
        """Recursive multi-step forecast starting after `origin`.

        Step 1 uses only real observations. Each later step feeds its own
        prediction back in as a lag, so error compounds with horizon -- a
        24-hour-ahead value is inherently less trustworthy than a 1-hour one.
        Non-target columns are carried forward at their last observed value,
        because their future is genuinely unknown at prediction time.
        """
        artifact = self._artifact()
        history = self.load_inference_frame(session, building_id, origin)
        if history.empty:
            raise ValueError(
                f"No recent history for building {building_id} before {origin}; "
                "cannot build lag features."
            )

        working = history.copy()
        static = working.iloc[-1]
        outputs: List[Dict[str, Any]] = []

        for step in range(1, horizon_hours + 1):
            target_ts = pd.Timestamp(origin) + timedelta(hours=step)

            future_row = {
                "building_id": building_id,
                "timestamp": target_ts,
                self.target_col: np.nan,
                "building_type": static["building_type"],
                "area": static["area"],
                "floors": static["floors"],
            }
            # Carry forward any other columns the feature builder expects.
            for col in self.extra_lag_cols:
                if col in working.columns:
                    future_row[col] = static[col]

            extended = pd.concat(
                [working, pd.DataFrame([future_row])], ignore_index=True
            )
            featured, feature_columns = self.build_features(extended)
            row = featured.iloc[[-1]][artifact.feature_columns]

            predicted = self.postprocess(float(artifact.model.predict(row)[0]))
            outputs.append({"target_timestamp": target_ts.to_pydatetime(), "predicted_value": predicted})

            # Feed the prediction back so the next step has a lag_1 to use.
            extended.loc[extended.index[-1], self.target_col] = predicted
            working = extended

        return outputs
