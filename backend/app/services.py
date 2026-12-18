import json
import math
import uuid
from io import BytesIO
from pathlib import Path

import joblib
import pandas as pd

from backend.app.config import settings

UCI_STUDENT_COLUMNS = {
    "school", "sex", "age", "address", "famsize", "Pstatus", "Medu", "Fedu",
    "Mjob", "Fjob", "reason", "guardian", "traveltime", "studytime", "failures",
    "schoolsup", "famsup", "paid", "activities", "nursery", "higher", "internet",
    "romantic", "famrel", "freetime", "goout", "Dalc", "Walc", "health",
    "absences", "G1", "G2", "G3",
}
NUMERIC_FEATURE_RANGES = {
    "age": (15, 22), "Medu": (0, 4), "Fedu": (0, 4), "traveltime": (1, 4),
    "studytime": (1, 4), "failures": (0, 4), "famrel": (1, 5), "freetime": (1, 5),
    "goout": (1, 5), "Dalc": (1, 5), "Walc": (1, 5), "health": (1, 5),
    "absences": (0, 93), "G1": (0, 20), "G2": (0, 20),
    "G3": (0, 20),
}
CATEGORICAL_VALUES = {
    "school": {"GP", "MS"},
    "sex": {"F", "M"},
    "address": {"U", "R"},
    "famsize": {"LE3", "GT3"},
    "Pstatus": {"T", "A"},
    "Mjob": {"teacher", "health", "services", "at_home", "other"},
    "Fjob": {"teacher", "health", "services", "at_home", "other"},
    "reason": {"home", "reputation", "course", "other"},
    "guardian": {"mother", "father", "other"},
    "schoolsup": {"yes", "no"},
    "famsup": {"yes", "no"},
    "paid": {"yes", "no"},
    "activities": {"yes", "no"},
    "nursery": {"yes", "no"},
    "higher": {"yes", "no"},
    "internet": {"yes", "no"},
    "romantic": {"yes", "no"},
}


def model_paths() -> tuple[Path, Path]:
    directory = Path(settings.model_dir)
    return directory / "student_models.joblib", Path(settings.reports_dir) / "metrics.json"


def _read_model_artifact(path: Path) -> dict:
    if not path.is_file():
        return {}
    try:
        loaded = joblib.load(path)
        if isinstance(loaded, dict) and isinstance(loaded.get("models"), dict):
            return loaded["models"]
        return loaded if isinstance(loaded, dict) else {}
    except (OSError, ValueError, EOFError):
        return {}


def load_models() -> dict:
    directory = Path(settings.model_dir)
    experiment_a = _read_model_artifact(directory / "experiment_a_models.joblib")
    experiment_b = _read_model_artifact(directory / "experiment_b_models.joblib")
    if not experiment_a and not experiment_b:
        legacy_path, _ = model_paths()
        experiment_a = _read_model_artifact(legacy_path)
    default_models = experiment_a or experiment_b
    return {
        **default_models,
        "experiment_a": experiment_a,
        "experiment_b": experiment_b,
        "experiments": {"A": experiment_a, "B": experiment_b},
    }


def metrics_document() -> dict | None:
    _, metrics_path = model_paths()
    legacy_metrics_path = Path(settings.model_dir) / "model_metrics.json"
    for path in (metrics_path, legacy_metrics_path):
        if not path.is_file():
            continue
        try:
            with path.open("r", encoding="utf-8") as file:
                data = json.load(file)
            if isinstance(data, dict):
                return data
        except (OSError, json.JSONDecodeError):
            continue
    return None


