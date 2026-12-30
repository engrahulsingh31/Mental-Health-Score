"""Lightweight lexicon-based sentiment & reflective insight analyzer for journal entries."""

from __future__ import annotations

import re

POSITIVE_WORDS = {
    "grateful": 1.6, "thankful": 1.5, "happy": 1.5, "joy": 1.6, "calm": 1.4,
    "peaceful": 1.5, "relaxed": 1.3, "proud": 1.4, "confident": 1.4, "motivated": 1.4,
    "energized": 1.3, "focused": 1.2, "productive": 1.2, "rested": 1.3, "hopeful": 1.4,
    "better": 1.0, "good": 1.0, "great": 1.4, "amazing": 1.6, "awesome": 1.5,
    "loved": 1.5, "supported": 1.3, "clear": 1.0, "balanced": 1.3, "smile": 1.2,
    "accomplished": 1.5, "win": 1.2, "progress": 1.2, "relief": 1.3, "relieved": 1.3,
    "inspired": 1.4, "mindful": 1.2, "kind": 1.1, "laugh": 1.2, "refreshed": 1.3,
    "healthy": 1.2, "strong": 1.1, "excited": 1.4, "clarity": 1.2, "free": 0.9,
}

NEGATIVE_WORDS = {
    "anxious": -1.5, "anxiety": -1.5, "stressed": -1.4, "stress": -1.2, "overwhelmed": -1.6,
    "exhausted": -1.5, "tired": -1.0, "burnt": -1.4, "burnout": -1.6, "sad": -1.5,
    "depressed": -1.8, "lonely": -1.5, "alone": -1.1, "angry": -1.4, "frustrated": -1.3,
    "worried": -1.2, "worry": -1.2, "afraid": -1.4, "scared": -1.4, "hopeless": -1.8,
    "guilty": -1.2, "insecure": -1.3, "stuck": -1.2, "numb": -1.4, "bad": -1.0,
    "terrible": -1.6, "awful": -1.6, "hard": -0.7, "difficult": -0.7, "failed": -1.3,
    "failing": -1.3, "distracted": -0.9, "procrastinated": -0.9, "insomnia": -1.4,
    "restless": -1.1, "drained": -1.4, "panicked": -1.7, "panic": -1.6, "nervous": -1.1,
    "hurt": -1.3, "cry": -1.3, "crying": -1.3, "doomscrolling": -1.1, "comparison": -0.8,
}

NEGATIONS = {"not", "never", "no", "hardly", "barely", "without", "didn't", "don't", "can't", "couldn't", "isn't", "wasn't"}
INTENSIFIERS = {"very": 1.35, "really": 1.3, "extremely": 1.5, "so": 1.2, "super": 1.3, "deeply": 1.4, "too": 1.2}


def analyze_journal_text(text: str) -> dict:
    """Return sentiment_score (-1..1), sentiment_label, reflection, and word_count."""
    tokens = re.findall(r"[a-zA-Z']+", text.lower())
    word_count = len(tokens)
    if word_count == 0:
        return {
            "sentiment_score": 0.0,
            "sentiment_label": "Neutral",
            "reflection": "Write a few sentences to unlock a gentle emotional reflection.",
            "word_count": 0,
        }

    total = 0.0
    hits = 0
    pos_hits = 0
    neg_hits = 0

    for i, token in enumerate(tokens):
        weight = 0.0
        if token in POSITIVE_WORDS:
            weight = POSITIVE_WORDS[token]
        elif token in NEGATIVE_WORDS:
            weight = NEGATIVE_WORDS[token]

        if weight == 0.0:
            continue

        prev_window = tokens[max(0, i - 2) : i]
        if any(p in NEGATIONS for p in prev_window):
            weight *= -0.7
        for p in prev_window:
            if p in INTENSIFIERS:
                weight *= INTENSIFIERS[p]
                break

        total += weight
        hits += 1
        if weight > 0:
            pos_hits += 1
        else:
            neg_hits += 1

    # Smooth normalization toward [-1, 1]
    raw_score = total / max(hits + 2.0, 2.5) if hits > 0 else 0.0
    score = round(max(-1.0, min(1.0, raw_score)), 2)

    if score >= 0.35:
        label = "Uplifted"
        reflection = "Your entry carries warm, grounded energy. Consider noting what specifically helped you feel this way so you can repeat it."
    elif score >= 0.12:
        label = "Positive"
        reflection = "There's a steady sense of optimism in your words. Small wins are worth celebrating—keep reinforcing these moments."
    elif score <= -0.35:
        label = "Strained"
        reflection = "It sounds like you're carrying a heavy load right now. Be gentle with yourself—try a quick 4-7-8 breathing reset or reach out to someone you trust."
    elif score <= -0.12:
        label = "Reflective"
        reflection = "You're naming some real tension here, which is a healthy first step. Ask yourself: what is one small thing you can let go of tonight?"
    else:
        if pos_hits > 0 and neg_hits > 0:
            label = "Balanced"
            reflection = "You're holding both challenges and bright spots at once—a sign of thoughtful emotional awareness."
        else:
            label = "Neutral"
            reflection = "Putting your thoughts on paper builds clarity. Try adding one line about what you're grateful for or looking forward to tomorrow."

    return {
        "sentiment_score": score,
        "sentiment_label": label,
        "reflection": reflection,
        "word_count": word_count,
    }
