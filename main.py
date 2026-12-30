"""Mansik AI — FastAPI Backend Entry Point (v2.1).

Includes authentication & private per-user data isolation, coalition-averaged
Shapley explainability, live multi-model comparison, mood pattern analytics,
multi-thread AI wellness coach, and downloadable Weekly PDF Wellness Reports.

Run:
    uvicorn main:app --port 2200 --reload
"""

from __future__ import annotations

import logging
import secrets
from contextlib import asynccontextmanager
from datetime import datetime, timezone

from fastapi import FastAPI, HTTPException, Query, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from backend.auth import (
    SESSION_COOKIE_NAME,
    SESSION_TTL_DAYS,
    extract_token_from_request,
)
from backend.chatbot import generate_chat_reply
from backend.config import (
    APP_NAME,
    APP_VERSION,
    CORS_ORIGINS,
    FRONTEND_DIR,
    GEMINI_API_KEY,
)
from backend.database import (
    authenticate_user,
    build_weekly_report_payload,
    clear_all_user_data,
    clear_chat_session,
    create_chat_thread,
    create_goal,
    create_journal_entry,
    create_mood_log,
    create_session,
    create_user,
    delete_goal,
    delete_journal_entry,
    delete_mood_log,
    delete_prediction,
    export_all_user_data,
    get_dashboard_summary,
    get_mood_patterns,
    get_user_by_session_token,
    init_db,
    list_chat_messages,
    list_chat_threads,
    list_goals,
    list_journal_entries,
    list_mood_logs,
    list_predictions,
    revoke_session_token,
    save_chat_message,
    save_prediction,
    toggle_goal_date,
    update_journal_entry,
    update_user_profile,
)
from backend.ml_engine import ml_engine
from backend.pdf_report import generate_weekly_pdf_report
from backend.schemas import (
    ChatRequest,
    GoalCreate,
    GoalToggle,
    JournalCreate,
    JournalUpdate,
    LoginRequest,
    MoodLogCreate,
    PredictionResponse,
    ProfileUpdateRequest,
    RegisterRequest,
    SimulationResponse,
    StudentData,
    ThreadCreate,
)
from backend.security import RateLimitMiddleware, SecurityHeadersMiddleware
from backend.sentiment import analyze_journal_text

logging.basicConfig(level=logging.INFO, format="%(asctime)s | %(levelname)s | %(message)s")
logger = logging.getLogger("mansik")


@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()
    ml_engine.load()
    logger.info(
        "%s v%s ready | Model: %s | Legacy compare: %s",
        APP_NAME,
        APP_VERSION,
        ml_engine.metadata.get("model_name"),
        ml_engine.legacy_model is not None,
    )
    yield


app = FastAPI(
    title=f"{APP_NAME} API",
    version="2.1.0",
    description="AI-powered Student Mental Health Score Predictor, Analytics & Private Wellness Platform",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type", "Accept", "Authorization"],
)
app.add_middleware(SecurityHeadersMiddleware)
app.add_middleware(RateLimitMiddleware)


@app.exception_handler(Exception)
async def global_exception_handler(_request: Request, exc: Exception):
    logger.exception("Unhandled server error: %s", exc)
    return JSONResponse(
        status_code=500,
        content={"detail": "An internal error occurred. Please try again."},
    )


def _get_current_user(request: Request) -> dict | None:
    token = extract_token_from_request(request)
    return get_user_by_session_token(token)


def _uid(request: Request) -> int:
    user = _get_current_user(request)
    return int(user["id"]) if user else 0


def _set_session_cookie(response: Response, token: str, request: Request) -> None:
    is_https = request.url.scheme == "https"
    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=token,
        httponly=True,
        samesite="lax",
        secure=is_https,
        max_age=SESSION_TTL_DAYS * 86400,
        path="/",
    )


# ---------------------------------------------------------
# Health & Metadata
# ---------------------------------------------------------
@app.get("/api/health")
def health():
    return {
        "status": "ok",
        "app": APP_NAME,
        "version": "2.1.0",
        "model_loaded": ml_engine.model is not None,
        "model_name": ml_engine.metadata.get("model_name"),
        "legacy_compare_available": ml_engine.legacy_model is not None,
        "dataset_loaded": ml_engine.df is not None,
        "ai_coach_mode": "gemini" if GEMINI_API_KEY else "mansik_local_coach",
    }


