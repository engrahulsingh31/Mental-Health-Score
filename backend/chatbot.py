"""Context-aware AI Mental Wellness Coach.

Uses real user state from SQLite (latest prediction, mood logs, journal sentiment,
active goals) to craft grounded, empathetic guidance. Supports optional external LLM
integration via GEMINI_API_KEY, with a comprehensive evidence-based built-in engine
so it works reliably with zero external dependencies or API keys.
"""

from __future__ import annotations

import json
import re
import urllib.error
import urllib.request
from typing import Any

from backend.config import GEMINI_API_KEY
from backend.database import get_dashboard_summary

CRISIS_PATTERNS = [
    r"\bsuicid(e|al)\b",
    r"\bkill myself\b",
    r"\bend my life\b",
    r"\bself[- ]?harm\b",
    r"\bhurt myself\b",
    r"\bwant to die\b",
    r"\bdon'?t want to live\b",
    r"\bno reason to live\b",
]


def is_crisis_message(text: str) -> bool:
    lower = text.lower()
    return any(re.search(pat, lower) for pat in CRISIS_PATTERNS)


def _format_user_context(summary: dict[str, Any]) -> str:
    parts = []
    latest_pred = summary.get("latest_prediction")
    if latest_pred:
        inp = latest_pred["inputs"]
        parts.append(
            f"Latest predicted mental health score: {latest_pred['predicted_mental_health_score']:.2f}/10 "
            f"({latest_pred['band']}), sleep {inp['sleep_hours_per_night']}h, "
            f"screen {inp['avg_daily_usage_hours']}h, unlocks {inp['daily_unlocks']}, "
            f"study {inp['study_hours']}h, activity {inp['physical_activity_hours']}h, "
            f"stress {inp['stress_level']}."
        )
        neg = [c for c in latest_pred["contributions"] if c["impact"] < -0.1][:2]
        if neg:
            parts.append("Top score drags: " + ", ".join(f"{c['label']} ({c['impact']:+.2f})" for c in neg) + ".")
    latest_mood = summary.get("latest_mood")
    if latest_mood:
        parts.append(
            f"Latest mood check-in: {latest_mood['mood_label']} ({latest_mood['mood_score']}/5), "
            f"energy {latest_mood['energy_level']}/5, stress {latest_mood['stress_tag']}."
        )
    if summary.get("journal_streak", 0) > 0:
        parts.append(f"Journal streak: {summary['journal_streak']} day(s).")
    if summary["counts"]["goals"] > 0:
        parts.append(
            f"Goals completed today: {summary['counts']['goals_completed_today']}/{summary['counts']['goals']}."
        )
    return " ".join(parts) if parts else "No personal logs recorded yet."


def _call_gemini_if_configured(message: str, summary: dict[str, Any]) -> str | None:
    if not GEMINI_API_KEY:
        return None
    context_str = _format_user_context(summary)
    system_prompt = (
        "You are Mansik AI, a warm, evidence-based student mental wellness coach (not a doctor or therapist). "
        "Keep answers concise (2–4 short paragraphs or crisp bullets), empathetic, practical, and tailored to the user's real metrics below. "
        "Never diagnose medical conditions.\n\nUser Wellness Context:\n" + context_str
    )
    url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.0-flash:generateContent?key={GEMINI_API_KEY}"
    body = json.dumps(
        {
            "contents": [
                {"role": "user", "parts": [{"text": system_prompt + "\n\nUser message: " + message}]}
            ],
            "generationConfig": {"temperature": 0.65, "maxOutputTokens": 450},
        }
    ).encode("utf-8")
    req = urllib.request.Request(url, data=body, headers={"Content-Type": "application/json"}, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=12) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
            candidates = payload.get("candidates", [])
            if candidates:
                parts = candidates[0].get("content", {}).get("parts", [])
                text = "".join(p.get("text", "") for p in parts).strip()
                if text:
                    return text
    except (urllib.error.URLError, TimeoutError, KeyError, json.JSONDecodeError):
        return None
    return None


