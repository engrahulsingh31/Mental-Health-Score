"""Train, benchmark, select, and save the improved Mansik AI ML model.

Run with:
    python train_model.py
"""

from __future__ import annotations

import json
import time
from datetime import datetime, timezone

import joblib
import numpy as np
import pandas as pd
import sklearn
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import (
    ExtraTreesRegressor,
    GradientBoostingRegressor,
    HistGradientBoostingRegressor,
    RandomForestRegressor,
    VotingRegressor,
)
from sklearn.linear_model import Ridge
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score
from sklearn.model_selection import KFold, cross_validate, train_test_split
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, OrdinalEncoder, StandardScaler

from backend.config import (
    APP_VERSION,
    DATASET_PATH,
    MODEL_METADATA_PATH,
    MODEL_PATH,
    MODELS_DIR,
    STRESS_ORDER,
)
from backend.features import (
    ENGINEERED_NUMERIC_COLS,
    NOMINAL_COLS,
    ORDINAL_COLS,
    RAW_NUMERIC_COLS,
    build_feature_frame,
    clean_training_dataframe,
)


def make_preprocessor(sparse_output: bool = False) -> ColumnTransformer:
    numeric_cols = RAW_NUMERIC_COLS + ENGINEERED_NUMERIC_COLS
    return ColumnTransformer(
        transformers=[
            ("numeric", StandardScaler(), numeric_cols),
            ("ordinal", OrdinalEncoder(categories=[STRESS_ORDER]), ORDINAL_COLS),
            (
                "nominal",
                OneHotEncoder(handle_unknown="ignore", sparse_output=sparse_output),
                NOMINAL_COLS,
            ),
        ],
        remainder="drop",
    )


def make_raw_preprocessor() -> ColumnTransformer:
    return ColumnTransformer(
        transformers=[
            ("numeric", StandardScaler(), RAW_NUMERIC_COLS),
            ("ordinal", OrdinalEncoder(categories=[STRESS_ORDER]), ORDINAL_COLS),
            (
                "nominal",
                OneHotEncoder(handle_unknown="ignore", sparse_output=False),
                NOMINAL_COLS,
            ),
        ],
        remainder="drop",
    )


def build_candidate_models(random_state: int = 42) -> list[tuple[str, str, Pipeline, bool]]:
    """Return list of (id, display_name, pipeline, uses_engineered_features)."""
    return [
        (
            "baseline_rf_raw",
            "Random Forest (Original Baseline)",
            Pipeline(
                [
                    ("prep", make_raw_preprocessor()),
                    ("reg", RandomForestRegressor(n_estimators=100, random_state=random_state, n_jobs=-1)),
                ]
            ),
            False,
        ),
        (
            "ridge_eng",
            "Ridge Regression (Linear)",
            Pipeline([("prep", make_preprocessor()), ("reg", Ridge(alpha=3.0))]),
            True,
        ),
        (
            "rf_tuned_eng",
            "Random Forest (Tuned + Engineered)",
            Pipeline(
                [
                    ("prep", make_preprocessor()),
                    (
                        "reg",
                        RandomForestRegressor(
                            n_estimators=180,
                            max_depth=16,
                            min_samples_leaf=3,
                            max_features=0.7,
                            random_state=random_state,
                            n_jobs=-1,
                        ),
                    ),
                ]
            ),
            True,
        ),
        (
            "extra_trees_eng",
            "Extra Trees (Tuned + Engineered)",
            Pipeline(
                [
                    ("prep", make_preprocessor()),
                    (
                        "reg",
                        ExtraTreesRegressor(
                            n_estimators=180,
                            max_depth=18,
                            min_samples_leaf=2,
                            max_features=0.75,
                            random_state=random_state,
                            n_jobs=-1,
                        ),
                    ),
                ]
            ),
            True,
        ),
        (
            "gbr_eng",
            "Gradient Boosting Regressor",
            Pipeline(
                [
                    ("prep", make_preprocessor()),
                    (
                        "reg",
                        GradientBoostingRegressor(
                            n_estimators=220,
                            learning_rate=0.05,
                            max_depth=4,
                            subsample=0.85,
                            min_samples_leaf=8,
                            random_state=random_state,
                        ),
                    ),
                ]
            ),
            True,
        ),
        (
            "hgb_eng",
            "HistGradientBoosting Regressor",
            Pipeline(
                [
                    ("prep", make_preprocessor()),
                    (
                        "reg",
                        HistGradientBoostingRegressor(
                            max_iter=260,
                            learning_rate=0.05,
                            max_depth=6,
                            min_samples_leaf=18,
                            l2_regularization=1.2,
                            random_state=random_state,
                        ),
                    ),
                ]
            ),
            True,
        ),
        (
            "ensemble_voting",
            "Stacked Ensemble (HGB + GBR + Ridge)",
            Pipeline(
                [
                    ("prep", make_preprocessor()),
                    (
                        "reg",
                        VotingRegressor(
                            estimators=[
                                (
                                    "hgb",
                                    HistGradientBoostingRegressor(
                                        max_iter=260,
                                        learning_rate=0.05,
                                        max_depth=6,
                                        min_samples_leaf=18,
                                        l2_regularization=1.2,
                                        random_state=random_state,
                                    ),
                                ),
                                (
                                    "gbr",
                                    GradientBoostingRegressor(
                                        n_estimators=220,
                                        learning_rate=0.05,
                                        max_depth=4,
                                        subsample=0.85,
                                        min_samples_leaf=8,
                                        random_state=random_state,
                                    ),
                                ),
                                ("ridge", Ridge(alpha=3.0)),
                                (
                                    "rf",
                                    RandomForestRegressor(
                                        n_estimators=120,
                                        max_depth=14,
                                        min_samples_leaf=4,
                                        max_features=0.7,
                                        random_state=random_state,
                                        n_jobs=-1,
                                    ),
                                ),
                            ],
                            weights=[0.32, 0.30, 0.22, 0.16],
                        ),
                    ),
                ]
            ),
            True,
        ),
    ]