@app.get("/api/model/info")
def get_model_info():
    return ml_engine.get_model_info()


@app.get("/api/dashboard/summary")
def dashboard_summary(request: Request):
    return get_dashboard_summary(user_id=_uid(request))


# ---------------------------------------------------------
# User Management & Authentication
# ---------------------------------------------------------
@app.post("/api/auth/register", status_code=201)
def auth_register(payload: RegisterRequest, request: Request, response: Response):
    try:
        user = create_user(
            name=payload.name,
            email=payload.email,
            password=payload.password,
            migrate_guest=payload.migrate_guest_data,
        )
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc

    token, expires_at = create_session(user["id"])
    _set_session_cookie(response, token, request)
    return {"authenticated": True, "user": user, "expires_at": expires_at}


@app.post("/api/auth/login")
def auth_login(payload: LoginRequest, request: Request, response: Response):
    user = authenticate_user(payload.email, payload.password)
    if not user:
        raise HTTPException(status_code=401, detail="Invalid email or password.")
    token, expires_at = create_session(user["id"])
    _set_session_cookie(response, token, request)
    return {"authenticated": True, "user": user, "expires_at": expires_at}


@app.post("/api/auth/logout")
def auth_logout(request: Request, response: Response):
    token = extract_token_from_request(request)
    revoke_session_token(token)
    response.delete_cookie(key=SESSION_COOKIE_NAME, path="/")
    return {"authenticated": False, "logged_out": True}


@app.get("/api/auth/me")
def auth_me(request: Request):
    user = _get_current_user(request)
    return {"authenticated": user is not None, "user": user}


@app.put("/api/auth/profile")
def auth_update_profile(payload: ProfileUpdateRequest, request: Request):
    user = _get_current_user(request)
    if not user:
        raise HTTPException(status_code=401, detail="Please sign in to update your profile.")
    updated = update_user_profile(
        user_id=user["id"],
        name=payload.name,
        focus_goal=payload.focus_goal,
        sleep_target_hours=payload.sleep_target_hours,
        screen_limit_hours=payload.screen_limit_hours,
        academic_level=payload.academic_level,
    )
    if not updated:
        raise HTTPException(status_code=404, detail="User not found.")
    return {"user": updated}


# ---------------------------------------------------------
# Prediction, Shapley Explanations & Model Comparison
# ---------------------------------------------------------
def _run_and_persist_prediction(data: StudentData, user_id: int) -> PredictionResponse:
    inputs = data.model_dump()
    result = ml_engine.predict_full(inputs)
    saved = save_prediction(
        inputs=inputs,
        score=result["predicted_mental_health_score"],
        ci_low=result["ci_low"],
        ci_high=result["ci_high"],
        band=result["band"],
        model_version=result["model_version"],
        shap_base_value=result["shap_base_value"],
        contributions=result["contributions"],
        recommendations=result["recommendations"],
        user_id=user_id,
    )
    result["id"] = saved["id"]
    result["created_at"] = saved["created_at"]
    return PredictionResponse(**result)


@app.post("/predict", response_model=PredictionResponse)
def predict_legacy(data: StudentData, request: Request):
    return _run_and_persist_prediction(data, _uid(request))


@app.post("/api/predict", response_model=PredictionResponse)
def predict_api(data: StudentData, request: Request):
    return _run_and_persist_prediction(data, _uid(request))


@app.post("/api/predict/compare")
def predict_compare(data: StudentData):
    return ml_engine.compare_models_on_input(data.model_dump())


@app.post("/api/simulate", response_model=SimulationResponse)
def simulate(data: StudentData, baseline_score: float | None = Query(default=None, ge=0, le=10)):
    result = ml_engine.simulate(data.model_dump(), baseline_score=baseline_score)
    return SimulationResponse(**result)