def assess_dataset(raw: bytes, max_rows: int) -> tuple[pd.DataFrame, dict]:
    if not raw:
        raise ValueError("The uploaded file is empty")
    try:
        text = raw.decode("utf-8-sig")
        if ";" not in text.splitlines()[0] or "," in text.splitlines()[0]:
            raise ValueError("Dataset must use a semicolon (;) delimiter")
        frame = pd.read_csv(BytesIO(raw), sep=";")
    except (UnicodeDecodeError, pd.errors.ParserError) as exc:
        raise ValueError("Could not parse the CSV dataset") from exc
    if frame.empty:
        raise ValueError("The CSV dataset contains no rows")
    if len(frame) > max_rows:
        raise ValueError(f"Dataset exceeds the {max_rows} row limit")
    frame.columns = [str(column).strip() for column in frame.columns]
    if frame.columns.duplicated().any():
        raise ValueError("Duplicate column names are not allowed")
    missing_schema = sorted(UCI_STUDENT_COLUMNS.difference(frame.columns))
    unsupported = sorted(set(frame.columns).difference(UCI_STUDENT_COLUMNS))
    out_of_range = {}
    for column, (minimum, maximum) in NUMERIC_FEATURE_RANGES.items():
        if column not in frame.columns:
            continue
        values = pd.to_numeric(frame[column], errors="coerce")
        invalid = frame[column].notna() & (
            values.isna()
            | (values < minimum)
            | (values > maximum)
            | ((values % 1) != 0)
        )
        if invalid.any():
            out_of_range[column] = int(invalid.sum())
    target_missing = int(frame["G3"].isna().sum()) if "G3" in frame.columns else int(len(frame))
    unexpected_categories = {}
    for column, allowed in CATEGORICAL_VALUES.items():
        if column not in frame.columns:
            continue
        unexpected = sorted(set(frame[column].dropna().astype(str)) - allowed)
        if unexpected:
            unexpected_categories[column] = unexpected
    schema_valid = not missing_schema and not unsupported and len(frame.columns) == 33
    quality = {
        "target": "G3",
        "row_count": int(len(frame)),
        "column_count": int(len(frame.columns)),
        "missing_values": int(frame.isna().sum().sum()),
        "duplicate_rows": int(frame.duplicated().sum()),
        "missing_uci_columns": missing_schema,
        "non_uci_columns": unsupported,
        "out_of_range_values": out_of_range,
        "missing_target_values": target_missing,
        "unexpected_categories": unexpected_categories,
        "grade_min": float(pd.to_numeric(frame["G3"], errors="coerce").min()) if "G3" in frame else None,
        "grade_max": float(pd.to_numeric(frame["G3"], errors="coerce").max()) if "G3" in frame else None,
        "schema_valid": schema_valid,
        "trainable": schema_valid and not out_of_range and not unexpected_categories and target_missing == 0,
    }
    return frame, quality


def dataset_eda(frame: pd.DataFrame) -> dict:
    summaries = {}
    for column in frame.columns:
        series = frame[column]
        if pd.api.types.is_numeric_dtype(series):
            desc = series.describe()
            summaries[column] = {
                key: (None if pd.isna(value) else float(value))
                for key, value in desc.items()
            }
        else:
            counts = series.fillna("<missing>").astype(str).value_counts().head(10)
            summaries[column] = {"top_values": {str(k): int(v) for k, v in counts.items()}}
    numeric = frame.select_dtypes(include=["number"]).copy()
    matrix_columns = [
        column for column in ("G1", "G2", "G3", "studytime", "absences", "age", "failures", "Medu", "Fedu")
        if column in numeric.columns
    ]
    correlation_matrix = numeric[matrix_columns].corr().replace({float("nan"): None})
    grade_counts = frame["G3"].value_counts().reindex(range(21), fill_value=0).sort_index()
    studytime_summary = []
    if "studytime" in frame and "G3" in frame:
        for group, values in frame.groupby("studytime", dropna=True)["G3"]:
            studytime_summary.append({
                "studytime": int(group),
                "q1": float(values.quantile(0.25)),
                "median": float(values.quantile(0.5)),
                "q3": float(values.quantile(0.75)),
                "low": float(values.min()),
                "high": float(values.max()),
            })
    def scatter(columns: tuple[str, str], x_key: str, y_key: str) -> list[dict]:
        if not set(columns).issubset(frame.columns):
            return []
        points = frame.loc[:, list(columns)].dropna()
        return [
            {x_key: float(row[columns[0]]), y_key: float(row[columns[1]])}
            for _, row in points.iterrows()
        ]

    return {
        "available": True,
        "rows": int(len(frame)),
        "columns": list(frame.columns),
        "summary": summaries,
        "g3_distribution": [{"grade": int(grade), "count": int(count)} for grade, count in grade_counts.items()],
        "correlation_matrix": {
            "labels": [str(column) for column in correlation_matrix.columns],
            "values": [
                [None if pd.isna(value) else float(value) for value in row]
                for row in correlation_matrix.to_numpy()
            ],
        },
        "studytime_vs_g3": studytime_summary,
        "absences_vs_g3": scatter(("absences", "G3"), "absences", "g3"),
        "g1_vs_g3": scatter(("G1", "G3"), "g1", "g3"),
    }