def compute_global_importances(model_pipeline: Pipeline, X_val: pd.DataFrame, y_val: pd.Series) -> list[dict]:
    """Compute grouped raw-feature importances on validation data via permutation."""
    base_pred = model_pipeline.predict(build_feature_frame(X_val))
    base_mse = mean_squared_error(y_val, base_pred)

    rng = np.random.default_rng(42)
    raw_cols = [
        "Age",
        "Gender",
        "Country",
        "Academic_Level",
        "Most_Used_Platform",
        "Purpose_Of_Use",
        "Avg_Daily_Usage_Hours",
        "Daily_Unlocks",
        "Study_Hours",
        "Physical_Activity_Hours",
        "Sleep_Hours_Per_Night",
        "Stress_Level",
    ]

    scores = []
    for col in raw_cols:
        deltas = []
        for _ in range(3):
            shuffled = X_val.copy()
            shuffled[col] = rng.permutation(shuffled[col].values)
            feats = build_feature_frame(shuffled)
            pred = model_pipeline.predict(feats)
            deltas.append(max(0.0, mean_squared_error(y_val, pred) - base_mse))
        scores.append((col, float(np.mean(deltas))))

    total = sum(s for _, s in scores) or 1.0
    out = [
        {"feature": col, "importance": round(val / total, 4), "raw_mse_delta": round(val, 5)}
        for col, val in sorted(scores, key=lambda item: item[1], reverse=True)
    ]
    return out


def compute_baseline_row(df: pd.DataFrame) -> dict:
    """Compute dataset median/mode baseline profile used for local explainability."""
    return {
        "Age": int(round(df["Age"].median())),
        "Gender": str(df["Gender"].mode().iloc[0]),
        "Country": str(df["Country"].mode().iloc[0]),
        "Academic_Level": str(df["Academic_Level"].mode().iloc[0]),
        "Most_Used_Platform": str(df["Most_Used_Platform"].mode().iloc[0]),
        "Purpose_Of_Use": str(df["Purpose_Of_Use"].mode().iloc[0]),
        "Avg_Daily_Usage_Hours": round(float(df["Avg_Daily_Usage_Hours"].median()), 2),
        "Daily_Unlocks": int(round(df["Daily_Unlocks"].median())),
        "Study_Hours": round(float(df["Study_Hours"].median()), 2),
        "Physical_Activity_Hours": round(float(df["Physical_Activity_Hours"].median()), 2),
        "Sleep_Hours_Per_Night": round(float(df["Sleep_Hours_Per_Night"].median()), 2),
        "Stress_Level": str(df["Stress_Level"].mode().iloc[0]),
    }


