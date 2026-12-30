"""Application configuration loaded from environment variables with safe defaults."""

from __future__ import annotations

import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
MODELS_DIR = BASE_DIR / "models"
FRONTEND_DIR = BASE_DIR / "frontend"

DATASET_PATH = BASE_DIR / "Student Social Media And Mental Health Impact.csv"
MODEL_PATH = MODELS_DIR / "best_model.joblib"
MODEL_METADATA_PATH = MODELS_DIR / "model_metadata.json"
LEGACY_MODEL_PATH = BASE_DIR / "Mental_Health_Model.pkl"
DB_PATH = Path(os.getenv("MANSIK_DB_PATH", str(DATA_DIR / "mansik.db")))

APP_NAME = "Mansik AI"
APP_VERSION = "2.0.0"

# CORS: comma-separated origins; defaults to permissive localhost for dev convenience.
_raw_origins = os.getenv("MANSIK_CORS_ORIGINS", "")
CORS_ORIGINS: list[str] = (
    [o.strip() for o in _raw_origins.split(",") if o.strip()]
    if _raw_origins.strip()
    else [
        "http://127.0.0.1:2200",
        "http://localhost:2200",
        "http://127.0.0.1:8000",
        "http://localhost:8000",
        "http://127.0.0.1:5500",
        "http://localhost:5500",
    ]
)

# Rate limiting (sliding window per IP)
RATE_LIMIT_REQUESTS = int(os.getenv("MANSIK_RATE_LIMIT_REQUESTS", "120"))
RATE_LIMIT_WINDOW_SECONDS = int(os.getenv("MANSIK_RATE_LIMIT_WINDOW", "60"))

# Optional external LLM key for enhanced AI Wellness Coach responses.
# When unset, the built-in evidence-based conversational engine handles all chats seamlessly.
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "").strip()
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "").strip()

TOP_COUNTRIES = [
    "Other",
    "India",
    "USA",
    "Canada",
    "Australia",
    "UK",
    "Germany",
    "Mexico",
    "Turkey",
    "France",
]

STRESS_ORDER = ["Low", "Medium", "High", "Very High"]
PLATFORMS = [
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
PURPOSES = ["Networking", "Education", "Entertainment", "News"]
ACADEMIC_LEVELS = ["High School", "Undergraduate", "Graduate"]
GENDERS = ["Male", "Female"]
