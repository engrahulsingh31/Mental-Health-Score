"""SQLite database layer with user accounts, sessions, WAL mode, and automatic migration."""

from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from typing import Any, Iterator

from backend.auth import generate_session_token, hash_password, hash_session_token, verify_password
from backend.config import DB_PATH

MOOD_LABELS = {1: "Struggling", 2: "Low", 3: "Okay", 4: "Good", 5: "Thriving"}
WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def _ensure_column(conn: sqlite3.Connection, table: str, column: str, definition: str) -> None:
    cols = {row["name"] for row in conn.execute(f"PRAGMA table_info({table})").fetchall()}
    if column not in cols:
        conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")


def init_db() -> None:
    """Create database directory, tables, indexes, and migrate older schemas safely."""
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    with get_connection() as conn:
        conn.executescript(
            """
            PRAGMA journal_mode = WAL;
            PRAGMA foreign_keys = ON;

            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                email TEXT NOT NULL UNIQUE,
                password_hash TEXT NOT NULL,
                focus_goal TEXT NOT NULL DEFAULT 'Build balanced daily habits',
                sleep_target_hours REAL NOT NULL DEFAULT 7.5,
                screen_limit_hours REAL NOT NULL DEFAULT 3.0,
                academic_level TEXT NOT NULL DEFAULT 'Undergraduate',
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS sessions (
                token_hash TEXT PRIMARY KEY,
                user_id INTEGER NOT NULL,
                created_at TEXT NOT NULL,
                expires_at TEXT NOT NULL,
                FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
            );
            CREATE INDEX IF NOT EXISTS idx_sessions_user ON sessions(user_id);

            CREATE TABLE IF NOT EXISTS predictions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL,
                age INTEGER NOT NULL,
                gender TEXT NOT NULL,
                country TEXT NOT NULL,
                academic_level TEXT NOT NULL,
                most_used_platform TEXT NOT NULL,
                purpose_of_use TEXT NOT NULL,
                avg_daily_usage_hours REAL NOT NULL,
                daily_unlocks INTEGER NOT NULL,
                study_hours REAL NOT NULL,
                physical_activity_hours REAL NOT NULL,
                sleep_hours_per_night REAL NOT NULL,
                stress_level TEXT NOT NULL,
                predicted_score REAL NOT NULL,
                ci_low REAL NOT NULL,
                ci_high REAL NOT NULL,
                band TEXT NOT NULL,
                model_version TEXT NOT NULL,
                contributions_json TEXT NOT NULL,
                recommendations_json TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS mood_logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL,
                mood_date TEXT NOT NULL,
                mood_score INTEGER NOT NULL CHECK(mood_score BETWEEN 1 AND 5),
                mood_label TEXT NOT NULL,
                energy_level INTEGER NOT NULL CHECK(energy_level BETWEEN 1 AND 5),
                stress_tag TEXT NOT NULL,
                emotions_json TEXT NOT NULL,
                note TEXT NOT NULL DEFAULT ''
            );

            CREATE TABLE IF NOT EXISTS journal_entries (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                title TEXT NOT NULL,
                content TEXT NOT NULL,
                prompt_used TEXT NOT NULL DEFAULT '',
                sentiment_score REAL NOT NULL,
                sentiment_label TEXT NOT NULL,
                reflection TEXT NOT NULL DEFAULT '',
                tags_json TEXT NOT NULL,
                word_count INTEGER NOT NULL
            );

            CREATE TABLE IF NOT EXISTS chat_threads (
                session_id TEXT NOT NULL,
                user_id INTEGER NOT NULL DEFAULT 0,
                title TEXT NOT NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                PRIMARY KEY (session_id, user_id)
            );

            CREATE TABLE IF NOT EXISTS chat_messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL DEFAULT 0,
                session_id TEXT NOT NULL,
                role TEXT NOT NULL CHECK(role IN ('user', 'assistant')),
                content TEXT NOT NULL,
                intent TEXT NOT NULL DEFAULT 'general',
                actions_json TEXT NOT NULL DEFAULT '[]',
                safety_flag INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS wellness_goals (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL DEFAULT 0,
                title TEXT NOT NULL,
                category TEXT NOT NULL,
                target_label TEXT NOT NULL,
                completed_dates_json TEXT NOT NULL DEFAULT '[]',
                created_at TEXT NOT NULL
            );
            """
        )
        # Safe upgrade for existing v1/v2 DBs created before auth was added
        for tbl in ["predictions", "mood_logs", "journal_entries", "chat_messages", "wellness_goals"]:
            _ensure_column(conn, tbl, "user_id", "INTEGER NOT NULL DEFAULT 0")
        _ensure_column(conn, "predictions", "shap_base_value", "REAL NOT NULL DEFAULT 6.23")

        conn.executescript(
            """
            CREATE INDEX IF NOT EXISTS idx_predictions_user_time ON predictions(user_id, created_at DESC);
            CREATE INDEX IF NOT EXISTS idx_mood_logs_user_date ON mood_logs(user_id, mood_date DESC, id DESC);
            CREATE INDEX IF NOT EXISTS idx_journal_user_time ON journal_entries(user_id, created_at DESC);
            CREATE INDEX IF NOT EXISTS idx_chat_user_session ON chat_messages(user_id, session_id, id ASC);
            CREATE INDEX IF NOT EXISTS idx_goals_user_time ON wellness_goals(user_id, created_at DESC);
            """
        )


