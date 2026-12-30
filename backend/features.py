"""Reusable feature engineering and preprocessing definitions.

Keeping feature engineering as a pure DataFrame transformation avoids custom
pickle classes so serialized sklearn pipelines stay portable across versions.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from backend.config import TOP_COUNTRIES

RAW_NUMERIC_COLS = [
    "Age",
    "Avg_Daily_Usage_Hours",
    "Daily_Unlocks",
    "Study_Hours",
    "Physical_Activity_Hours",
    "Sleep_Hours_Per_Night",
]

ENGINEERED_NUMERIC_COLS = [
    "Screen_To_Sleep_Ratio",
    "Screen_To_Study_Ratio",
    "Unlocks_Per_Usage_Hour",
    "Active_Recovery_Score",
    "Wellness_Balance_Index",
    "Stress_Numeric",
]

ORDINAL_COLS = ["Stress_Level"]
NOMINAL_COLS = [
    "Gender",
    "Academic_Level",
    "Most_Used_Platform",
    "Purpose_Of_Use",
    "Grouped_country",
]

STRESS_MAP = {
    "Low": 0.0,
    "Medium": 1.0,
    "High": 2.0,
    "Very High": 3.0,
}

# Human-readable labels for explainability UI
FEATURE_LABELS = {
    "Age": "Age",
    "Gender": "Gender",
    "Academic_Level": "Academic Level",
    "Most_Used_Platform": "Primary Platform",
    "Purpose_Of_Use": "Usage Purpose",
    "Country": "Country",
    "Avg_Daily_Usage_Hours": "Daily Screen Time",
    "Daily_Unlocks": "Phone Unlocks",
    "Study_Hours": "Study Hours",
    "Physical_Activity_Hours": "Physical Activity",
    "Sleep_Hours_Per_Night": "Nightly Sleep",
    "Stress_Level": "Stress Level",
}

MODIFIABLE_FEATURES = [
    "Sleep_Hours_Per_Night",
    "Avg_Daily_Usage_Hours",
    "Daily_Unlocks",
    "Study_Hours",
    "Physical_Activity_Hours",
    "Stress_Level",
    "Purpose_Of_Use",
    "Most_Used_Platform",
]


def clean_training_dataframe(df: pd.DataFrame) -> tuple[pd.DataFrame, dict]:
    """Clean raw CSV dataset and return (cleaned_df, cleaning_report)."""
    initial_rows = len(df)
    dup_count = int(df.duplicated().sum())
    cleaned = df.drop_duplicates().copy()

    neg_activity = int((cleaned["Physical_Activity_Hours"] < 0).sum())
    cleaned["Physical_Activity_Hours"] = cleaned["Physical_Activity_Hours"].clip(lower=0.0, upper=24.0)

    cleaned["Avg_Daily_Usage_Hours"] = cleaned["Avg_Daily_Usage_Hours"].clip(lower=0.0, upper=24.0)
    cleaned["Study_Hours"] = cleaned["Study_Hours"].clip(lower=0.0, upper=24.0)
    cleaned["Sleep_Hours_Per_Night"] = cleaned["Sleep_Hours_Per_Night"].clip(lower=0.0, upper=24.0)
    cleaned["Daily_Unlocks"] = cleaned["Daily_Unlocks"].clip(lower=0).round().astype(int)
    cleaned["Age"] = cleaned["Age"].clip(lower=10, upper=100).round().astype(int)
    cleaned["Mental_Health_Score"] = cleaned["Mental_Health_Score"].clip(lower=0.0, upper=10.0)

    # Trim whitespace on string columns
    for col in ["Gender", "Country", "Academic_Level", "Most_Used_Platform", "Purpose_Of_Use", "Stress_Level"]:
        cleaned[col] = cleaned[col].astype(str).str.strip()

    report = {
        "initial_rows": initial_rows,
        "final_rows": len(cleaned),
        "duplicates_removed": dup_count,
        "negative_activity_clipped": neg_activity,
        "missing_values": int(cleaned.isna().sum().sum()),
    }
    return cleaned.reset_index(drop=True), report


def build_feature_frame(df: pd.DataFrame) -> pd.DataFrame:
    """Create all engineered and grouped features from raw input columns."""
    out = df.copy()

    out["Grouped_country"] = np.where(
        out["Country"].isin(TOP_COUNTRIES), out["Country"], "Other"
    )
    out["Stress_Numeric"] = out["Stress_Level"].map(STRESS_MAP).fillna(1.5).astype(float)

    sleep = out["Sleep_Hours_Per_Night"].astype(float).clip(lower=0.0)
    screen = out["Avg_Daily_Usage_Hours"].astype(float).clip(lower=0.0)
    study = out["Study_Hours"].astype(float).clip(lower=0.0)
    activity = out["Physical_Activity_Hours"].astype(float).clip(lower=0.0)
    unlocks = out["Daily_Unlocks"].astype(float).clip(lower=0.0)

    # Safe ratios (no div-by-zero)
    out["Screen_To_Sleep_Ratio"] = screen / (sleep + 1.0)
    out["Screen_To_Study_Ratio"] = screen / (study + 1.0)
    out["Unlocks_Per_Usage_Hour"] = unlocks / (screen + 0.5)

    # Composite domain indicators
    out["Active_Recovery_Score"] = (sleep * 0.55) + (activity * 1.15) - (out["Stress_Numeric"] * 0.7)
    out["Wellness_Balance_Index"] = (
        (sleep / 8.0) * 0.30
        + (np.clip(activity, 0, 3.0) / 2.0) * 0.20
        + (np.clip(study, 0, 8.0) / 5.0) * 0.15
        + (1.0 - np.clip(screen, 0, 10.0) / 10.0) * 0.20
        + (1.0 - out["Stress_Numeric"] / 3.0) * 0.15
    ) * 10.0

    # Keep only model-expected columns in deterministic order
    cols = RAW_NUMERIC_COLS + ENGINEERED_NUMERIC_COLS + ORDINAL_COLS + NOMINAL_COLS
    return out[cols]


def input_dict_to_dataframe(payload: dict) -> pd.DataFrame:
    """Convert an API payload dict (snake_case) to raw dataset schema DataFrame."""
    return pd.DataFrame(
        [
            {
                "Age": int(payload["age"]),
                "Gender": str(payload["gender"]),
                "Country": str(payload["country"]).strip(),
                "Academic_Level": str(payload["academic_level"]),
                "Most_Used_Platform": str(payload["most_used_platform"]),
                "Purpose_Of_Use": str(payload["purpose_of_use"]),
                "Avg_Daily_Usage_Hours": float(payload["avg_daily_usage_hours"]),
                "Daily_Unlocks": int(payload["daily_unlocks"]),
                "Study_Hours": float(payload["study_hours"]),
                "Physical_Activity_Hours": float(payload["physical_activity_hours"]),
                "Sleep_Hours_Per_Night": float(payload["sleep_hours_per_night"]),
                "Stress_Level": str(payload["stress_level"]),
            }
        ]
    )