def normalize_prediction_features(features: dict, allowed_features: set[str] | None = None) -> dict:
    if allowed_features is not None:
        missing = sorted(allowed_features.difference(features))
        if missing:
            raise ValueError(f"Missing required features: {', '.join(missing)}")
        unexpected = sorted(set(features).difference(allowed_features))
        if unexpected:
            raise ValueError(f"Features are not used in this experiment: {', '.join(unexpected)}")
    normalized = {}
    for key, value in features.items():
        if key not in UCI_STUDENT_COLUMNS or key == "G3":
            raise ValueError(f"Unsupported prediction feature: {key}")
        if allowed_features is not None and key not in allowed_features:
            raise ValueError(f"Feature {key} is not used by this experiment")
        if value is None:
            normalized[key] = None
            continue
        if key in NUMERIC_FEATURE_RANGES:
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                raise ValueError(f"Feature {key} must be numeric")
            if not math.isfinite(value):
                raise ValueError(f"Feature {key} must be finite")
            minimum, maximum = NUMERIC_FEATURE_RANGES[key]
            if not minimum <= value <= maximum or not float(value).is_integer():
                raise ValueError(f"Feature {key} must be between {minimum} and {maximum}")
            normalized[key] = value
        elif isinstance(value, str) and len(value) <= 100:
            if key in CATEGORICAL_VALUES and value not in CATEGORICAL_VALUES[key]:
                raise ValueError(f"Unsupported category for {key}: {value}")
            normalized[key] = value
        else:
            raise ValueError(f"Feature {key} must be a string of at most 100 characters")
    return normalized


def model_feature_columns(model) -> set[str]:
    preprocessing = getattr(model, "named_steps", {}).get("preprocessing")
    columns = getattr(preprocessing, "feature_names_in_", None)
    if columns is None:
        raise ValueError("Model does not expose a fitted feature schema")
    return {str(column) for column in columns}


def normalize_prediction_features_for_model(features: dict, model) -> dict:
    return normalize_prediction_features(features, allowed_features=model_feature_columns(model))


def store_dataset(raw: bytes) -> str:
    directory = Path(settings.data_dir).resolve() / "datasets"
    directory.mkdir(parents=True, exist_ok=True)
    name = f"{uuid.uuid4().hex}.csv"
    destination = (directory / name).resolve()
    if destination.parent != directory.resolve():
        raise ValueError("Invalid dataset path")
    with destination.open("xb") as file:
        file.write(raw)
    return name


def read_stored_dataset(name: str) -> pd.DataFrame:
    directory = (Path(settings.data_dir).resolve() / "datasets").resolve()
    path = (directory / name).resolve()
    if path.parent != directory or path.suffix.lower() != ".csv":
        raise ValueError("Invalid stored dataset path")
    return pd.read_csv(path, sep=None, engine="python")