@contextmanager
def get_connection() -> Iterator[sqlite3.Connection]:
    conn = sqlite3.connect(str(DB_PATH), timeout=10.0)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


# ---------------------------------------------------------
# Users & Sessions
# ---------------------------------------------------------
def _row_to_user(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "id": row["id"],
        "name": row["name"],
        "email": row["email"],
        "focus_goal": row["focus_goal"],
        "sleep_target_hours": row["sleep_target_hours"],
        "screen_limit_hours": row["screen_limit_hours"],
        "academic_level": row["academic_level"],
        "created_at": row["created_at"],
    }


def create_user(name: str, email: str, password: str, migrate_guest: bool = True) -> dict[str, Any]:
    email_clean = email.strip().lower()
    pw_hash = hash_password(password)
    now = utc_now_iso()
    with get_connection() as conn:
        exists = conn.execute("SELECT id FROM users WHERE email = ?", (email_clean,)).fetchone()
        if exists:
            raise ValueError("An account with this email already exists.")
        cur = conn.execute(
            """
            INSERT INTO users (name, email, password_hash, created_at)
            VALUES (?, ?, ?, ?)
            """,
            (name.strip(), email_clean, pw_hash, now),
        )
        user_id = int(cur.lastrowid)
        if migrate_guest:
            for tbl in ["predictions", "mood_logs", "journal_entries", "chat_messages", "wellness_goals"]:
                conn.execute(f"UPDATE {tbl} SET user_id = ? WHERE user_id = 0", (user_id,))
            conn.execute("UPDATE chat_threads SET user_id = ? WHERE user_id = 0", (user_id,))
        row = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
        return _row_to_user(row)


def authenticate_user(email: str, password: str) -> dict[str, Any] | None:
    email_clean = email.strip().lower()
    with get_connection() as conn:
        row = conn.execute("SELECT * FROM users WHERE email = ?", (email_clean,)).fetchone()
        if not row:
            return None
        if not verify_password(password, row["password_hash"]):
            return None
        return _row_to_user(row)


def create_session(user_id: int) -> tuple[str, str]:
    raw_token, token_hash, expires_at = generate_session_token()
    now = utc_now_iso()
    with get_connection() as conn:
        conn.execute(
            "INSERT INTO sessions (token_hash, user_id, created_at, expires_at) VALUES (?, ?, ?, ?)",
            (token_hash, user_id, now, expires_at),
        )
        # Opportunistically purge expired sessions
        conn.execute("DELETE FROM sessions WHERE expires_at < ?", (now,))
    return raw_token, expires_at


def get_user_by_session_token(raw_token: str | None) -> dict[str, Any] | None:
    if not raw_token:
        return None
    token_hash = hash_session_token(raw_token)
    now = utc_now_iso()
    with get_connection() as conn:
        row = conn.execute(
            """
            SELECT u.* FROM sessions s
            JOIN users u ON u.id = s.user_id
            WHERE s.token_hash = ? AND s.expires_at >= ?
            """,
            (token_hash, now),
        ).fetchone()
        return _row_to_user(row) if row else None


def revoke_session_token(raw_token: str | None) -> None:
    if not raw_token:
        return
    with get_connection() as conn:
        conn.execute("DELETE FROM sessions WHERE token_hash = ?", (hash_session_token(raw_token),))


def update_user_profile(
    user_id: int,
    name: str,
    focus_goal: str,
    sleep_target_hours: float,
    screen_limit_hours: float,
    academic_level: str,
) -> dict[str, Any] | None:
    with get_connection() as conn:
        cur = conn.execute(
            """
            UPDATE users
            SET name = ?, focus_goal = ?, sleep_target_hours = ?, screen_limit_hours = ?, academic_level = ?
            WHERE id = ?
            """,
            (name.strip(), focus_goal.strip(), sleep_target_hours, screen_limit_hours, academic_level, user_id),
        )
        if cur.rowcount == 0:
            return None
        row = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
        return _row_to_user(row)


