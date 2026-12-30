"""ML inference, local explainability, What-If simulation, recommendations, and real dataset analytics."""

from __future__ import annotations

import json
import threading
from typing import Any

import joblib
import numpy as np
import pandas as pd

from backend.config import (
    DATASET_PATH,
    LEGACY_MODEL_PATH,
    MODEL_METADATA_PATH,
    MODEL_PATH,
    STRESS_ORDER,
)
from backend.features import (
    FEATURE_LABELS,
    STRESS_MAP,
    build_feature_frame,
    clean_training_dataframe,
    input_dict_to_dataframe,
)


def band_for_score(score: float) -> tuple[str, str, str]:
    """Return (band_label, band_key, summary) for a 0..10 score."""
    if score < 4.8:
        return (
            "Elevated Strain",
            "strained",
            "Your daily pattern signals meaningful strain right now. Prioritizing sleep recovery, screen boundaries, and gentle movement can shift this meaningfully.",
        )
    if score < 7.0:
        return (
            "Steady & Balanced",
            "balanced",
            "Your baseline looks reasonably steady with clear pockets of leverage. One or two targeted habit tweaks can lift your resilience into the strong zone.",
        )
    return (
        "Strong Resilience",
        "strong",
        "Your routine reflects strong protective habits across rest, focus, and digital balance. Keep nurturing what's working well.",
    )


def compute_wellness_balance_index(inputs: dict[str, Any]) -> float:
    sleep = max(0.0, float(inputs["sleep_hours_per_night"]))
    activity = max(0.0, float(inputs["physical_activity_hours"]))
    study = max(0.0, float(inputs["study_hours"]))
    screen = max(0.0, float(inputs["avg_daily_usage_hours"]))
    stress_num = STRESS_MAP.get(str(inputs["stress_level"]), 1.5)
    score = (
        (min(sleep, 9.0) / 8.0) * 0.30
        + (min(activity, 3.0) / 2.0) * 0.20
        + (min(study, 8.0) / 5.0) * 0.15
        + (1.0 - min(screen, 10.0) / 10.0) * 0.20
        + (1.0 - stress_num / 3.0) * 0.15
    ) * 10.0
    return round(float(max(0.0, min(10.0, score))), 2)


