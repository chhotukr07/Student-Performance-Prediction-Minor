import argparse
import json
import os
from datetime import datetime, timezone
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.dummy import DummyRegressor
from sklearn.ensemble import RandomForestRegressor
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LinearRegression
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score
from sklearn.model_selection import train_test_split
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler
from sklearn.tree import DecisionTreeRegressor
from backend.app.services import assess_dataset

UCI_STUDENT_COLUMNS = {
    "school", "sex", "age", "address", "famsize", "Pstatus", "Medu", "Fedu",
    "Mjob", "Fjob", "reason", "guardian", "traveltime", "studytime", "failures",
    "schoolsup", "famsup", "paid", "activities", "nursery", "higher", "internet",
    "romantic", "famrel", "freetime", "goout", "Dalc", "Walc", "health",
    "absences", "G1", "G2", "G3",
}
MODEL_NAMES = ("baseline_mean", "linear_regression", "decision_tree", "random_forest")


def read_dataset(path: Path) -> pd.DataFrame:
    if not path.is_file():
        raise FileNotFoundError(f"Dataset not found: {path}")
    frame, quality = assess_dataset(path.read_bytes(), max_rows=100_000)
    if not quality["trainable"]:
        raise ValueError(f"Dataset failed validation: {quality}")
    frame["G3"] = pd.to_numeric(frame["G3"], errors="raise")
    if len(frame) < 10:
        raise ValueError("At least 10 rows with a numeric G3 target are required")
    return frame


def build_pipeline(estimator, numeric_columns, categorical_columns):
    transformers = []
    if numeric_columns:
        numeric = Pipeline([
            ("imputer", SimpleImputer(strategy="median")),
            ("scaler", StandardScaler()),
        ])
        transformers.append(("numeric", numeric, numeric_columns))
    if categorical_columns:
        categorical = Pipeline([
            ("imputer", SimpleImputer(strategy="most_frequent")),
            ("onehot", OneHotEncoder(handle_unknown="ignore")),
        ])
        transformers.append(("categorical", categorical, categorical_columns))
    preprocessing = ColumnTransformer(transformers, remainder="drop")
    return Pipeline([("preprocessing", preprocessing), ("model", estimator)])


def estimators():
    return {
        "baseline_mean": DummyRegressor(strategy="mean"),
        "linear_regression": LinearRegression(),
        "decision_tree": DecisionTreeRegressor(random_state=42),
        "random_forest": RandomForestRegressor(n_estimators=300, random_state=42, n_jobs=-1),
    }


def train_experiment(name, features, train_indices, test_indices, target):
    if features.empty:
        raise ValueError(f"Experiment {name} has no usable features")
    x_train = features.loc[train_indices]
    x_test = features.loc[test_indices]
    y_train = target.loc[train_indices]
    y_test = target.loc[test_indices]
    numeric_columns = x_train.select_dtypes(include=["number"]).columns.tolist()
    categorical_columns = [column for column in x_train.columns if column not in numeric_columns]
    fitted_models = {}
    model_reports = {}

    for model_name, estimator in estimators().items():
        pipeline = build_pipeline(estimator, numeric_columns, categorical_columns)
        pipeline.fit(x_train, y_train)
        predictions = pipeline.predict(x_test)
        residuals = y_test.to_numpy(dtype=float) - predictions
        model_reports[model_name] = {
            "metrics": {
                "mae": float(mean_absolute_error(y_test, predictions)),
                "mse": float(mean_squared_error(y_test, predictions)),
                "rmse": float(np.sqrt(mean_squared_error(y_test, predictions))),
                "r2": float(r2_score(y_test, predictions)),
            },
            "test_indices": [int(index) for index in test_indices],
            "actual": y_test.to_numpy(dtype=float).tolist(),
            "predicted": np.asarray(predictions, dtype=float).tolist(),
            "residuals": residuals.tolist(),
        }
        fitted_models[model_name] = pipeline

    experiment_key = name.lower().replace(" ", "_")
    experiment_report = {
        "name": name,
        "features": list(features.columns),
        "train_rows": int(len(train_indices)),
        "test_rows": int(len(test_indices)),
        "models": model_reports,
    }
    artifact = {
        "experiment": name,
        "feature_columns": list(features.columns),
        "models": fitted_models,
    }
    return experiment_key, artifact, experiment_report


def train(dataset: Path, output_dir: Path, reports_dir: Path | None = None):
    frame = read_dataset(dataset)
    target = frame["G3"].astype(float)
    all_features = frame.drop(columns=["G3"])
    no_grades_features = all_features.drop(columns=["G1", "G2"], errors="ignore")
    if no_grades_features.empty:
        raise ValueError("Experiment B requires at least one feature other than G1/G2 and G3")

    train_indices, test_indices = train_test_split(
        frame.index.to_numpy(), test_size=0.2, random_state=42
    )
    experiments = {}
    artifacts = {}
    for name, features in (
        ("Experiment A", all_features),
        ("Experiment B", no_grades_features),
    ):
        key, artifact, report = train_experiment(
            name, features, train_indices, test_indices, target
        )
        artifacts[key] = artifact
        experiments[key] = report

    document = {
        "available": True,
        "dataset": dataset.name,
        "target": "G3",
        "split": {"train_fraction": 0.8, "test_fraction": 0.2, "random_state": 42},
        "trained_at": datetime.now(timezone.utc).isoformat(),
        "experiments": experiments,
    }
    reports_dir = reports_dir or Path(os.getenv("REPORTS_DIR", "reports"))
    reports_dir.mkdir(parents=True, exist_ok=True)
    output_dir.mkdir(parents=True, exist_ok=True)
    joblib.dump(artifacts["experiment_a"], output_dir / "experiment_a_models.joblib")
    joblib.dump(artifacts["experiment_b"], output_dir / "experiment_b_models.joblib")
    (reports_dir / "metrics.json").write_text(json.dumps(document, indent=2), encoding="utf-8")
    return document


def main():
    parser = argparse.ArgumentParser(description="Train UCI Student Performance model experiments")
    parser.add_argument("--dataset", default=os.getenv("STUDENT_DATASET", "data/student-mat.csv"))
    parser.add_argument("--output-dir", default=os.getenv("MODEL_DIR", "models"))
    parser.add_argument("--reports-dir", default=os.getenv("REPORTS_DIR", "reports"))
    args = parser.parse_args()
    dataset = Path(args.dataset)
    try:
        result = train(dataset, Path(args.output_dir), Path(args.reports_dir))
    except (OSError, ValueError) as exc:
        raise SystemExit(f"Training failed: {exc}") from exc
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