@app.get("/api/predictions")
def get_predictions(request: Request, limit: int = Query(default=40, ge=1, le=200)):
    return {"items": list_predictions(limit=limit, user_id=_uid(request))}


@app.delete("/api/predictions/{prediction_id}")
def remove_prediction(prediction_id: int, request: Request):
    if not delete_prediction(prediction_id, user_id=_uid(request)):
        raise HTTPException(status_code=404, detail="Prediction not found.")
    return {"deleted": True, "id": prediction_id}


# ---------------------------------------------------------
# Dataset Analytics (100% real CSV insights)
# ---------------------------------------------------------
@app.get("/api/analytics/overview")
def analytics_overview(
    academic_level: str | None = Query(default=None),
    stress_level: str | None = Query(default=None),
    gender: str | None = Query(default=None),
):
    return ml_engine.get_dataset_analytics(
        academic_level=academic_level,
        stress_level=stress_level,
        gender=gender,
    )


# ---------------------------------------------------------
# Mood Tracker & Patterns
# ---------------------------------------------------------
@app.get("/api/moods")
def get_moods(request: Request, limit: int = Query(default=120, ge=1, le=365)):
    return {"items": list_mood_logs(limit=limit, user_id=_uid(request))}


@app.get("/api/moods/patterns")
def mood_patterns(request: Request):
    return get_mood_patterns(user_id=_uid(request))


@app.post("/api/moods", status_code=201)
def add_mood(payload: MoodLogCreate, request: Request):
    return create_mood_log(
        mood_score=payload.mood_score,
        energy_level=payload.energy_level,
        stress_tag=payload.stress_tag,
        emotions=payload.emotions,
        note=payload.note,
        mood_date=payload.mood_date,
        user_id=_uid(request),
    )


@app.delete("/api/moods/{mood_id}")
def remove_mood(mood_id: int, request: Request):
    if not delete_mood_log(mood_id, user_id=_uid(request)):
        raise HTTPException(status_code=404, detail="Mood log not found.")
    return {"deleted": True, "id": mood_id}


# ---------------------------------------------------------
# Daily Journal + Sentiment Analysis
# ---------------------------------------------------------
@app.get("/api/journals")
def get_journals(
    request: Request,
    search: str = Query(default="", max_length=120),
    limit: int = Query(default=100, ge=1, le=200),
):
    return {"items": list_journal_entries(search=search, limit=limit, user_id=_uid(request))}


@app.post("/api/journals", status_code=201)
def add_journal(payload: JournalCreate, request: Request):
    analysis = analyze_journal_text(payload.content)
    return create_journal_entry(
        title=payload.title,
        content=payload.content,
        prompt_used=payload.prompt_used,
        sentiment_score=analysis["sentiment_score"],
        sentiment_label=analysis["sentiment_label"],
        reflection=analysis["reflection"],
        tags=payload.tags,
        word_count=analysis["word_count"],
        user_id=_uid(request),
    )


@app.put("/api/journals/{entry_id}")
def edit_journal(entry_id: int, payload: JournalUpdate, request: Request):
    analysis = analyze_journal_text(payload.content)
    updated = update_journal_entry(
        entry_id=entry_id,
        title=payload.title,
        content=payload.content,
        sentiment_score=analysis["sentiment_score"],
        sentiment_label=analysis["sentiment_label"],
        reflection=analysis["reflection"],
        tags=payload.tags,
        word_count=analysis["word_count"],
        user_id=_uid(request),
    )
    if not updated:
        raise HTTPException(status_code=404, detail="Journal entry not found.")
    return updated


@app.delete("/api/journals/{entry_id}")
def remove_journal(entry_id: int, request: Request):
    if not delete_journal_entry(entry_id, user_id=_uid(request)):
        raise HTTPException(status_code=404, detail="Journal entry not found.")
    return {"deleted": True, "id": entry_id}


# ---------------------------------------------------------
# Wellness Goals / Habit Tracker
# ---------------------------------------------------------
@app.get("/api/goals")
def get_goals(request: Request):
    return {"items": list_goals(user_id=_uid(request))}