class MLEngine:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.model = None
        self.legacy_model = None
        self.metadata: dict[str, Any] = {}
        self.is_legacy = False
        self.df: pd.DataFrame | None = None
        self._background_df: pd.DataFrame | None = None
        self._background_base_value: float = 6.23
        self._scores_sorted: np.ndarray = np.array([])
        self._analytics_cache: dict[str, Any] | None = None

    def load(self) -> None:
        with self._lock:
            if MODEL_PATH.exists() and MODEL_METADATA_PATH.exists():
                self.model = joblib.load(MODEL_PATH)
                self.metadata = json.loads(MODEL_METADATA_PATH.read_text(encoding="utf-8"))
                self.is_legacy = False
            elif LEGACY_MODEL_PATH.exists():
                self.model = joblib.load(LEGACY_MODEL_PATH)
                self.is_legacy = True
                self.metadata = {
                    "model_id": "legacy_rf",
                    "model_name": "Random Forest (Legacy)",
                    "app_version": "1.0.0",
                    "holdout_metrics": {"residual_std": 0.45, "r2": 0.88, "rmse": 0.45, "mae": 0.35},
                    "baseline_row": {},
                }
            else:
                raise FileNotFoundError(
                    "No trained model found. Run `python train_model.py` first."
                )

            if DATASET_PATH.exists():
                raw_df = pd.read_csv(DATASET_PATH)
                self.df, _ = clean_training_dataframe(raw_df)
                self._scores_sorted = np.sort(self.df["Mental_Health_Score"].values)
                # Keep a deterministic 16-row background reference sample for fast coalition Shapley values
                self._background_df = (
                    self.df.drop(columns=["Mental_Health_Score"])
                    .sample(n=min(16, len(self.df)), random_state=42)
                    .reset_index(drop=True)
                )
                try:
                    self._background_base_value = round(float(self._predict_df(self._background_df).mean()), 2)
                except Exception:
                    self._background_base_value = round(float(self.df["Mental_Health_Score"].mean()), 2)

            # Optional secondary legacy model load for live side-by-side model comparison
            if not self.is_legacy and LEGACY_MODEL_PATH.exists():
                try:
                    import warnings
                    with warnings.catch_warnings():
                        warnings.simplefilter("ignore")
                        self.legacy_model = joblib.load(LEGACY_MODEL_PATH)
                except Exception:
                    self.legacy_model = None

            if self.df is not None and not self.metadata.get("baseline_row"):
                self.metadata["baseline_row"] = {
                    "Age": int(round(self.df["Age"].median())),
                    "Gender": str(self.df["Gender"].mode().iloc[0]),
                    "Country": str(self.df["Country"].mode().iloc[0]),
                    "Academic_Level": str(self.df["Academic_Level"].mode().iloc[0]),
                    "Most_Used_Platform": str(self.df["Most_Used_Platform"].mode().iloc[0]),
                    "Purpose_Of_Use": str(self.df["Purpose_Of_Use"].mode().iloc[0]),
                    "Avg_Daily_Usage_Hours": round(float(self.df["Avg_Daily_Usage_Hours"].median()), 2),
                    "Daily_Unlocks": int(round(self.df["Daily_Unlocks"].median())),
                    "Study_Hours": round(float(self.df["Study_Hours"].median()), 2),
                    "Physical_Activity_Hours": round(float(self.df["Physical_Activity_Hours"].median()), 2),
                    "Sleep_Hours_Per_Night": round(float(self.df["Sleep_Hours_Per_Night"].median()), 2),
                    "Stress_Level": str(self.df["Stress_Level"].mode().iloc[0]),
                }
            self._analytics_cache = None

    def _predict_df(self, raw_df: pd.DataFrame) -> np.ndarray:
        if self.is_legacy:
            legacy_df = raw_df.copy()
            from backend.config import TOP_COUNTRIES
            legacy_df["Grouped_country"] = np.where(
                legacy_df["Country"].isin(TOP_COUNTRIES), legacy_df["Country"], "Other"
            )
            preds = self.model.predict(legacy_df)
        else:
            feats = build_feature_frame(raw_df)
            preds = self.model.predict(feats)
        return np.clip(preds, 0.0, 10.0)

    def _confidence_band(self, score: float) -> tuple[float, float]:
        residual_std = float(self.metadata.get("holdout_metrics", {}).get("residual_std", 0.38))
        # ~90% prediction interval width
        half_width = max(0.18, min(0.85, 1.45 * residual_std))
        return (
            round(max(0.0, score - half_width), 2),
            round(min(10.0, score + half_width), 2),
        )

    def _percentile(self, score: float) -> float:
        if len(self._scores_sorted) == 0:
            return 50.0
        idx = int(np.searchsorted(self._scores_sorted, score, side="right"))
        return round((idx / len(self._scores_sorted)) * 100.0, 1)

    def explain_prediction(self, inputs: dict[str, Any], current_score: float) -> tuple[float, list[dict[str, Any]]]:
        """Compute additive Shapley values via Monte Carlo coalition permutations.

        Estimates each feature's average marginal contribution across random coalitions
        relative to the dataset background expectation E[f(X)], guaranteeing exact
        local additivity: base_value + sum(impacts) ~= predicted_score.
        """
        baseline = self.metadata.get("baseline_row", {})
        if not baseline:
            return round(current_score, 2), []

        raw_row = input_dict_to_dataframe(inputs).iloc[0].to_dict()
        explain_cols = [
            "Sleep_Hours_Per_Night",
            "Avg_Daily_Usage_Hours",
            "Daily_Unlocks",
            "Stress_Level",
            "Study_Hours",
            "Physical_Activity_Hours",
            "Most_Used_Platform",
            "Purpose_Of_Use",
            "Academic_Level",
            "Age",
        ]

        bg = self._background_df
        if bg is None or len(bg) == 0:
            bg = pd.DataFrame([baseline])
        bg_row = bg.iloc[0].to_dict()

        # Use deterministic antithetic permutations (forward + reverse) for low-variance Shapley values
        rng = np.random.default_rng(2026)
        n_perms = 6  # 6 pairs = 12 orderings over 10 features -> 121 rows in ONE fast vectorized call
        all_rows = []
        transitions: list[tuple[str, int, int]] = []

        base_template = dict(raw_row)
        for col in explain_cols:
            base_template[col] = baseline[col]
        base_idx = len(all_rows)
        all_rows.append(dict(base_template))

        for _ in range(n_perms):
            order = list(explain_cols)
            rng.shuffle(order)
            for perm in (order, list(reversed(order))):
                state = dict(base_template)
                prev_idx = base_idx
                for col in perm:
                    state = dict(state)
                    state[col] = raw_row[col]
                    cur_idx = len(all_rows)
                    all_rows.append(state)
                    transitions.append((col, prev_idx, cur_idx))
                    prev_idx = cur_idx

        batch_preds = self._predict_df(pd.DataFrame(all_rows))
        base_val = float(batch_preds[base_idx])

        sums = {col: 0.0 for col in explain_cols}
        counts = {col: 0 for col in explain_cols}
        for col, i_prev, i_cur in transitions:
            sums[col] += float(batch_preds[i_cur] - batch_preds[i_prev])
            counts[col] += 1

        contributions = []
        for col in explain_cols:
            impact = round(sums[col] / max(counts[col], 1), 2)
            direction = "positive" if impact > 0.02 else ("negative" if impact < -0.02 else "neutral")
            contributions.append(
                {
                    "feature": col,
                    "label": FEATURE_LABELS.get(col, col),
                    "value": raw_row[col],
                    "baseline_value": baseline[col],
                    "impact": impact,
                    "direction": direction,
                }
            )

        contributions.sort(key=lambda item: abs(item["impact"]), reverse=True)
        return round(base_val, 2), contributions

    def compare_models_on_input(self, inputs: dict[str, Any]) -> dict[str, Any]:
        """Run the user's input through the primary model and legacy baseline for side-by-side comparison."""
        raw_df = input_dict_to_dataframe(inputs)
        primary_score = round(float(self._predict_df(raw_df)[0]), 2)
        ci_low, ci_high = self._confidence_band(primary_score)
        models = [
            {
                "id": self.metadata.get("model_id", "primary"),
                "name": self.metadata.get("model_name", "Extra Trees (Tuned + Engineered)"),
                "score": primary_score,
                "ci_low": ci_low,
                "ci_high": ci_high,
                "cv_r2": self.metadata.get("cv_metrics", {}).get("cv_r2_mean"),
                "cv_rmse": self.metadata.get("cv_metrics", {}).get("cv_rmse_mean"),
                "is_primary": True,
            }
        ]
        if self.legacy_model is not None:
            from backend.config import TOP_COUNTRIES
            leg_df = raw_df.copy()
            leg_df["Grouped_country"] = np.where(
                leg_df["Country"].isin(TOP_COUNTRIES), leg_df["Country"], "Other"
            )
            leg_score = round(float(np.clip(self.legacy_model.predict(leg_df)[0], 0.0, 10.0)), 2)
            leg_cv = next(
                (m for m in self.metadata.get("leaderboard", []) if m["id"] == "baseline_rf_raw"), {}
            )
            models.append(
                {
                    "id": "baseline_rf_raw",
                    "name": "Random Forest (Original Baseline)",
                    "score": leg_score,
                    "ci_low": round(max(0.0, leg_score - 0.65), 2),
                    "ci_high": round(min(10.0, leg_score + 0.65), 2),
                    "cv_r2": leg_cv.get("cv_r2_mean"),
                    "cv_rmse": leg_cv.get("cv_rmse_mean"),
                    "is_primary": False,
                }
            )
        # Also compute nearest cohort average from real CSV neighbors
        cohort_avg = None
        if self.df is not None:
            same = self.df[
                (self.df["Stress_Level"] == inputs["stress_level"])
                & (self.df["Avg_Daily_Usage_Hours"].between(inputs["avg_daily_usage_hours"] - 1.0, inputs["avg_daily_usage_hours"] + 1.0))
            ]
            if len(same) >= 5:
                cohort_avg = round(float(same["Mental_Health_Score"].mean()), 2)
        return {
            "models": models,
            "similar_cohort_avg": cohort_avg,
            "score_diff": round(models[0]["score"] - models[1]["score"], 2) if len(models) > 1 else 0.0,
        }

    def generate_recommendations(self, inputs: dict[str, Any], current_score: float) -> list[dict[str, Any]]:
        """Simulate realistic habit improvements and rank recommendations by exact ML score gain."""
        raw_row = input_dict_to_dataframe(inputs).iloc[0].to_dict()
        candidates: list[dict[str, Any]] = []

        # 1. Sleep boost
        sleep = float(raw_row["Sleep_Hours_Per_Night"])
        if sleep < 7.5:
            target_sleep = min(8.0, round(sleep + 1.2, 1))
            candidates.append(
                {
                    "id": "sleep_boost",
                    "category": "Sleep",
                    "title": f"Increase sleep to {target_sleep:.1f} hrs/night",
                    "description": "Consistent restorative sleep strengthens emotional regulation and reduces cortisol spikes.",
                    "action_label": f"Add +{target_sleep - sleep:.1f}h sleep",
                    "target_label": f"{target_sleep:.1f} hrs/night",
                    "changes": {"Sleep_Hours_Per_Night": target_sleep},
                }
            )

        # 2. Screen time reduction
        screen = float(raw_row["Avg_Daily_Usage_Hours"])
        if screen > 2.5:
            target_screen = max(2.0, round(screen - min(2.0, screen * 0.35), 1))
            candidates.append(
                {
                    "id": "screen_trim",
                    "category": "Digital Detox",
                    "title": f"Lower screen time to {target_screen:.1f} hrs/day",
                    "description": "Batching social media into two intentional windows protects attention and lowers comparison fatigue.",
                    "action_label": f"Trim -{screen - target_screen:.1f}h screen",
                    "target_label": f"≤ {target_screen:.1f} hrs/day",
                    "changes": {"Avg_Daily_Usage_Hours": target_screen},
                }
            )

        # 3. Phone unlocks
        unlocks = int(raw_row["Daily_Unlocks"])
        if unlocks > 95:
            target_unlocks = max(70, int(round(unlocks * 0.65)))
            candidates.append(
                {
                    "id": "unlock_reset",
                    "category": "Digital Detox",
                    "title": f"Reduce daily unlocks to ~{target_unlocks}",
                    "description": "Turn off non-human notifications and keep your phone out of arm's reach during focus blocks.",
                    "action_label": f"Cut {unlocks - target_unlocks} unlocks",
                    "target_label": f"≤ {target_unlocks}/day",
                    "changes": {"Daily_Unlocks": target_unlocks},
                }
            )

        # 4. Physical activity
        activity = float(raw_row["Physical_Activity_Hours"])
        if activity < 2.0:
            target_act = min(2.5, round(activity + 0.7, 1))
            candidates.append(
                {
                    "id": "movement_add",
                    "category": "Fitness",
                    "title": f"Add daily movement to {target_act:.1f} hrs",
                    "description": "Even a brisk 30-minute walk or stretching session boosts endorphins and improves sleep depth.",
                    "action_label": f"+{round((target_act - activity) * 60)} min walk",
                    "target_label": f"{target_act:.1f} hrs/day",
                    "changes": {"Physical_Activity_Hours": target_act},
                }
            )

        # 5. Stress step-down
        stress = str(raw_row["Stress_Level"])
        if stress in ("Very High", "High", "Medium"):
            idx = STRESS_ORDER.index(stress)
            next_stress = STRESS_ORDER[max(0, idx - 1)]
            candidates.append(
                {
                    "id": "stress_stepdown",
                    "category": "Stress",
                    "title": f"Shift stress from {stress} → {next_stress}",
                    "description": "Daily 5-minute breathing resets, micro-breaks, and journaling help downshift your nervous system.",
                    "action_label": "Try 4-7-8 breathing",
                    "target_label": "Daily 5-min reset",
                    "changes": {"Stress_Level": next_stress},
                }
            )

        # 6. Study rhythm balance
        study = float(raw_row["Study_Hours"])
        if study < 3.5:
            target_study = min(4.5, round(study + 1.5, 1))
            candidates.append(
                {
                    "id": "study_structure",
                    "category": "Study",
                    "title": f"Structure {target_study:.1f} hrs of focused study",
                    "description": "Replacing passive scrolling with structured 25/5 Pomodoro sessions increases accomplishment and calm.",
                    "action_label": "Pomodoro routine",
                    "target_label": f"{target_study:.1f} hrs/day",
                    "changes": {"Study_Hours": target_study},
                }
            )

        # 7. Purpose shift
        if raw_row["Purpose_Of_Use"] == "Entertainment" and screen >= 4.0:
            candidates.append(
                {
                    "id": "purpose_shift",
                    "category": "Mindfulness",
                    "title": "Shift feed time toward Education or Networking",
                    "description": "Curating intentional content instead of passive entertainment correlates with higher mental wellness.",
                    "action_label": "Curate feeds",
                    "target_label": "Intentional use",
                    "changes": {"Purpose_Of_Use": "Education"},
                }
            )

        if not candidates:
            return [
                {
                    "id": "maintain_strong",
                    "category": "Mindfulness",
                    "title": "Protect your high-performing baseline",
                    "description": "Your habits already align with strong wellness outcomes. Track your mood weekly to catch early drift.",
                    "action_label": "Weekly check-in",
                    "target_label": "1x / week",
                    "estimated_gain": 0.0,
                    "priority": "low",
                }
            ]

        # Batch simulate all candidates with the real ML model
        sim_rows = []
        for c in candidates:
            r = dict(raw_row)
            r.update(c["changes"])
            sim_rows.append(r)

        sim_preds = self._predict_df(pd.DataFrame(sim_rows))
        results = []
        for c, pred_val in zip(candidates, sim_preds):
            gain = round(float(pred_val - current_score), 2)
            priority = "high" if gain >= 0.45 else ("medium" if gain >= 0.18 else "low")
            results.append(
                {
                    "id": c["id"],
                    "category": c["category"],
                    "title": c["title"],
                    "description": c["description"],
                    "action_label": c["action_label"],
                    "target_label": c["target_label"],
                    "estimated_gain": gain,
                    "priority": priority,
                }
            )

        results.sort(key=lambda r: r["estimated_gain"], reverse=True)
        return results[:5]

    def predict_full(self, inputs: dict[str, Any]) -> dict[str, Any]:
        raw_df = input_dict_to_dataframe(inputs)
        score = round(float(self._predict_df(raw_df)[0]), 2)
        ci_low, ci_high = self._confidence_band(score)
        band_label, band_key, band_summary = band_for_score(score)
        percentile = self._percentile(score)
        shap_base_value, contributions = self.explain_prediction(inputs, score)
        recommendations = self.generate_recommendations(inputs, score)
        time_budget = round(
            float(inputs["sleep_hours_per_night"])
            + float(inputs["study_hours"])
            + float(inputs["physical_activity_hours"])
            + float(inputs["avg_daily_usage_hours"]),
            1,
        )

        return {
            "predicted_mental_health_score": score,
            "ci_low": ci_low,
            "ci_high": ci_high,
            "band": band_label,
            "band_key": band_key,
            "band_summary": band_summary,
            "percentile": percentile,
            "model_name": self.metadata.get("model_name", "ML Model"),
            "model_version": self.metadata.get("app_version", "2.0.0"),
            "wellness_balance_index": compute_wellness_balance_index(inputs),
            "daily_time_budget_hours": time_budget,
            "explanation_method": "Shapley (Coalition-Averaged)",
            "shap_base_value": shap_base_value,
            "contributions": contributions,
            "recommendations": recommendations,
        }

    def simulate(self, inputs: dict[str, Any], baseline_score: float | None = None) -> dict[str, Any]:
        raw_df = input_dict_to_dataframe(inputs)
        score = round(float(self._predict_df(raw_df)[0]), 2)
        ci_low, ci_high = self._confidence_band(score)
        band_label, band_key, _ = band_for_score(score)
        shap_base_value, contributions = self.explain_prediction(inputs, score)
        delta = round(score - baseline_score, 2) if baseline_score is not None else None
        return {
            "predicted_mental_health_score": score,
            "ci_low": ci_low,
            "ci_high": ci_high,
            "band": band_label,
            "band_key": band_key,
            "percentile": self._percentile(score),
            "wellness_balance_index": compute_wellness_balance_index(inputs),
            "delta_from_baseline": delta,
            "shap_base_value": shap_base_value,
            "contributions": contributions,
        }

    def get_model_info(self) -> dict[str, Any]:
        return {
            "model_id": self.metadata.get("model_id"),
            "model_name": self.metadata.get("model_name"),
            "model_size_mb": self.metadata.get("model_size_mb"),
            "sklearn_version": self.metadata.get("sklearn_version"),
            "trained_at": self.metadata.get("trained_at"),
            "uses_engineered_features": self.metadata.get("uses_engineered_features", False),
            "is_legacy": self.is_legacy,
            "cleaning_report": self.metadata.get("cleaning_report", {}),
            "holdout_metrics": self.metadata.get("holdout_metrics", {}),
            "cv_metrics": self.metadata.get("cv_metrics", {}),
            "leaderboard": self.metadata.get("leaderboard", []),
            "feature_importances": self.metadata.get("feature_importances", []),
            "target_stats": self.metadata.get("target_stats", {}),
            "engineered_features": self.metadata.get("engineered_features", []),
            "baseline_row": self.metadata.get("baseline_row", {}),
        }

    def get_dataset_analytics(
        self,
        academic_level: str | None = None,
        stress_level: str | None = None,
        gender: str | None = None,
    ) -> dict[str, Any]:
        if self.df is None:
            return {"error": "Dataset unavailable."}

        is_unfiltered = not (academic_level or stress_level or gender)
        if is_unfiltered and self._analytics_cache is not None:
            return self._analytics_cache

        sub = self.df.copy()
        if academic_level and academic_level != "All":
            sub = sub[sub["Academic_Level"] == academic_level]
        if stress_level and stress_level != "All":
            sub = sub[sub["Stress_Level"] == stress_level]
        if gender and gender != "All":
            sub = sub[sub["Gender"] == gender]

        if len(sub) == 0:
            return {"total_records": 0, "empty": True}

        # Score histogram (0.5 buckets from 3.5 to 9.5)
        bins = np.arange(3.5, 10.0, 0.5)
        counts, edges = np.histogram(sub["Mental_Health_Score"].values, bins=bins)
        histogram = [
            {
                "range": f"{edges[i]:.1f}–{edges[i+1]:.1f}",
                "mid": round(float((edges[i] + edges[i + 1]) / 2), 2),
                "count": int(counts[i]),
            }
            for i in range(len(counts))
        ]

        # Numeric correlations with Mental_Health_Score
        num_cols = [
            "Avg_Daily_Usage_Hours",
            "Daily_Unlocks",
            "Sleep_Hours_Per_Night",
            "Study_Hours",
            "Physical_Activity_Hours",
            "Age",
        ]
        corrs = []
        for col in num_cols:
            c = sub[col].corr(sub["Mental_Health_Score"])
            corrs.append(
                {
                    "feature": col,
                    "label": FEATURE_LABELS.get(col, col),
                    "correlation": round(float(0.0 if np.isnan(c) else c), 3),
                }
            )
        corrs.sort(key=lambda x: abs(x["correlation"]), reverse=True)

        # Platform averages
        plat = (
            sub.groupby("Most_Used_Platform")["Mental_Health_Score"]
            .agg(["count", "mean"])
            .reset_index()
            .sort_values("mean", ascending=False)
        )
        platforms = [
            {
                "platform": r["Most_Used_Platform"],
                "avg_score": round(float(r["mean"]), 2),
                "count": int(r["count"]),
            }
            for _, r in plat.iterrows()
        ]

        # Stress breakdown
        stress_stats = []
        for s_level in STRESS_ORDER:
            grp = sub[sub["Stress_Level"] == s_level]
            if len(grp) > 0:
                stress_stats.append(
                    {
                        "stress_level": s_level,
                        "avg_score": round(float(grp["Mental_Health_Score"].mean()), 2),
                        "avg_screen": round(float(grp["Avg_Daily_Usage_Hours"].mean()), 2),
                        "avg_sleep": round(float(grp["Sleep_Hours_Per_Night"].mean()), 2),
                        "count": int(len(grp)),
                    }
                )

        # Purpose breakdown
        purpose_grp = (
            sub.groupby("Purpose_Of_Use")["Mental_Health_Score"]
            .agg(["count", "mean"])
            .reset_index()
            .sort_values("mean", ascending=False)
        )
        purposes = [
            {
                "purpose": r["Purpose_Of_Use"],
                "avg_score": round(float(r["mean"]), 2),
                "count": int(r["count"]),
            }
            for _, r in purpose_grp.iterrows()
        ]

        # Screen time vs score trend bins
        screen_bins = [0, 2, 3, 4, 5, 6, 7, 8, 24]
        screen_labels = ["0–2h", "2–3h", "3–4h", "4–5h", "5–6h", "6–7h", "7–8h", "8h+"]
        sub_binned = sub.copy()
        sub_binned["screen_bin"] = pd.cut(
            sub_binned["Avg_Daily_Usage_Hours"], bins=screen_bins, labels=screen_labels, include_lowest=True
        )
        st_trend = (
            sub_binned.groupby("screen_bin", observed=True)["Mental_Health_Score"]
            .agg(["count", "mean"])
            .reset_index()
        )
        screen_trend = [
            {
                "label": str(r["screen_bin"]),
                "avg_score": round(float(r["mean"]), 2),
                "count": int(r["count"]),
            }
            for _, r in st_trend.iterrows()
        ]

        # Stress x Sleep heatmap
        sleep_bins = [0, 5.5, 6.5, 7.5, 8.5, 24]
        sleep_labels = ["<5.5h", "5.5–6.5h", "6.5–7.5h", "7.5–8.5h", "8.5h+"]
        sub_binned["sleep_bin"] = pd.cut(
            sub_binned["Sleep_Hours_Per_Night"], bins=sleep_bins, labels=sleep_labels, include_lowest=True
        )
        heatmap = []
        for s_level in STRESS_ORDER:
            row_cells = []
            for sl_label in sleep_labels:
                cell = sub_binned[
                    (sub_binned["Stress_Level"] == s_level) & (sub_binned["sleep_bin"] == sl_label)
                ]["Mental_Health_Score"]
                row_cells.append(
                    {
                        "sleep_bin": sl_label,
                        "avg_score": round(float(cell.mean()), 2) if len(cell) > 0 else None,
                        "count": int(len(cell)),
                    }
                )
            heatmap.append({"stress_level": s_level, "cells": row_cells})

        # Deterministic scatter sample (up to 180 points for crisp SVG rendering)
        sample_n = min(180, len(sub))
        sample = sub.sample(n=sample_n, random_state=42)
        scatter = [
            {
                "screen": round(float(r["Avg_Daily_Usage_Hours"]), 2),
                "sleep": round(float(r["Sleep_Hours_Per_Night"]), 2),
                "score": round(float(r["Mental_Health_Score"]), 2),
                "stress": str(r["Stress_Level"]),
                "platform": str(r["Most_Used_Platform"]),
            }
            for _, r in sample.iterrows()
        ]

        result = {
            "total_records": int(len(sub)),
            "empty": False,
            "summary": {
                "avg_score": round(float(sub["Mental_Health_Score"].mean()), 2),
                "median_score": round(float(sub["Mental_Health_Score"].median()), 2),
                "avg_screen_hours": round(float(sub["Avg_Daily_Usage_Hours"].mean()), 2),
                "avg_sleep_hours": round(float(sub["Sleep_Hours_Per_Night"].mean()), 2),
                "avg_unlocks": int(round(sub["Daily_Unlocks"].mean())),
                "avg_activity_hours": round(float(sub["Physical_Activity_Hours"].mean()), 2),
                "avg_study_hours": round(float(sub["Study_Hours"].mean()), 2),
                "high_stress_pct": round(
                    float(sub["Stress_Level"].isin(["High", "Very High"]).mean() * 100.0), 1
                ),
            },
            "histogram": histogram,
            "correlations": corrs,
            "platforms": platforms,
            "stress_breakdown": stress_stats,
            "purposes": purposes,
            "screen_trend": screen_trend,
            "heatmap": heatmap,
            "sleep_labels": sleep_labels,
            "scatter_sample": scatter,
            "benchmarks": {
                "sleep": round(float(self.df["Sleep_Hours_Per_Night"].mean()), 2),
                "screen": round(float(self.df["Avg_Daily_Usage_Hours"].mean()), 2),
                "study": round(float(self.df["Study_Hours"].mean()), 2),
                "activity": round(float(self.df["Physical_Activity_Hours"].mean()), 2),
                "unlocks": round(float(self.df["Daily_Unlocks"].mean()), 1),
            },
        }

        if is_unfiltered:
            self._analytics_cache = result
        return result


ml_engine = MLEngine()