def _local_wellness_reply(message: str, summary: dict[str, Any]) -> tuple[str, str, list[dict[str, str]]]:
    msg = message.lower().strip()
    pred = summary.get("latest_prediction")
    mood = summary.get("latest_mood")

    # 1. Score / improvement analysis
    if any(k in msg for k in ["score", "result", "predict", "improve", "boost", "raise", "lower", "why"]):
        if pred:
            score = pred["predicted_mental_health_score"]
            recs = pred.get("recommendations", [])
            neg = [c for c in pred.get("contributions", []) if c["impact"] < -0.08][:3]
            lines = [
                f"Your latest predicted signal is **{score:.2f}/10 ({pred['band']})**."
            ]
            if neg:
                drag_txt = ", ".join(f"**{c['label']}** ({c['impact']:+.2f} pts)" for c in neg)
                lines.append(f"The biggest factors pulling your score down right now are: {drag_txt}.")
            if recs:
                lines.append("\n**Highest-leverage next steps (estimated by the ML model):**")
                for r in recs[:3]:
                    gain = f"+{r['estimated_gain']:.2f} pts" if r["estimated_gain"] > 0 else "Maintenance"
                    lines.append(f"- **{r['title']}** — {gain}")
            lines.append("\nWant to test exact combinations? Open the **Predictor** and drag the What-If sliders.")
            return (
                "\n".join(lines),
                "score_coaching",
                [
                    {"label": "Open Predictor", "route": "predictor"},
                    {"label": "View Analytics", "route": "analytics"},
                ],
            )
        return (
            "You haven't run a Mental Health Score check yet! Fill in your daily rhythm (sleep, screen time, unlocks, study, activity, and stress) and I'll give you a personalized breakdown backed by the ML model.",
            "score_prompt",
            [{"label": "Run Score Predictor", "route": "predictor"}],
        )

    # 2. Sleep coaching
    if any(k in msg for k in ["sleep", "insomnia", "tired", "rest", "awake", "bedtime", "night", "fatigue"]):
        sleep_note = ""
        if pred:
            sh = pred["inputs"]["sleep_hours_per_night"]
            if sh < 7:
                sleep_note = f"Since your latest check shows **{sh} hrs/night**, adding even 45–60 minutes could noticeably lift your score and focus. "
            else:
                sleep_note = f"You're already averaging **{sh} hrs/night**—great foundation! Focus on sleep quality and consistency. "
        reply = (
            f"{sleep_note}Here's a practical 3-step wind-down for tonight:\n\n"
            "- **T–60 min:** Dim room lights and park social apps on grayscale or Do Not Disturb.\n"
            "- **T–20 min:** Offload racing thoughts in your **Daily Journal** (2–3 lines is enough).\n"
            "- **T–5 min:** Run 4 cycles of **4-7-8 breathing** to signal your nervous system it's safe to rest.\n\n"
            "Also try anchoring your wake-up time within a 30-minute window each morning—it matters more than bedtime for circadian stability."
        )
        return (
            reply,
            "sleep",
            [
                {"label": "Start 4-7-8 Breathing", "route": "wellness"},
                {"label": "Write Evening Journal", "route": "journal"},
            ],
        )

    # 3. Screen time / social media / doomscrolling
    if any(k in msg for k in ["screen", "phone", "scroll", "instagram", "tiktok", "social media", "unlock", "addict", "detox", "distract"]):
        extra = ""
        if pred:
            extra = (
                f"Right now your log shows **{pred['inputs']['avg_daily_usage_hours']} hrs/day** and "
                f"**{pred['inputs']['daily_unlocks']} unlocks/day** on **{pred['inputs']['most_used_platform']}**. "
            )
        reply = (
            f"{extra}Constant micro-unlocks fragment attention more than total time alone. Try **friction over willpower**:\n\n"
            "- **Move the trap app** off your home screen into a folder on page 2.\n"
            "- **Batch check-ins** into 2 intentional windows (e.g., 1 PM and 7 PM) instead of grazing.\n"
            "- **Charge outside reach** at night—this single habit cuts morning doomscrolling fast.\n"
            "- **Swap the first 5 minutes** after waking for water, sunlight, or stretching."
        )
        return (
            reply,
            "digital_detox",
            [
                {"label": "Simulate Lower Screen Time", "route": "predictor"},
                {"label": "Add Detox Goal", "route": "wellness"},
            ],
        )

    # 4. Anxiety / stress / overwhelmed / panic
    if any(k in msg for k in ["anxious", "anxiety", "stress", "overwhelm", "panic", "worried", "nervous", "calm", "breathe", "breathing"]):
        reply = (
            "Take a slow breath—you don't have to solve everything in the next 10 minutes. Let's bring your nervous system down one notch right now:\n\n"
            "**Quick 60-second reset (5-4-3-2-1 Grounding):**\n"
            "- Name **5** things you can see\n"
            "- **4** things you can physically feel\n"
            "- **3** sounds you hear\n"
            "- **2** things you smell (or like the scent of)\n"
            "- **1** steady exhale\n\n"
            "If your thoughts are looping, try the guided **Box Breathing** orb in Wellness Tools or write the top 1–2 stressors down to get them out of your head."
        )
        return (
            reply,
            "anxiety_grounding",
            [
                {"label": "Open Breathing Timer", "route": "wellness"},
                {"label": "Log Current Mood", "route": "mood"},
            ],
        )

    # 5. Study / focus / burnout / exams
    if any(k in msg for k in ["study", "exam", "focus", "procrastinat", "burnout", "academic", "grade", "college", "school", "work"]):
        reply = (
            "Academic stress hits hardest when effort feels endless and unfocused. Try structuring today like a sprint, not a marathon:\n\n"
            "- **Pick ONE anchor task** for the next 25 minutes—shrink it until starting feels almost too easy.\n"
            "- **25 / 5 Pomodoro:** Study with phone in another room; stand up, stretch, or look outside during the 5-minute break.\n"
            "- **Stop-time boundary:** Pick a hard cutoff hour tonight so your brain actually consolidates what you studied.\n"
            "- Remember: consistent 3–5 focused hours outperform 9 drained, fragmented hours."
        )
        return (
            reply,
            "study_focus",
            [
                {"label": "Track Study Goal", "route": "wellness"},
                {"label": "Check Score Impact", "route": "predictor"},
            ],
        )

    # 6. Exercise / movement / energy
    if any(k in msg for k in ["exercise", "workout", "walk", "gym", "run", "energy", "fitness", "active", "move"]):
        reply = (
            "Movement is one of the fastest mood elevators we have—and it doesn't need to be an intense gym session.\n\n"
            "- **Low energy day?** Try a **10-minute walk** outdoors without headphones.\n"
            "- **Midday slump?** 20 bodyweight squats + shoulder rolls boost blood flow in 2 minutes.\n"
            "- **Momentum rule:** Tie movement to an existing cue (e.g., walk right after lunch or after closing your laptop)."
        )
        return (
            reply,
            "movement",
            [
                {"label": "Add Fitness Goal", "route": "wellness"},
                {"label": "Log Energy & Mood", "route": "mood"},
            ],
        )

    # 7. Sad / lonely / low mood
    if any(k in msg for k in ["sad", "lonely", "down", "depress", "empty", "hopeless", "cry", "bad day", "rough"]):
        reply = (
            "I'm really sorry today feels heavy. You don't need to force positivity right now—just acknowledge what you're carrying without judgment.\n\n"
            "- **Shrink the day:** Drink a glass of water, eat something nourishing, and focus on just the next hour.\n"
            "- **Micro-connection:** Send one low-pressure text to a friend or family member—even a meme or \"thinking of you.\"\n"
            "- **Release it on paper:** Writing uncensored feelings in your journal often softens their weight.\n\n"
            "If low feelings linger for more than two weeks, reaching out to a counselor or someone you trust is a strong, caring step."
        )
        return (
            reply,
            "emotional_support",
            [
                {"label": "Open Daily Journal", "route": "journal"},
                {"label": "Log How You Feel", "route": "mood"},
            ],
        )

    # 8. Greeting / summary / default
    context_line = ""
    if pred and mood:
        context_line = (
            f"Looking at your live dashboard: your latest ML score is **{pred['predicted_mental_health_score']:.2f}/10** "
            f"and your most recent mood check-in was **{mood['mood_label']} ({mood['mood_score']}/5)**.\n\n"
        )
    elif pred:
        context_line = f"Your latest predicted mental health score is **{pred['predicted_mental_health_score']:.2f}/10 ({pred['band']})**.\n\n"
    elif mood:
        context_line = f"Your most recent mood check-in was **{mood['mood_label']} ({mood['mood_score']}/5)**.\n\n"

    reply = (
        f"Hi! I'm **Mansik AI**, your personal wellness companion. {context_line}"
        "I can help you:\n"
        "- **Decode your predicted score** & find your top habit upgrades\n"
        "- **Reset stress & anxiety** with quick grounding or breathing exercises\n"
        "- **Improve sleep** or build a **digital detox** plan\n"
        "- **Beat study burnout** and stay consistent with daily goals\n\n"
        "What's on your mind right now?"
    )
    return (
        reply,
        "general",
        [
            {"label": "Explain My Score", "route": "predictor"},
            {"label": "Log Today's Mood", "route": "mood"},
            {"label": "Breathing Reset", "route": "wellness"},
        ],
    )