@app.post("/api/goals", status_code=201)
def add_goal(payload: GoalCreate, request: Request):
    return create_goal(
        title=payload.title,
        category=payload.category,
        target_label=payload.target_label,
        user_id=_uid(request),
    )


@app.post("/api/goals/{goal_id}/toggle")
def toggle_goal(goal_id: int, request: Request, payload: GoalToggle | None = None):
    date_str = payload.date if payload else None
    updated = toggle_goal_date(goal_id=goal_id, date_str=date_str, user_id=_uid(request))
    if not updated:
        raise HTTPException(status_code=404, detail="Goal not found.")
    return updated


@app.delete("/api/goals/{goal_id}")
def remove_goal(goal_id: int, request: Request):
    if not delete_goal(goal_id, user_id=_uid(request)):
        raise HTTPException(status_code=404, detail="Goal not found.")
    return {"deleted": True, "id": goal_id}


# ---------------------------------------------------------
# AI Wellness Coach (Multi-Thread + Context-Aware)
# ---------------------------------------------------------
@app.get("/api/chat/threads")
def chat_threads(request: Request):
    return {"threads": list_chat_threads(user_id=_uid(request))}


@app.post("/api/chat/threads", status_code=201)
def chat_new_thread(payload: ThreadCreate, request: Request):
    sid = f"t_{secrets.token_hex(6)}"
    return create_chat_thread(session_id=sid, title=payload.title, user_id=_uid(request))


@app.get("/api/chat/history")
def chat_history(request: Request, session_id: str = Query(default="default", pattern=r"^[a-zA-Z0-9_-]+$")):
    return {"session_id": session_id, "messages": list_chat_messages(session_id=session_id, user_id=_uid(request))}


@app.post("/api/chat")
def chat_send(payload: ChatRequest, request: Request):
    uid = _uid(request)
    user_msg = save_chat_message(session_id=payload.session_id, role="user", content=payload.message.strip(), user_id=uid)
    reply_data = generate_chat_reply(payload.message.strip(), user_id=uid)
    assistant_msg = save_chat_message(
        session_id=payload.session_id,
        role="assistant",
        content=reply_data["content"],
        intent=reply_data["intent"],
        actions=reply_data["actions"],
        safety_flag=reply_data["safety_flag"],
        user_id=uid,
    )
    return {
        "user_message": user_msg,
        "assistant_message": assistant_msg,
        "source": reply_data["source"],
    }


@app.delete("/api/chat/history")
def chat_clear(request: Request, session_id: str = Query(default="default", pattern=r"^[a-zA-Z0-9_-]+$")):
    clear_chat_session(session_id=session_id, user_id=_uid(request))
    return {"cleared": True, "session_id": session_id}


# ---------------------------------------------------------
# Weekly PDF Wellness Reports
# ---------------------------------------------------------
@app.get("/api/reports/weekly/pdf")
def weekly_pdf_report(request: Request):
    user = _get_current_user(request)
    uid = int(user["id"]) if user else 0
    user_name = user["name"] if user else "Guest Wellness Member"
    report_data = build_weekly_report_payload(user_id=uid, user_name=user_name)
    pdf_bytes = generate_weekly_pdf_report(report_data)
    date_tag = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="mansik-weekly-report-{date_tag}.pdf"',
            "Cache-Control": "no-store",
        },
    )


# ---------------------------------------------------------
# Data Export & Privacy Reset
# ---------------------------------------------------------
@app.get("/api/export")
def export_data(request: Request):
    return export_all_user_data(user_id=_uid(request))


@app.delete("/api/data/reset")
def reset_data(request: Request):
    counts = clear_all_user_data(user_id=_uid(request))
    return {"reset": True, "deleted_counts": counts}


# ---------------------------------------------------------
# Frontend Static Hosting
# ---------------------------------------------------------
if FRONTEND_DIR.exists():
    app.mount("/static", StaticFiles(directory=str(FRONTEND_DIR)), name="static")


@app.get("/")
def serve_index():
    index_file = FRONTEND_DIR / "index.html"
    if index_file.exists():
        return FileResponse(str(index_file))
    return {"app": APP_NAME, "version": "2.1.0", "message": "Mansik AI API is running."}
