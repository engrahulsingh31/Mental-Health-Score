"""Strict Pydantic v2 request and response schemas."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator


class StudentData(BaseModel):
    age: int = Field(..., ge=10, le=100, description="Age in years (10–100)")
    gender: Literal["Male", "Female"]
    country: str = Field(..., min_length=2, max_length=64)
    academic_level: Literal["Undergraduate", "Graduate", "High School"]
    most_used_platform: Literal[
        "Facebook",
        "LinkedIn",
        "Instagram",
        "Snapchat",
        "Twitter",
        "YouTube",
        "TikTok",
        "LINE",
        "KakaoTalk",
        "VKontakte",
        "WhatsApp",
        "WeChat",
    ]
    purpose_of_use: Literal["Networking", "Education", "Entertainment", "News"]
    avg_daily_usage_hours: float = Field(..., ge=0, le=24)
    daily_unlocks: int = Field(..., ge=0, le=2000)
    study_hours: float = Field(..., ge=0, le=24)
    physical_activity_hours: float = Field(..., ge=0, le=24)
    sleep_hours_per_night: float = Field(..., ge=0, le=24)
    stress_level: Literal["Medium", "Low", "Very High", "High"]

    @field_validator("country")
    @classmethod
    def sanitize_country(cls, v: str) -> str:
        cleaned = " ".join(v.strip().split())
        if not cleaned:
            raise ValueError("Country is required.")
        return cleaned


class FeatureContribution(BaseModel):
    feature: str
    label: str
    value: Any
    baseline_value: Any
    impact: float
    direction: Literal["positive", "negative", "neutral"]


class Recommendation(BaseModel):
    id: str
    category: str
    title: str
    description: str
    action_label: str
    target_label: str
    estimated_gain: float
    priority: Literal["high", "medium", "low"]


class PredictionResponse(BaseModel):
    id: int | None = None
    predicted_mental_health_score: float
    ci_low: float
    ci_high: float
    band: str
    band_key: Literal["strained", "balanced", "strong"]
    band_summary: str
    percentile: float
    model_name: str
    model_version: str
    wellness_balance_index: float
    daily_time_budget_hours: float
    explanation_method: str = "Shapley (Coalition-Averaged)"
    shap_base_value: float = 6.23
    contributions: list[FeatureContribution]
    recommendations: list[Recommendation]
    created_at: str | None = None


class SimulationResponse(BaseModel):
    predicted_mental_health_score: float
    ci_low: float
    ci_high: float
    band: str
    band_key: Literal["strained", "balanced", "strong"]
    percentile: float
    wellness_balance_index: float
    delta_from_baseline: float | None = None
    shap_base_value: float = 6.23
    contributions: list[FeatureContribution]


class MoodLogCreate(BaseModel):
    mood_score: int = Field(..., ge=1, le=5)
    energy_level: int = Field(..., ge=1, le=5)
    stress_tag: Literal["Low", "Medium", "High", "Very High"] = "Medium"
    emotions: list[str] = Field(default_factory=list, max_length=8)
    note: str = Field(default="", max_length=600)
    mood_date: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")

    @field_validator("emotions")
    @classmethod
    def sanitize_emotions(cls, v: list[str]) -> list[str]:
        return [e.strip()[:28] for e in v if e.strip()]


class JournalCreate(BaseModel):
    title: str = Field(..., min_length=1, max_length=120)
    content: str = Field(..., min_length=3, max_length=6000)
    prompt_used: str = Field(default="", max_length=240)
    tags: list[str] = Field(default_factory=list, max_length=8)

    @field_validator("tags")
    @classmethod
    def sanitize_tags(cls, v: list[str]) -> list[str]:
        return [t.strip().lower()[:24] for t in v if t.strip()]


class JournalUpdate(BaseModel):
    title: str = Field(..., min_length=1, max_length=120)
    content: str = Field(..., min_length=3, max_length=6000)
    tags: list[str] = Field(default_factory=list, max_length=8)

    @field_validator("tags")
    @classmethod
    def sanitize_tags(cls, v: list[str]) -> list[str]:
        return [t.strip().lower()[:24] for t in v if t.strip()]


class GoalCreate(BaseModel):
    title: str = Field(..., min_length=2, max_length=100)
    category: Literal["Sleep", "Digital Detox", "Fitness", "Study", "Mindfulness", "Stress", "Social"] = "Mindfulness"
    target_label: str = Field(default="Daily", min_length=1, max_length=40)


class GoalToggle(BaseModel):
    date: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")


class ChatRequest(BaseModel):
    session_id: str = Field(default="default", min_length=1, max_length=64, pattern=r"^[a-zA-Z0-9_-]+$")
    message: str = Field(..., min_length=1, max_length=1500)


class ThreadCreate(BaseModel):
    title: str = Field(default="New Conversation", min_length=1, max_length=80)


class RegisterRequest(BaseModel):
    name: str = Field(..., min_length=2, max_length=80)
    email: str = Field(..., min_length=5, max_length=120)
    password: str = Field(..., min_length=8, max_length=128)
    migrate_guest_data: bool = True

    @field_validator("email")
    @classmethod
    def validate_email(cls, v: str) -> str:
        clean = v.strip().lower()
        if "@" not in clean or "." not in clean.split("@")[-1]:
            raise ValueError("Enter a valid email address.")
        return clean


class LoginRequest(BaseModel):
    email: str = Field(..., min_length=5, max_length=120)
    password: str = Field(..., min_length=1, max_length=128)

    @field_validator("email")
    @classmethod
    def normalize_email(cls, v: str) -> str:
        return v.strip().lower()


class ProfileUpdateRequest(BaseModel):
    name: str = Field(..., min_length=2, max_length=80)
    focus_goal: str = Field(default="", max_length=120)
    sleep_target_hours: float = Field(default=7.5, ge=4.0, le=12.0)
    screen_limit_hours: float = Field(default=3.0, ge=0.5, le=12.0)
    academic_level: Literal["High School", "Undergraduate", "Graduate"] = "Undergraduate"