# ---------------------------------------------------------
# Predictions
# ---------------------------------------------------------
def _row_to_prediction(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "id": row["id"],
        "created_at": row["created_at"],
        "inputs": {
            "age": row["age"],
            "gender": row["gender"],
            "country": row["country"],
            "academic_level": row["academic_level"],
            "most_used_platform": row["most_used_platform"],
            "purpose_of_use": row["purpose_of_use"],
            "avg_daily_usage_hours": row["avg_daily_usage_hours"],
            "daily_unlocks": row["daily_unlocks"],
            "study_hours": row["study_hours"],
            "physical_activity_hours": row["physical_activity_hours"],
            "sleep_hours_per_night": row["sleep_hours_per_night"],
            "stress_level": row["stress_level"],
        },
        "predicted_mental_health_score": row["predicted_score"],
        "ci_low": row["ci_low"],
        "ci_high": row["ci_high"],
        "band": row["band"],
        "model_version": row["model_version"],
        "shap_base_value": row["shap_base_value"] if "shap_base_value" in row.keys() else 6.23,
        "contributions": json.loads(row["contributions_json"]),
        "recommendations": json.loads(row["recommendations_json"]),
    }


def save_prediction(
    inputs: dict[str, Any],
    score: float,
    ci_low: float,
    ci_high: float,
    band: str,
    model_version: str,
    contributions: list[dict[str, Any]],
    recommendations: list[dict[str, Any]],
    user_id: int = 0,
    shap_base_value: float = 6.23,
) -> dict[str, Any]:
    created_at = utc_now_iso()
    with get_connection() as conn:
        cur = conn.execute(
            """
            INSERT INTO predictions (
                user_id, created_at, age, gender, country, academic_level,
                most_used_platform, purpose_of_use, avg_daily_usage_hours,
                daily_unlocks, study_hours, physical_activity_hours,
                sleep_hours_per_night, stress_level, predicted_score,
                ci_low, ci_high, band, model_version, shap_base_value,
                contributions_json, recommendations_json
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                user_id,
                created_at,
                int(inputs["age"]),
                str(inputs["gender"]),
                str(inputs["country"]),
                str(inputs["academic_level"]),
                str(inputs["most_used_platform"]),
                str(inputs["purpose_of_use"]),
                float(inputs["avg_daily_usage_hours"]),
                int(inputs["daily_unlocks"]),
                float(inputs["study_hours"]),
                float(inputs["physical_activity_hours"]),
                float(inputs["sleep_hours_per_night"]),
                str(inputs["stress_level"]),
                float(score),
                float(ci_low),
                float(ci_high),
                band,
                model_version,
                float(shap_base_value),
                json.dumps(contributions),
                json.dumps(recommendations),
            ),
        )
        row = conn.execute("SELECT * FROM predictions WHERE id = ?", (cur.lastrowid,)).fetchone()
        return _row_to_prediction(row)


def list_predictions(limit: int = 50, user_id: int = 0) -> list[dict[str, Any]]:
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT * FROM predictions WHERE user_id = ? ORDER BY id DESC LIMIT ?",
            (user_id, min(max(limit, 1), 200)),
        ).fetchall()
        return [_row_to_prediction(r) for r in rows]


def delete_prediction(prediction_id: int, user_id: int = 0) -> bool:
    with get_connection() as conn:
        cur = conn.execute("DELETE FROM predictions WHERE id = ? AND user_id = ?", (prediction_id, user_id))
        return cur.rowcount > 0


# ---------------------------------------------------------
# Mood logs & Mood Analytics
# ---------------------------------------------------------
def _row_to_mood(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "id": row["id"],
        "created_at": row["created_at"],
        "mood_date": row["mood_date"],
        "mood_score": row["mood_score"],
        "mood_label": row["mood_label"],
        "energy_level": row["energy_level"],
        "stress_tag": row["stress_tag"],
        "emotions": json.loads(row["emotions_json"]),
        "note": row["note"],
    }


def create_mood_log(
    mood_score: int,
    energy_level: int,
    stress_tag: str,
    emotions: list[str],
    note: str = "",
    mood_date: str | None = None,
    user_id: int = 0,
) -> dict[str, Any]:
    now = utc_now_iso()
    date_str = mood_date or now[:10]
    label = MOOD_LABELS.get(mood_score, "Okay")
    with get_connection() as conn:
        cur = conn.execute(
            """
            INSERT INTO mood_logs (user_id, created_at, mood_date, mood_score, mood_label, energy_level, stress_tag, emotions_json, note)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (user_id, now, date_str, mood_score, label, energy_level, stress_tag, json.dumps(emotions), note.strip()),
        )
        row = conn.execute("SELECT * FROM mood_logs WHERE id = ?", (cur.lastrowid,)).fetchone()
        return _row_to_mood(row)


def list_mood_logs(limit: int = 120, user_id: int = 0) -> list[dict[str, Any]]:
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT * FROM mood_logs WHERE user_id = ? ORDER BY mood_date DESC, id DESC LIMIT ?",
            (user_id, min(max(limit, 1), 365)),
        ).fetchall()
        return [_row_to_mood(r) for r in rows]


def delete_mood_log(mood_id: int, user_id: int = 0) -> bool:
    with get_connection() as conn:
        cur = conn.execute("DELETE FROM mood_logs WHERE id = ? AND user_id = ?", (mood_id, user_id))
        return cur.rowcount > 0


