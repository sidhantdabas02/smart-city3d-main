"""Central ML configuration.

Everything that affects how a model is trained lives here and is copied into
each saved artifact's metadata, so a future developer can see exactly which
settings produced a given model file.
"""
from pathlib import Path

# Fixed seed everywhere: same data + same code => same model.
RANDOM_SEED = 42

# Artifacts live outside app/ (they are build output, not source).
MODEL_DIR = Path(__file__).resolve().parents[2] / "ml_models"

# Chronological split fractions. Applied to the global time axis, never
# randomly, because shuffling a time series lets the model peek at the future.
TRAIN_FRACTION = 0.70
VALIDATION_FRACTION = 0.15
# remainder (0.15) is the test set

# Lag/rolling configuration. Max lag 24 costs one warm-up day per building.
LAGS = (1, 2, 3, 24)
ROLLING_WINDOWS = (3, 24)

# Building types are one-hot encoded against this fixed list so the feature
# matrix has identical columns at training time and at inference time.
#
# This is the curated OpenStreetMap vocabulary, not the old synthetic one. The
# previous list held "office" and "school", which no real Faridabad record uses,
# and lacked "clinic", "education", "government", "transport" and "other" —
# 302 of the 491 buildings. Those all received an all-zero one-hot vector and
# were indistinguishable to the model.
#
# CHANGING THIS TUPLE INVALIDATES EVERY SAVED ARTIFACT. Inference selects
# `artifact.feature_columns` out of a freshly built frame, so a model trained
# against a different list raises KeyError. Retrain all three models
# (scripts.train_models) in the same change.
BUILDING_TYPES = (
    "clinic",
    "commercial",
    "education",
    "government",
    "hospital",
    "industrial",
    "other",
    "residential",
    "transport",
)

# Model identifiers written to predictions.model_version, so every stored
# prediction says which model produced it.
ENERGY_MODEL_NAME = "energy_forecaster"
TRAFFIC_MODEL_NAME = "traffic_predictor"
AQI_MODEL_NAME = "aqi_predictor"
ANOMALY_MODEL_NAME = "energy_anomaly_detector"
MODEL_VERSION = "v1"

# Anomaly detection. The baseline is SEASONAL: a reading is compared with the
# same hour of day on previous days for the same building, not with a flat
# average of the past week. A flat average mixes 03:00 with 09:00, so for a
# building whose load swings 6x between night and day (schools, offices) every
# normal morning peak looks like a multi-sigma event.
ANOMALY_SEASONAL_WINDOW_DAYS = 14
ANOMALY_Z_THRESHOLD = 3.0
ANOMALY_MIN_PERIODS = 5


def artifact_path(model_name: str) -> Path:
    return MODEL_DIR / f"{model_name}.joblib"


def metadata_path(model_name: str) -> Path:
    return MODEL_DIR / f"{model_name}.json"


def version_tag(model_name: str) -> str:
    """Value stored in predictions.model_version, e.g. 'energy_forecaster:v1'."""
    return f"{model_name}:{MODEL_VERSION}"