def main() -> None:
    MODELS_DIR.mkdir(parents=True, exist_ok=True)

    print(f"Loading dataset: {DATASET_PATH}")
    raw_df = pd.read_csv(DATASET_PATH)
    df, cleaning_report = clean_training_dataframe(raw_df)
    print("Cleaning report:", json.dumps(cleaning_report))

    y = df["Mental_Health_Score"].astype(float)
    X_raw_full = df.drop(columns=["Mental_Health_Score"])
    X_eng_full = build_feature_frame(X_raw_full)
    X_raw_with_group = X_raw_full.copy()
    X_raw_with_group["Grouped_country"] = np.where(
        X_raw_with_group["Country"].isin(
            ["Other", "India", "USA", "Canada", "Australia", "UK", "Germany", "Mexico", "Turkey", "France"]
        ),
        X_raw_with_group["Country"],
        "Other",
    )

    cv = KFold(n_splits=5, shuffle=True, random_state=42)
    scoring = {
        "r2": "r2",
        "rmse": "neg_root_mean_squared_error",
        "mae": "neg_mean_absolute_error",
    }

    leaderboard = []
    candidates = build_candidate_models()

    for model_id, display_name, pipeline, uses_eng in candidates:
        X_use = X_eng_full if uses_eng else X_raw_with_group[RAW_NUMERIC_COLS + ORDINAL_COLS + NOMINAL_COLS]
        t0 = time.perf_counter()
        cv_res = cross_validate(pipeline, X_use, y, cv=cv, scoring=scoring, n_jobs=-1)
        elapsed = time.perf_counter() - t0

        entry = {
            "id": model_id,
            "name": display_name,
            "uses_engineered_features": uses_eng,
            "cv_r2_mean": round(float(np.mean(cv_res["test_r2"])), 4),
            "cv_r2_std": round(float(np.std(cv_res["test_r2"])), 4),
            "cv_rmse_mean": round(float(-np.mean(cv_res["test_rmse"])), 4),
            "cv_mae_mean": round(float(-np.mean(cv_res["test_mae"])), 4),
            "cv_time_sec": round(elapsed, 2),
        }
        leaderboard.append(entry)
        print(
            f"  [{model_id:16s}] R2={entry['cv_r2_mean']:.4f} ±{entry['cv_r2_std']:.4f} | "
            f"RMSE={entry['cv_rmse_mean']:.4f} | MAE={entry['cv_mae_mean']:.4f} ({elapsed:.1f}s)"
        )

    leaderboard.sort(key=lambda item: item["cv_rmse_mean"])
    # Pick best engineered model (so feature pipeline is uniform and rich)
    best_entry = next(item for item in leaderboard if item["uses_engineered_features"])
    best_id = best_entry["id"]
    print(f"\nSelected best model: {best_entry['name']} (CV R2={best_entry['cv_r2_mean']}, RMSE={best_entry['cv_rmse_mean']})")

    # Hold-out evaluation for unbiased test metrics & residual std
    X_train_raw, X_test_raw, y_train, y_test = train_test_split(
        X_raw_full, y, test_size=0.2, random_state=42
    )
    X_train_eng = build_feature_frame(X_train_raw)
    X_test_eng = build_feature_frame(X_test_raw)

    best_pipeline = next(p for mid, _, p, _ in build_candidate_models() if mid == best_id)
    best_pipeline.fit(X_train_eng, y_train)
    val_preds = best_pipeline.predict(X_test_eng)
    residuals = y_test.values - val_preds

    holdout_metrics = {
        "r2": round(float(r2_score(y_test, val_preds)), 4),
        "rmse": round(float(np.sqrt(mean_squared_error(y_test, val_preds))), 4),
        "mae": round(float(mean_absolute_error(y_test, val_preds)), 4),
        "residual_std": round(float(np.std(residuals)), 4),
        "p90_abs_error": round(float(np.percentile(np.abs(residuals), 90)), 4),
    }
    print("Hold-out test metrics:", json.dumps(holdout_metrics))

    print("Computing global permutation feature importances...")
    feature_importances = compute_global_importances(best_pipeline, X_test_raw, y_test)

    # Refit best pipeline on 100% of cleaned data for production inference
    final_pipeline = next(p for mid, _, p, _ in build_candidate_models() if mid == best_id)
    final_pipeline.fit(X_eng_full, y)

    joblib.dump(final_pipeline, MODEL_PATH, compress=3)
    size_mb = round(MODEL_PATH.stat().st_size / (1024 * 1024), 2)
    print(f"Saved compressed model to {MODEL_PATH} ({size_mb} MB)")

    baseline_row = compute_baseline_row(df)
    baseline_pred = float(final_pipeline.predict(build_feature_frame(pd.DataFrame([baseline_row])))[0])

    metadata = {
        "app_version": APP_VERSION,
        "trained_at": datetime.now(timezone.utc).isoformat(),
        "sklearn_version": sklearn.__version__,
        "model_id": best_id,
        "model_name": best_entry["name"],
        "model_size_mb": size_mb,
        "uses_engineered_features": True,
        "cleaning_report": cleaning_report,
        "holdout_metrics": holdout_metrics,
        "cv_metrics": best_entry,
        "leaderboard": leaderboard,
        "feature_importances": feature_importances,
        "baseline_row": baseline_row,
        "baseline_score": round(baseline_pred, 2),
        "target_stats": {
            "mean": round(float(y.mean()), 2),
            "median": round(float(y.median()), 2),
            "std": round(float(y.std()), 2),
            "min": round(float(y.min()), 2),
            "max": round(float(y.max()), 2),
        },
        "engineered_features": ENGINEERED_NUMERIC_COLS,
    }

    MODEL_METADATA_PATH.write_text(json.dumps(metadata, indent=2), encoding="utf-8")
    print(f"Saved metadata to {MODEL_METADATA_PATH}")


if __name__ == "__main__":
    main()