def get_mood_patterns(user_id: int = 0) -> dict[str, Any]:
    """Compute real weekday averages, week-over-week trends, and mood patterns."""
    logs = list_mood_logs(limit=240, user_id=user_id)
    today = datetime.now(timezone.utc).date()
    week_start = today - timedelta(days=6)
    prev_start = today - timedelta(days=13)
    prev_end = today - timedelta(days=7)

    this_week = []
    prev_week = []
    by_weekday: dict[int, list[dict[str, Any]]] = {i: [] for i in range(7)}
    by_stress: dict[str, list[int]] = {}
    emotion_counts: dict[str, int] = {}

    for log in logs:
        try:
            d = datetime.strptime(log["mood_date"], "%Y-%m-%d").date()
        except ValueError:
            continue
        if week_start <= d <= today:
            this_week.append(log)
        elif prev_start <= d <= prev_end:
            prev_week.append(log)
        by_weekday[d.weekday()].append(log)
        by_stress.setdefault(log["stress_tag"], []).append(log["mood_score"])
        for e in log["emotions"]:
            emotion_counts[e] = emotion_counts.get(e, 0) + 1

    avg_this = round(sum(x["mood_score"] for x in this_week) / len(this_week), 2) if this_week else None
    avg_prev = round(sum(x["mood_score"] for x in prev_week) / len(prev_week), 2) if prev_week else None
    wow_delta = round(avg_this - avg_prev, 2) if (avg_this is not None and avg_prev is not None) else None

    weekday_stats = []
    for i, label in enumerate(WEEKDAYS):
        grp = by_weekday[i]
        weekday_stats.append(
            {
                "day": label,
                "avg_mood": round(sum(x["mood_score"] for x in grp) / len(grp), 2) if grp else 0.0,
                "avg_energy": round(sum(x["energy_level"] for x in grp) / len(grp), 2) if grp else 0.0,
                "count": len(grp),
            }
        )

    populated = [w for w in weekday_stats if w["count"] > 0]
    best_day = max(populated, key=lambda w: w["avg_mood"])["day"] if populated else None
    toughest_day = min(populated, key=lambda w: w["avg_mood"])["day"] if populated else None
    top_emotion = max(emotion_counts.items(), key=lambda kv: kv[1])[0] if emotion_counts else None

    stress_mood = [
        {"stress_level": k, "avg_mood": round(sum(v) / len(v), 2), "count": len(v)}
        for k, v in by_stress.items()
    ]

    # Daily 7-day bar series for weekly chart / PDF report
    daily_7d = []
    for offset in range(6, -1, -1):
        d = today - timedelta(days=offset)
        iso = d.isoformat()
        day_logs = [x for x in this_week if x["mood_date"] == iso]
        daily_7d.append(
            {
                "date": iso,
                "label": WEEKDAYS[d.weekday()],
                "mood": round(sum(x["mood_score"] for x in day_logs) / len(day_logs), 2) if day_logs else None,
                "energy": round(sum(x["energy_level"] for x in day_logs) / len(day_logs), 2) if day_logs else None,
                "count": len(day_logs),
            }
        )

    return {
        "total_logs": len(logs),
        "this_week_count": len(this_week),
        "avg_mood_7d": avg_this,
        "avg_mood_prev_7d": avg_prev,
        "wow_delta": wow_delta,
        "best_day": best_day,
        "toughest_day": toughest_day,
        "top_emotion": top_emotion,
        "weekday_averages": weekday_stats,
        "stress_mood_map": stress_mood,
        "daily_7d": daily_7d,
        "top_emotions": sorted(
            [{"emotion": k, "count": v} for k, v in emotion_counts.items()],
            key=lambda x: x["count"],
            reverse=True,
        )[:6],
    }


# ---------------------------------------------------------
# Journal entries
# ---------------------------------------------------------
def _row_to_journal(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "id": row["id"],
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
        "title": row["title"],
        "content": row["content"],
        "prompt_used": row["prompt_used"],
        "sentiment_score": row["sentiment_score"],
        "sentiment_label": row["sentiment_label"],
        "reflection": row["reflection"],
        "tags": json.loads(row["tags_json"]),
        "word_count": row["word_count"],
    }


