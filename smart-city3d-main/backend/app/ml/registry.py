"""Model artifact persistence.

TRAINING vs INFERENCE
---------------------
Training is the expensive, offline step: read a long history, build features,
fit model parameters, evaluate, and write the result to disk. It runs from a
developer/ops script, takes seconds to hours, and needs the whole dataset.

Inference is the cheap, online step: load the already-fitted parameters, build
features for one specific case, and produce a number. It runs inside an API
request, must take milliseconds, and needs only a short recent window.

Keeping them apart is why an API request never retrains: the router calls
`load_artifact`, which reads a cached, already-fitted object.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Dict, Optional

import joblib

from .config import MODEL_DIR, artifact_path, metadata_path


@dataclass
class Artifact:
    """A fitted model plus everything needed to reproduce its feature matrix."""

    model: Any
    feature_columns: list
    metadata: Dict[str, Any]
    extras: Dict[str, Any]


# Process-level cache so repeated API calls do not re-read the file from disk.
_CACHE: Dict[str, Artifact] = {}


def save_artifact(
    model_name: str,
    model: Any,
    feature_columns: list,
    metadata: Dict[str, Any],
    extras: Optional[Dict[str, Any]] = None,
) -> None:
    MODEL_DIR.mkdir(parents=True, exist_ok=True)
    artifact = Artifact(
        model=model,
        feature_columns=list(feature_columns),
        metadata={**metadata, "saved_at": datetime.now(timezone.utc).isoformat()},
        extras=extras or {},
    )
    joblib.dump(artifact, artifact_path(model_name))
    # Human-readable sidecar so metrics/config can be read without Python.
    with open(metadata_path(model_name), "w", encoding="utf-8") as fh:
        json.dump(artifact.metadata, fh, indent=2, default=str)
    _CACHE[model_name] = artifact


def load_artifact(model_name: str, use_cache: bool = True) -> Artifact:
    if use_cache and model_name in _CACHE:
        return _CACHE[model_name]
    path = artifact_path(model_name)
    if not path.exists():
        raise FileNotFoundError(
            f"No trained model at {path}. Train it first: "
            f"python -m scripts.train_models --model all"
        )
    artifact: Artifact = joblib.load(path)
    _CACHE[model_name] = artifact
    return artifact


def artifact_exists(model_name: str) -> bool:
    return artifact_path(model_name).exists()


def clear_cache() -> None:
    _CACHE.clear()