def generate_chat_reply(message: str, user_id: int = 0) -> dict[str, Any]:
    """Return dict with content, intent, actions, safety_flag, source."""
    if is_crisis_message(message):
        crisis_msg = (
            "I hear how much pain you're in right now, and I care about your safety. "
            "You don't have to carry this alone—please reach out to a real person who can support you immediately:\n\n"
            "- **India (Tele-MANAS):** Call **14416** or **1-800-891-4416** (24/7, free)\n"
            "- **USA & Canada:** Call or text **988** (Suicide & Crisis Lifeline, 24/7)\n"
            "- **UK:** Call **111** or Samaritans at **116 123**\n"
            "- **International:** Find local free support at https://findahelpline.com/\n\n"
            "If you feel in immediate danger, please contact your local emergency services or someone nearby right now."
        )
        return {
            "content": crisis_msg,
            "intent": "crisis_support",
            "actions": [{"label": "Open Breathing Reset", "route": "wellness"}],
            "safety_flag": True,
            "source": "safety_protocol",
        }

    summary = get_dashboard_summary(user_id=user_id)

    llm_reply = _call_gemini_if_configured(message, summary)
    if llm_reply:
        return {
            "content": llm_reply,
            "intent": "llm_coaching",
            "actions": [
                {"label": "Breathing Timer", "route": "wellness"},
                {"label": "Run Predictor", "route": "predictor"},
            ],
            "safety_flag": False,
            "source": "gemini",
        }

    content, intent, actions = _local_wellness_reply(message, summary)
    return {
        "content": content,
        "intent": intent,
        "actions": actions,
        "safety_flag": False,
        "source": "mansik_local_coach",
    }