def create_journal_entry(
    title: str,
    content: str,
    prompt_used: str,
    sentiment_score: float,
    sentiment_label: str,
    reflection: str,
    tags: list[str],
    word_count: int,
    user_id: int = 0,
) -> dict[str, Any]:
    now = utc_now_iso()
    with get_connection() as conn:
        cur = conn.execute(
            """
            INSERT INTO journal_entries (
                user_id, created_at, updated_at, title, content, prompt_used,
                sentiment_score, sentiment_label, reflection, tags_json, word_count
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (user_id, now, now, title.strip(), content.strip(), prompt_used.strip(), sentiment_score, sentiment_label, reflection, json.dumps(tags), word_count),
        )
        row = conn.execute("SELECT * FROM journal_entries WHERE id = ?", (cur.lastrowid,)).fetchone()
        return _row_to_journal(row)


def update_journal_entry(
    entry_id: int,
    title: str,
    content: str,
    sentiment_score: float,
    sentiment_label: str,
    reflection: str,
    tags: list[str],
    word_count: int,
    user_id: int = 0,
) -> dict[str, Any] | None:
    now = utc_now_iso()
    with get_connection() as conn:
        cur = conn.execute(
            """
            UPDATE journal_entries
            SET updated_at = ?, title = ?, content = ?, sentiment_score = ?,
                sentiment_label = ?, reflection = ?, tags_json = ?, word_count = ?
            WHERE id = ? AND user_id = ?
            """,
            (now, title.strip(), content.strip(), sentiment_score, sentiment_label, reflection, json.dumps(tags), word_count, entry_id, user_id),
        )
        if cur.rowcount == 0:
            return None
        row = conn.execute("SELECT * FROM journal_entries WHERE id = ?", (entry_id,)).fetchone()
        return _row_to_journal(row)


def list_journal_entries(search: str = "", limit: int = 100, user_id: int = 0) -> list[dict[str, Any]]:
    with get_connection() as conn:
        if search.strip():
            pattern = f"%{search.strip()}%"
            rows = conn.execute(
                """
                SELECT * FROM journal_entries
                WHERE user_id = ? AND (title LIKE ? OR content LIKE ? OR tags_json LIKE ?)
                ORDER BY id DESC LIMIT ?
                """,
                (user_id, pattern, pattern, pattern, min(max(limit, 1), 200)),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM journal_entries WHERE user_id = ? ORDER BY id DESC LIMIT ?",
                (user_id, min(max(limit, 1), 200)),
            ).fetchall()
        return [_row_to_journal(r) for r in rows]


def delete_journal_entry(entry_id: int, user_id: int = 0) -> bool:
    with get_connection() as conn:
        cur = conn.execute("DELETE FROM journal_entries WHERE id = ? AND user_id = ?", (entry_id, user_id))
        return cur.rowcount > 0


# ---------------------------------------------------------
# Chat Threads & Messages
# ---------------------------------------------------------
def _ensure_thread(conn: sqlite3.Connection, session_id: str, user_id: int, seed_title: str = "New Conversation") -> None:
    now = utc_now_iso()
    existing = conn.execute(
        "SELECT session_id FROM chat_threads WHERE session_id = ? AND user_id = ?",
        (session_id, user_id),
    ).fetchone()
    if not existing:
        conn.execute(
            "INSERT INTO chat_threads (session_id, user_id, title, created_at, updated_at) VALUES (?, ?, ?, ?, ?)",
            (session_id, user_id, seed_title[:60], now, now),
        )
    else:
        conn.execute(
            "UPDATE chat_threads SET updated_at = ? WHERE session_id = ? AND user_id = ?",
            (now, session_id, user_id),
        )


def create_chat_thread(session_id: str, title: str = "New Conversation", user_id: int = 0) -> dict[str, Any]:
    now = utc_now_iso()
    with get_connection() as conn:
        conn.execute(
            """
            INSERT OR REPLACE INTO chat_threads (session_id, user_id, title, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (session_id, user_id, title.strip()[:60] or "New Conversation", now, now),
        )
        return {"session_id": session_id, "title": title.strip()[:60], "created_at": now, "updated_at": now, "message_count": 0}


def list_chat_threads(user_id: int = 0) -> list[dict[str, Any]]:
    with get_connection() as conn:
        rows = conn.execute(
            """
            SELECT t.session_id, t.title, t.created_at, t.updated_at,
                   COUNT(m.id) AS message_count
            FROM chat_threads t
            LEFT JOIN chat_messages m ON m.session_id = t.session_id AND m.user_id = t.user_id
            WHERE t.user_id = ?
            GROUP BY t.session_id, t.user_id
            ORDER BY t.updated_at DESC
            LIMIT 30
            """,
            (user_id,),
        ).fetchall()
        return [dict(r) for r in rows]


def save_chat_message(
    session_id: str,
    role: str,
    content: str,
    intent: str = "general",
    actions: list[dict[str, Any]] | None = None,
    safety_flag: bool = False,
    user_id: int = 0,
) -> dict[str, Any]:
    now = utc_now_iso()
    actions_list = actions or []
    with get_connection() as conn:
        seed_title = (content.strip()[:42] + ("…" if len(content.strip()) > 42 else "")) if role == "user" else "Wellness Chat"
        _ensure_thread(conn, session_id, user_id, seed_title=seed_title)
        if role == "user":
            cnt = conn.execute(
                "SELECT COUNT(*) AS c FROM chat_messages WHERE session_id = ? AND user_id = ? AND role = 'user'",
                (session_id, user_id),
            ).fetchone()["c"]
            if cnt == 0:
                conn.execute(
                    "UPDATE chat_threads SET title = ? WHERE session_id = ? AND user_id = ?",
                    (seed_title, session_id, user_id),
                )
        cur = conn.execute(
            """
            INSERT INTO chat_messages (user_id, session_id, role, content, intent, actions_json, safety_flag, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (user_id, session_id, role, content, intent, json.dumps(actions_list), 1 if safety_flag else 0, now),
        )
        return {
            "id": cur.lastrowid,
            "session_id": session_id,
            "role": role,
            "content": content,
            "intent": intent,
            "actions": actions_list,
            "safety_flag": safety_flag,
            "created_at": now,
        }


def list_chat_messages(session_id: str, limit: int = 80, user_id: int = 0) -> list[dict[str, Any]]:
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT * FROM chat_messages WHERE user_id = ? AND session_id = ? ORDER BY id ASC LIMIT ?",
            (user_id, session_id, min(max(limit, 1), 200)),
        ).fetchall()
        return [
            {
                "id": r["id"],
                "session_id": r["session_id"],
                "role": r["role"],
                "content": r["content"],
                "intent": r["intent"],
                "actions": json.loads(r["actions_json"]),
                "safety_flag": bool(r["safety_flag"]),
                "created_at": r["created_at"],
            }
            for r in rows
        ]


def clear_chat_session(session_id: str, user_id: int = 0) -> None:
    with get_connection() as conn:
        conn.execute("DELETE FROM chat_messages WHERE session_id = ? AND user_id = ?", (session_id, user_id))
        conn.execute("DELETE FROM chat_threads WHERE session_id = ? AND user_id = ?", (session_id, user_id))


# ---------------------------------------------------------
# Wellness Goals
# ---------------------------------------------------------
def compute_streak(dates: list[str]) -> int:
    if not dates:
        return 0
    date_set = set(dates)
    today = datetime.now(timezone.utc).date()
    streak = 0
    cursor = today if today.isoformat() in date_set else today - timedelta(days=1)
    while cursor.isoformat() in date_set:
        streak += 1
        cursor -= timedelta(days=1)
    return streak


def _row_to_goal(row: sqlite3.Row) -> dict[str, Any]:
    dates = sorted(set(json.loads(row["completed_dates_json"])))
    today_iso = datetime.now(timezone.utc).date().isoformat()
    return {
        "id": row["id"],
        "title": row["title"],
        "category": row["category"],
        "target_label": row["target_label"],
        "completed_dates": dates,
        "completed_today": today_iso in dates,
        "streak": compute_streak(dates),
        "total_completions": len(dates),
        "created_at": row["created_at"],
    }


def create_goal(title: str, category: str, target_label: str, user_id: int = 0) -> dict[str, Any]:
    now = utc_now_iso()
    with get_connection() as conn:
        cur = conn.execute(
            """
            INSERT INTO wellness_goals (user_id, title, category, target_label, completed_dates_json, created_at)
            VALUES (?, ?, ?, ?, '[]', ?)
            """,
            (user_id, title.strip(), category.strip(), target_label.strip(), now),
        )
        row = conn.execute("SELECT * FROM wellness_goals WHERE id = ?", (cur.lastrowid,)).fetchone()
        return _row_to_goal(row)


def list_goals(user_id: int = 0) -> list[dict[str, Any]]:
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT * FROM wellness_goals WHERE user_id = ? ORDER BY id DESC", (user_id,)
        ).fetchall()
        return [_row_to_goal(r) for r in rows]


def toggle_goal_date(goal_id: int, date_str: str | None = None, user_id: int = 0) -> dict[str, Any] | None:
    target_date = date_str or datetime.now(timezone.utc).date().isoformat()
    with get_connection() as conn:
        row = conn.execute("SELECT * FROM wellness_goals WHERE id = ? AND user_id = ?", (goal_id, user_id)).fetchone()
        if not row:
            return None
        dates = set(json.loads(row["completed_dates_json"]))
        if target_date in dates:
            dates.remove(target_date)
        else:
            dates.add(target_date)
        conn.execute(
            "UPDATE wellness_goals SET completed_dates_json = ? WHERE id = ? AND user_id = ?",
            (json.dumps(sorted(dates)), goal_id, user_id),
        )
        updated = conn.execute("SELECT * FROM wellness_goals WHERE id = ?", (goal_id,)).fetchone()
        return _row_to_goal(updated)


def delete_goal(goal_id: int, user_id: int = 0) -> bool:
    with get_connection() as conn:
        cur = conn.execute("DELETE FROM wellness_goals WHERE id = ? AND user_id = ?", (goal_id, user_id))
        return cur.rowcount > 0


# ---------------------------------------------------------
# Personal Insights, Dashboard Summary & Weekly Report Data
# ---------------------------------------------------------
def _build_personal_insights(
    latest_pred: dict[str, Any] | None,
    mood_patterns: dict[str, Any],
    journals: list[dict[str, Any]],
    goals: list[dict[str, Any]],
) -> list[dict[str, str]]:
    insights: list[dict[str, str]] = []
    if latest_pred:
        neg = [c for c in latest_pred["contributions"] if c["impact"] < -0.15]
        pos = [c for c in latest_pred["contributions"] if c["impact"] > 0.15]
        if neg:
            top = neg[0]
            insights.append(
                {
                    "kind": "warning",
                    "title": f"Biggest score drag: {top['label']}",
                    "detail": f"Your {top['label'].lower()} ({top['value']}) is shifting your ML score by {top['impact']:+.2f} pts relative to the baseline.",
                }
            )
        if pos:
            top = pos[0]
            insights.append(
                {
                    "kind": "positive",
                    "title": f"Strongest protector: {top['label']}",
                    "detail": f"Keep it up—your {top['label'].lower()} ({top['value']}) adds {top['impact']:+.2f} pts to your wellness signal.",
                }
            )
    if mood_patterns.get("wow_delta") is not None:
        delta = mood_patterns["wow_delta"]
        direction = "up" if delta > 0 else ("down" if delta < 0 else "steady")
        insights.append(
            {
                "kind": "positive" if delta >= 0 else "warning",
                "title": f"Weekly mood is {direction} ({delta:+.2f}/5)",
                "detail": f"This week averages {mood_patterns['avg_mood_7d']:.2f}/5 compared with {mood_patterns['avg_mood_prev_7d']:.2f}/5 last week.",
            }
        )
    if mood_patterns.get("best_day"):
        insights.append(
            {
                "kind": "info",
                "title": f"Brightest day of week: {mood_patterns['best_day']}",
                "detail": f"Based on your check-ins, you tend to feel best on {mood_patterns['best_day']}"
                + (f" and lowest on {mood_patterns['toughest_day']}." if mood_patterns.get("toughest_day") and mood_patterns["toughest_day"] != mood_patterns["best_day"] else "."),
            }
        )
    if journals:
        recent_sent = sum(j["sentiment_score"] for j in journals[:7]) / min(len(journals), 7)
        tone = "optimistic & steady" if recent_sent >= 0.12 else ("heavy / strained" if recent_sent <= -0.12 else "reflective & balanced")
        insights.append(
            {
                "kind": "info",
                "title": f"Journal tone looks {tone}",
                "detail": f"Your latest {min(len(journals), 7)} entry/entries average {recent_sent:+.2f} sentiment polarity.",
            }
        )
    if goals:
        done = sum(1 for g in goals if g["completed_today"])
        if done == len(goals):
            insights.append(
                {
                    "kind": "positive",
                    "title": "All daily wellness goals complete!",
                    "detail": f"You finished {done}/{len(goals)} goals today—consistency builds lasting resilience.",
                }
            )
    return insights[:5]


def get_dashboard_summary(user_id: int = 0) -> dict[str, Any]:
    predictions = list_predictions(limit=60, user_id=user_id)
    moods = list_mood_logs(limit=90, user_id=user_id)
    journals = list_journal_entries(limit=90, user_id=user_id)
    goals = list_goals(user_id=user_id)
    mood_patterns = get_mood_patterns(user_id=user_id)

    latest_pred = predictions[0] if predictions else None
    avg_pred = round(sum(p["predicted_mental_health_score"] for p in predictions) / len(predictions), 2) if predictions else None
    score_delta = None
    if len(predictions) >= 2:
        score_delta = round(
            predictions[0]["predicted_mental_health_score"] - predictions[1]["predicted_mental_health_score"], 2
        )

    latest_mood = moods[0] if moods else None
    avg_mood = round(sum(m["mood_score"] for m in moods[:14]) / len(moods[:14]), 2) if moods else None

    journal_dates = [j["created_at"][:10] for j in journals]
    journal_streak = compute_streak(journal_dates)
    avg_sentiment = (
        round(sum(j["sentiment_score"] for j in journals[:14]) / len(journals[:14]), 2)
        if journals
        else None
    )

    goals_completed_today = sum(1 for g in goals if g["completed_today"])
    best_goal_streak = max((g["streak"] for g in goals), default=0)

    # Progress summary (last 7 days)
    today = datetime.now(timezone.utc).date()
    cutoff_7d = (today - timedelta(days=6)).isoformat()
    preds_7d = sum(1 for p in predictions if p["created_at"][:10] >= cutoff_7d)
    journals_7d = [j for j in journals if j["created_at"][:10] >= cutoff_7d]
    words_7d = sum(j["word_count"] for j in journals_7d)
    goal_checkins_7d = sum(
        sum(1 for dt in g["completed_dates"] if dt >= cutoff_7d) for g in goals
    )

    # Recent activity feed
    activity: list[dict[str, Any]] = []
    for p in predictions[:5]:
        activity.append(
            {
                "type": "prediction",
                "title": f"Mental Health Score: {p['predicted_mental_health_score']:.2f}/10",
                "subtitle": p["band"],
                "timestamp": p["created_at"],
            }
        )
    for m in moods[:5]:
        activity.append(
            {
                "type": "mood",
                "title": f"Mood check-in: {m['mood_label']} ({m['mood_score']}/5)",
                "subtitle": f"Energy {m['energy_level']}/5 · {m['stress_tag']} stress",
                "timestamp": m["created_at"],
            }
        )
    for j in journals[:5]:
        activity.append(
            {
                "type": "journal",
                "title": f"Journal: {j['title']}",
                "subtitle": f"{j['sentiment_label']} · {j['word_count']} words",
                "timestamp": j["created_at"],
            }
        )
    activity.sort(key=lambda a: a["timestamp"], reverse=True)

    personal_insights = _build_personal_insights(latest_pred, mood_patterns, journals, goals)

    return {
        "counts": {
            "predictions": len(predictions),
            "mood_logs": len(moods),
            "journal_entries": len(journals),
            "goals": len(goals),
            "goals_completed_today": goals_completed_today,
        },
        "progress_7d": {
            "predictions": preds_7d,
            "mood_logs": mood_patterns["this_week_count"],
            "journal_entries": len(journals_7d),
            "journal_words": words_7d,
            "goal_checkins": goal_checkins_7d,
            "mood_wow_delta": mood_patterns["wow_delta"],
        },
        "personal_insights": personal_insights,
        "latest_prediction": latest_pred,
        "avg_prediction_score": avg_pred,
        "score_delta": score_delta,
        "latest_mood": latest_mood,
        "avg_mood_14d": avg_mood,
        "journal_streak": journal_streak,
        "avg_sentiment_14d": avg_sentiment,
        "best_goal_streak": best_goal_streak,
        "top_emotions": mood_patterns["top_emotions"],
        "mood_patterns": mood_patterns,
        "prediction_trend": [
            {
                "id": p["id"],
                "date": p["created_at"],
                "score": p["predicted_mental_health_score"],
                "band": p["band"],
            }
            for p in reversed(predictions[:20])
        ],
        "mood_trend": [
            {
                "date": m["mood_date"],
                "mood_score": m["mood_score"],
                "energy_level": m["energy_level"],
                "mood_label": m["mood_label"],
            }
            for m in reversed(moods[:20])
        ],
        "recent_activity": activity[:8],
    }


def build_weekly_report_payload(user_id: int = 0, user_name: str = "Wellness Member") -> dict[str, Any]:
    summary = get_dashboard_summary(user_id=user_id)
    goals = list_goals(user_id=user_id)
    latest_pred = summary["latest_prediction"]
    today = datetime.now(timezone.utc).date()
    start = today - timedelta(days=6)
    mp = summary["mood_patterns"]
    p7 = summary["progress_7d"]

    kpis = [
        {
            "label": "LATEST ML SCORE",
            "value": f"{latest_pred['predicted_mental_health_score']:.2f}/10" if latest_pred else "N/A",
            "sub": latest_pred["band"] if latest_pred else "No check yet",
        },
        {
            "label": "7-DAY AVG MOOD",
            "value": f"{mp['avg_mood_7d']:.1f}/5" if mp["avg_mood_7d"] is not None else "N/A",
            "sub": f"{mp['wow_delta']:+.2f} vs last wk" if mp["wow_delta"] is not None else f"{p7['mood_logs']} check-ins",
        },
        {
            "label": "JOURNAL STREAK",
            "value": f"{summary['journal_streak']} days",
            "sub": f"{p7['journal_words']} words this wk",
        },
        {
            "label": "HABIT CHECK-INS",
            "value": str(p7["goal_checkins"]),
            "sub": f"{summary['counts']['goals_completed_today']}/{summary['counts']['goals']} done today",
        },
    ]

    return {
        "user_name": user_name,
        "period_label": f"{start.isoformat()} to {today.isoformat()}",
        "kpis": kpis,
        "daily_mood_series": mp["daily_7d"],
        "insights": summary["personal_insights"],
        "contributions": latest_pred["contributions"] if latest_pred else [],
        "recommendations": latest_pred["recommendations"] if latest_pred else [],
        "mood_patterns": mp,
        "journal_streak": summary["journal_streak"],
        "goals": goals,
    }


def export_all_user_data(user_id: int = 0) -> dict[str, Any]:
    return {
        "exported_at": utc_now_iso(),
        "predictions": list_predictions(limit=200, user_id=user_id),
        "mood_logs": list_mood_logs(limit=365, user_id=user_id),
        "journal_entries": list_journal_entries(limit=200, user_id=user_id),
        "wellness_goals": list_goals(user_id=user_id),
        "chat_threads": list_chat_threads(user_id=user_id),
    }


def clear_all_user_data(user_id: int = 0) -> dict[str, int]:
    with get_connection() as conn:
        counts = {}
        for table in ["predictions", "mood_logs", "journal_entries", "chat_messages", "chat_threads", "wellness_goals"]:
            cur = conn.execute(f"DELETE FROM {table} WHERE user_id = ?", (user_id,))
            counts[table] = cur.rowcount
        return counts
