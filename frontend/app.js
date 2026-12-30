/* ==========================================================================
   Mansik AI — Frontend SPA Controller (CSP-safe, Zero Inline Handlers)
   ========================================================================== */
(() => {
  "use strict";

  const state = {
    route: "overview",
    user: null,
    summary: null,
    modelInfo: null,
    analytics: null,
    lastInputs: null,
    lastResult: null,
    whatIfTimer: null,
    breath: { running: false, timer: null, mode: "calm478", phaseIdx: 0, remaining: 0, cycles: 0 },
    promptIdx: 0,
    calDate: new Date(),
    sessionId: localStorage.getItem("mansik_chat_session") || "default",
    confirmCallback: null,
  };

  const ROUTE_META = {
    overview: ["Wellness Dashboard", "Your live mental health signal, trends, and daily habits in one place."],
    predictor: ["Score Predictor", "AI assessment with explainable feature impacts and a live What-If simulator."],
    analytics: ["Dataset & ML Analytics", "Explore real patterns across 5,000 students and 5-fold CV model benchmarks."],
    mood: ["Mood Tracker", "Log daily emotions, energy, and stress to spot patterns early."],
    journal: ["Daily Journal", "Private reflection studio with instant local sentiment analysis."],
    wellness: ["Goals & Breathing", "Build sustainable wellness streaks and reset your nervous system."],
    coach: ["AI Wellness Coach", "Context-aware guidance grounded in your real habits and mood trends."],
  };

  const JOURNAL_PROMPTS = [
    "What drained your energy most today — and what restored even a little of it?",
    "Name three small moments from today that felt steady, kind, or worthwhile.",
    "If a close friend had your exact day, what gentle advice would you give them?",
    "Which digital habit helped you today, and which one felt like autopilot?",
    "What is one worry you can set down until tomorrow morning?",
    "Describe a small win you almost overlooked this week.",
  ];

  const BREATH_MODES = {
    calm478: {
      desc: "Inhale 4s · Hold 7s · Exhale 8s — lowers heart rate and quiets anxious thoughts.",
      phases: [
        { name: "Inhale", secs: 4, cls: "expand" },
        { name: "Hold", secs: 7, cls: "expand" },
        { name: "Exhale", secs: 8, cls: "contract" },
      ],
    },
    box: {
      desc: "Inhale 4s · Hold 4s · Exhale 4s · Hold 4s — restores sharp focus under pressure.",
      phases: [
        { name: "Inhale", secs: 4, cls: "expand" },
        { name: "Hold", secs: 4, cls: "expand" },
        { name: "Exhale", secs: 4, cls: "contract" },
        { name: "Hold", secs: 4, cls: "contract" },
      ],
    },
    energize: {
      desc: "Inhale 4s · Hold 2s · Exhale 4s · Hold 2s — gentle reset for midday fatigue.",
      phases: [
        { name: "Inhale", secs: 4, cls: "expand" },
        { name: "Hold", secs: 2, cls: "expand" },
        { name: "Exhale", secs: 4, cls: "contract" },
        { name: "Hold", secs: 2, cls: "contract" },
      ],
    },
  };

  const MOOD_EMOJI = { 1: "😣", 2: "😔", 3: "😐", 4: "🙂", 5: "😄" };

  // ------------------------------------------------------------------------
  // Utilities
  // ------------------------------------------------------------------------
  const $ = (id) => document.getElementById(id);

  function esc(val) {
    return String(val ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function fmtDate(iso) {
    if (!iso) return "";
    const d = new Date(iso);
    if (Number.isNaN(d.getTime())) return iso.slice(0, 10);
    return d.toLocaleDateString(undefined, { month: "short", day: "numeric" });
  }

  function fmtDateTime(iso) {
    if (!iso) return "";
    const d = new Date(iso);
    if (Number.isNaN(d.getTime())) return iso;
    return d.toLocaleString(undefined, { month: "short", day: "numeric", hour: "2-digit", minute: "2-digit" });
  }

  function renderSafeMarkdown(raw) {
    let text = esc(raw);
    text = text.replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>");
    const lines = text.split("\n");
    const out = [];
    let inList = false;
    for (const line of lines) {
      if (line.trim().startsWith("- ")) {
        if (!inList) { out.push("<ul>"); inList = true; }
        out.push(`<li>${line.trim().slice(2)}</li>`);
      } else {
        if (inList) { out.push("</ul>"); inList = false; }
        if (line.trim() === "") out.push("<br>");
        else out.push(`<p style="margin:3px 0;">${line}</p>`);
      }
    }
    if (inList) out.push("</ul>");
    return out.join("");
  }

  function toast(msg, kind = "") {
    const stack = $("toast-stack");
    const node = document.createElement("div");
    node.className = `toast ${kind}`;
    node.textContent = msg;
    stack.appendChild(node);
    setTimeout(() => {
      node.style.opacity = "0";
      node.style.transition = "opacity 0.25s ease";
      setTimeout(() => node.remove(), 260);
    }, 3200);
  }

  async function api(url, opts = {}) {
    const res = await fetch(url, {
      headers: { "Content-Type": "application/json", ...(opts.headers || {}) },
      ...opts,
    });
    const data = await res.json().catch(() => null);
    if (!res.ok) {
      const err = new Error(typeof data?.detail === "string" ? data.detail : `Request failed (${res.status})`);
      err.status = res.status;
      err.detail = data?.detail;
      throw err;
    }
    return data;
  }

  function openConfirm(title, copy, onOk) {
    $("confirm-title").textContent = title;
    $("confirm-copy").textContent = copy;
    state.confirmCallback = onOk;
    $("confirm-modal").hidden = false;
  }

  // ------------------------------------------------------------------------
  // Theme Toggle
  // ------------------------------------------------------------------------
  function isDark() {
    return document.documentElement.getAttribute("data-theme") === "dark";
  }

  function initTheme() {
    const saved = localStorage.getItem("mansik_theme");
    const theme = saved || "light";
    document.documentElement.setAttribute("data-theme", theme);

    $("theme-toggle").addEventListener("click", () => {
      const next = isDark() ? "light" : "dark";
      document.documentElement.setAttribute("data-theme", next);
      localStorage.setItem("mansik_theme", next);
      // Re-render themed SVG charts cleanly
      if (state.route === "overview") {
        renderOverviewKPIs();
        renderOverviewCharts();
      }
      if (state.route === "analytics") renderAnalyticsCharts();
      if (state.route === "predictor") {
        if (state.lastResult) {
          window.MansikCharts.renderGauge($("predictor-result-gauge"), state.lastResult.predicted_mental_health_score, {
            lightOnDark: isDark(),
            ciLow: state.lastResult.ci_low,
            ciHigh: state.lastResult.ci_high,
            subtitle: "predicted score",
          });
          window.MansikCharts.renderDivergingBars($("explain-waterfall-chart"), state.lastResult.contributions, { unit: " pts" });
        } else {
          window.MansikCharts.renderGauge($("predictor-idle-gauge"), null, { lightOnDark: isDark() });
        }
      }
      if (state.route === "mood") loadMoods();
    });
  }

  // ------------------------------------------------------------------------
  // Navigation & Routing
  // ------------------------------------------------------------------------
  function navigate(route) {
    if (!ROUTE_META[route]) route = "overview";
    state.route = route;
    document.querySelectorAll(".view").forEach((v) => v.classList.remove("active"));
    $(`view-${route}`).classList.add("active");

    document.querySelectorAll(".nav-item, .mnav-btn").forEach((b) => {
      b.classList.toggle("active", b.dataset.route === route);
    });

    const [title, sub] = ROUTE_META[route];
    $("page-title").textContent = title;
    $("page-subtitle").textContent = sub;
    window.scrollTo({ top: 0, behavior: "smooth" });

    if (route === "overview") loadOverview();
    if (route === "predictor") loadPredictionHistory();
    if (route === "analytics") loadAnalytics();
    if (route === "mood") loadMoods();
    if (route === "journal") loadJournals();
    if (route === "wellness") loadGoals();
    if (route === "coach") loadCoach();
  }

  // ------------------------------------------------------------------------
  // Health Check
  // ------------------------------------------------------------------------
  async function checkHealth() {
    const dot = $("api-status-dot");
    const title = $("api-status-title");
    const sub = $("api-status-sub");
    try {
      const info = await api("/api/health");
      dot.className = "status-dot ok";
      title.textContent = "ML Engine Online";
      sub.textContent = info.model_name || "Ready";
    } catch {
      dot.className = "status-dot err";
      title.textContent = "Backend Offline";
      sub.textContent = "Start uvicorn server";
    }
  }

  // ------------------------------------------------------------------------
  // Overview Dashboard
  // ------------------------------------------------------------------------
  async function loadOverview() {
    try {
      const [summary, analytics] = await Promise.all([
        api("/api/dashboard/summary"),
        state.analytics ? Promise.resolve(state.analytics) : api("/api/analytics/overview"),
      ]);
      state.summary = summary;
      state.analytics = analytics;
      renderOverviewKPIs();
      renderOverviewCharts();
    } catch {
      toast("Unable to load dashboard summary.", "err");
    }
  }

  function renderOverviewKPIs() {
    const s = state.summary;
    if (!s) return;

    const latest = s.latest_prediction;
    $("kpi-latest-score").textContent = latest ? latest.predicted_mental_health_score.toFixed(2) : "—";
    $("kpi-score-band").textContent = latest ? latest.band : "Run your first prediction";
    $("kpi-score-delta").textContent =
      s.score_delta === null ? `${s.counts.predictions} saved` : `${s.score_delta >= 0 ? "+" : ""}${s.score_delta.toFixed(2)} pts`;

    $("kpi-avg-mood").textContent = s.avg_mood_14d !== null ? s.avg_mood_14d.toFixed(1) : "—";
    $("kpi-mood-count").textContent = `${s.counts.mood_logs} logs`;
    $("kpi-latest-mood").textContent = s.latest_mood
      ? `Latest: ${s.latest_mood.mood_label} (${s.latest_mood.mood_score}/5)`
      : "Log today's mood check-in";

    $("kpi-journal-streak").textContent = String(s.journal_streak || 0);
    $("kpi-journal-count").textContent = `${s.counts.journal_entries} reflections saved`;
    $("kpi-sentiment-badge").textContent =
      s.avg_sentiment_14d === null ? "—" : s.avg_sentiment_14d >= 0.12 ? "Positive" : s.avg_sentiment_14d <= -0.12 ? "Strained" : "Balanced";

    $("kpi-goals-done").textContent = String(s.counts.goals_completed_today);
    $("kpi-goals-total").textContent = `/${s.counts.goals}`;
    $("kpi-goal-streak").textContent = `${s.best_goal_streak}d best`;

    // Hero gauge
    if (latest) {
      window.MansikCharts.renderGauge($("overview-gauge"), latest.predicted_mental_health_score, {
        lightOnDark: isDark(),
        ciLow: latest.ci_low,
        ciHigh: latest.ci_high,
        subtitle: "latest ML score",
      });
      $("overview-band-pill").textContent = `${latest.band} · 90% range ${latest.ci_low.toFixed(1)}–${latest.ci_high.toFixed(1)}`;
      $("overview-signal-summary").textContent =
        `Recorded ${fmtDateTime(latest.created_at)}. Sleep: ${latest.inputs.sleep_hours_per_night}h · Screen: ${latest.inputs.avg_daily_usage_hours}h · Stress: ${latest.inputs.stress_level}.`;
    } else {
      window.MansikCharts.renderGauge($("overview-gauge"), null, { lightOnDark: isDark() });
      $("overview-band-pill").textContent = "No Reading Yet";
    }

    // Recent Activity
    const actBox = $("overview-activity");
    if (!s.recent_activity.length) {
      actBox.innerHTML = `<div class="chart-empty"><strong>Your timeline is ready</strong><span>Start with a Score Prediction, Mood Check-in, or Journal Entry.</span></div>`;
    } else {
      actBox.innerHTML = s.recent_activity
        .map(
          (a) => `
          <div class="tl-item">
            <span class="tl-dot ${esc(a.type)}"></span>
            <div class="tl-body">
              <strong>${esc(a.title)}</strong>
              <span>${esc(a.subtitle)}</span>
            </div>
            <span class="tl-time">${esc(fmtDate(a.timestamp))}</span>
          </div>`
        )
        .join("");
    }

    // 7-day Progress Strip
    const p7 = s.progress_7d || {};
    $("overview-progress-strip").innerHTML = [
      ["Score Checks (7d)", p7.predictions ?? 0],
      ["Mood Check-ins (7d)", p7.mood_logs ?? 0],
      ["Journal Words (7d)", p7.journal_words ?? 0],
      ["Goal Completions (7d)", p7.goal_checkins ?? 0],
    ]
      .map(([lbl, val]) => `<div class="prog-tile"><span>${esc(lbl)}</span><strong>${esc(val)}</strong></div>`)
      .join("");

    // Personal Insights
    const insBox = $("overview-insights-grid");
    const insights = s.personal_insights || [];
    if (!insights.length) {
      insBox.innerHTML = `<div class="insight-card info"><strong>Unlock personal insights</strong><p>Run a score check and log a couple of moods or journal reflections to see tailored patterns here.</p></div>`;
    } else {
      insBox.innerHTML = insights
        .map(
          (i) => `
          <div class="insight-card ${esc(i.kind || "info")}">
            <strong>${esc(i.title)}</strong>
            <p>${esc(i.detail)}</p>
          </div>`
        )
        .join("");
    }
  }

  function renderOverviewCharts() {
    const s = state.summary;
    const an = state.analytics;
    if (!s) return;

    // Trend line chart
    const scorePts = (s.prediction_trend || []).map((p) => ({
      x: fmtDateTime(p.date),
      y: p.score,
      display: `${p.score.toFixed(2)}/10`,
    }));
    const moodPts = (s.mood_trend || []).map((m) => ({
      x: m.date,
      y: m.mood_score * 2,
      display: `${m.mood_label} (${m.mood_score}/5)`,
    }));

    window.MansikCharts.renderLineChart(
      $("overview-trend-chart"),
      [
        { name: "ML Score", color: "#0d9488", points: scorePts },
        { name: "Mood", color: "#6366f1", points: moodPts },
      ],
      {
        emptyTitle: "Start tracking to unlock your trendline",
        emptySub: "Every prediction and mood check-in automatically builds your trajectory.",
      }
    );

    // Radar chart vs dataset benchmark
    if (an && an.benchmarks) {
      const b = an.benchmarks;
      const stressMap = { Low: 1, Medium: 0.66, High: 0.33, "Very High": 0.1 };
      const axes = ["Sleep", "Low Screen", "Study", "Activity", "Calm"];
      const avgVals = [
        Math.min(1, b.sleep / 9),
        Math.max(0.05, 1 - b.screen / 9),
        Math.min(1, b.study / 6.5),
        Math.min(1, b.activity / 3),
        0.48,
      ];
      let userVals = null;
      if (s.latest_prediction) {
        const i = s.latest_prediction.inputs;
        userVals = [
          Math.min(1, i.sleep_hours_per_night / 9),
          Math.max(0.05, 1 - i.avg_daily_usage_hours / 9),
          Math.min(1, i.study_hours / 6.5),
          Math.min(1, i.physical_activity_hours / 3),
          stressMap[i.stress_level] ?? 0.5,
        ];
      }
      window.MansikCharts.renderRadar($("overview-radar-chart"), axes, userVals, avgVals);
    }

    // Emotion donut
    window.MansikCharts.renderDonut($("overview-emotions-chart"), s.top_emotions || []);
  }

  // ------------------------------------------------------------------------
  // Score Predictor & What-If Lab
  // ------------------------------------------------------------------------
  function updateTimeBudget() {
    const sleep = Math.max(0, parseFloat($("sleep_hours_per_night").value) || 0);
    const study = Math.max(0, parseFloat($("study_hours").value) || 0);
    const screen = Math.max(0, parseFloat($("avg_daily_usage_hours").value) || 0);
    const activity = Math.max(0, parseFloat($("physical_activity_hours").value) || 0);
    const total = sleep + study + screen + activity;
    const denom = Math.max(24, total);

    $("bar-sleep").style.width = `${(sleep / denom) * 100}%`;
    $("bar-study").style.width = `${(study / denom) * 100}%`;
    $("bar-screen").style.width = `${(screen / denom) * 100}%`;
    $("bar-activity").style.width = `${(activity / denom) * 100}%`;

    const lbl = $("budget-label");
    lbl.textContent = `${total.toFixed(1)} / 24.0 hrs accounted${total > 24 ? " (over 24h!)" : ""}`;
    lbl.classList.toggle("over", total > 24);
  }

  function setStressButton(value) {
    $("stress_level").value = value;
    document.querySelectorAll("#stress-group .seg-btn").forEach((b) => {
      b.classList.toggle("active", b.dataset.value === value);
    });
    clearFieldErr($("stress_level"));
  }

  function applyPreset(preset) {
    const data =
      preset === "balanced"
        ? {
            age: 21, gender: "Female", country: "India", academic_level: "Undergraduate",
            most_used_platform: "YouTube", purpose_of_use: "Education",
            avg_daily_usage_hours: 2.6, daily_unlocks: 78,
            sleep_hours_per_night: 7.8, study_hours: 4.5, physical_activity_hours: 1.8,
            stress_level: "Low",
          }
        : {
            age: 20, gender: "Male", country: "India", academic_level: "Undergraduate",
            most_used_platform: "Instagram", purpose_of_use: "Entertainment",
            avg_daily_usage_hours: 7.1, daily_unlocks: 218,
            sleep_hours_per_night: 5.2, study_hours: 2.2, physical_activity_hours: 0.6,
            stress_level: "Very High",
          };
    for (const [k, v] of Object.entries(data)) {
      const el = $(k);
      if (el) el.value = String(v);
    }
    $("range-screen").value = String(data.avg_daily_usage_hours);
    $("val-screen").textContent = `${data.avg_daily_usage_hours.toFixed(1)} hrs`;
    setStressButton(data.stress_level);
    clearAllFieldErrs($("predict-form"));
    updateTimeBudget();
    toast(`Loaded "${preset === "balanced" ? "Balanced Student" : "Exam Crunch"}" preset`);
  }

  function fieldWrap(el) {
    return el?.closest(".field");
  }
  function setFieldErr(el, msg) {
    const w = fieldWrap(el);
    if (!w) return;
    w.classList.add("has-error");
    const em = w.querySelector(".err-msg");
    if (em) em.textContent = msg;
  }
  function clearFieldErr(el) {
    const w = fieldWrap(el);
    if (!w) return;
    w.classList.remove("has-error");
    const em = w.querySelector(".err-msg");
    if (em) em.textContent = "";
  }
  function clearAllFieldErrs(form) {
    form.querySelectorAll(".field").forEach((f) => f.classList.remove("has-error"));
  }

  function collectPredictPayload() {
    const num = (id, parser) => {
      const v = $(id).value.trim();
      return v === "" ? NaN : parser(v);
    };
    return {
      age: num("age", (x) => parseInt(x, 10)),
      gender: $("gender").value,
      country: $("country").value.trim(),
      academic_level: $("academic_level").value,
      most_used_platform: $("most_used_platform").value,
      purpose_of_use: $("purpose_of_use").value,
      avg_daily_usage_hours: num("avg_daily_usage_hours", parseFloat),
      daily_unlocks: num("daily_unlocks", (x) => parseInt(x, 10)),
      study_hours: num("study_hours", parseFloat),
      physical_activity_hours: num("physical_activity_hours", parseFloat),
      sleep_hours_per_night: num("sleep_hours_per_night", parseFloat),
      stress_level: $("stress_level").value,
    };
  }

  function validatePredictPayload(p) {
    const errs = [];
    const checks = [
      ["age", 10, 100],
      ["avg_daily_usage_hours", 0, 24],
      ["daily_unlocks", 0, 2000],
      ["study_hours", 0, 24],
      ["physical_activity_hours", 0, 24],
      ["sleep_hours_per_night", 0, 24],
    ];
    for (const [k, min, max] of checks) {
      if (Number.isNaN(p[k])) errs.push([$(k), "Required."]);
      else if (p[k] < min || p[k] > max) errs.push([$(k), `Enter ${min}–${max}.`]);
    }
    for (const k of ["gender", "country", "academic_level", "most_used_platform", "purpose_of_use"]) {
      if (!p[k]) errs.push([$(k), "Required."]);
    }
    if (!p.stress_level) errs.push([$("stress_level"), "Select stress level."]);
    return errs;
  }

  function showResultState(which) {
    ["res-idle", "res-loading", "res-error", "res-result"].forEach((id) => {
      $(id).hidden = id !== `res-${which}`;
    });
  }

  function renderPredictionResult(res, inputs) {
    state.lastResult = res;
    state.lastInputs = inputs;

    $("res-model-chip").textContent = (res.model_name || "ML Ensemble").split("(")[0].trim();
    $("res-percentile-chip").textContent = `${res.percentile.toFixed(0)}th percentile`;
    $("res-band").textContent = res.band;
    $("res-ci").textContent = `90% range: ${res.ci_low.toFixed(2)} – ${res.ci_high.toFixed(2)}`;
    $("res-summary").textContent = res.band_summary;
    $("res-wellness-idx").textContent = `${res.wellness_balance_index.toFixed(1)}/10`;
    $("res-budget").textContent = `${res.daily_time_budget_hours.toFixed(1)}h`;

    window.MansikCharts.renderGauge($("predictor-result-gauge"), res.predicted_mental_health_score, {
      lightOnDark: isDark(),
      ciLow: res.ci_low,
      ciHigh: res.ci_high,
      subtitle: "predicted score",
    });

    showResultState("result");
    $("deep-results").hidden = false;

    $("shap-base-pill").textContent = `Base E[f(X)]: ${Number(res.shap_base_value ?? 6.23).toFixed(2)}`;
    window.MansikCharts.renderDivergingBars($("explain-waterfall-chart"), res.contributions || [], { unit: " pts" });
    syncWhatIfControls(inputs, res.predicted_mental_health_score);
    renderRecommendations(res.recommendations || []);
    loadModelComparison(inputs);
  }

  async function loadModelComparison(inputs) {
    const grid = $("model-compare-grid");
    if (!grid) return;
    grid.innerHTML = `<div class="compare-card"><span class="cc-name">Comparing models…</span></div>`;
    try {
      const cmp = await api("/api/predict/compare", { method: "POST", body: JSON.stringify(inputs) });
      const cards = (cmp.models || []).map(
        (m) => `
        <div class="compare-card ${m.is_primary ? "primary" : ""}">
          <span class="cc-name">${esc(m.name)}${m.is_primary ? " ★" : ""}</span>
          <strong class="cc-score">${m.score.toFixed(2)}<small style="font-size:13px;color:var(--ink-muted);">/10</small></strong>
          <span class="cc-meta">Range ${m.ci_low.toFixed(2)}–${m.ci_high.toFixed(2)}${m.cv_r2 ? ` · CV R² ${m.cv_r2.toFixed(3)}` : ""}</span>
        </div>`
      );
      if (cmp.similar_cohort_avg !== null && cmp.similar_cohort_avg !== undefined) {
        cards.push(`
          <div class="compare-card">
            <span class="cc-name">Similar Students (Dataset Avg)</span>
            <strong class="cc-score" style="color:var(--indigo);">${cmp.similar_cohort_avg.toFixed(2)}<small style="font-size:13px;color:var(--ink-muted);">/10</small></strong>
            <span class="cc-meta">Matched stress &amp; screen time</span>
          </div>`);
      }
      grid.innerHTML = cards.join("");
    } catch {
      grid.innerHTML = `<div class="compare-card"><span class="cc-name">Comparison unavailable</span></div>`;
    }
  }

  function syncWhatIfControls(inputs, baseScore) {
    $("wi-sleep").value = String(inputs.sleep_hours_per_night);
    $("wi-screen").value = String(inputs.avg_daily_usage_hours);
    $("wi-unlocks").value = String(inputs.daily_unlocks);
    $("wi-activity").value = String(inputs.physical_activity_hours);
    $("wi-study").value = String(inputs.study_hours);
    $("wi-stress").value = inputs.stress_level;
    updateWhatIfLabels();
    $("whatif-score").textContent = baseScore.toFixed(2);
    const d = $("whatif-delta");
    d.textContent = "Δ 0.00";
    d.className = "whatif-delta";
  }

  function updateWhatIfLabels() {
    $("wi-sleep-val").textContent = `${parseFloat($("wi-sleep").value).toFixed(1)}h`;
    $("wi-screen-val").textContent = `${parseFloat($("wi-screen").value).toFixed(1)}h`;
    $("wi-unlocks-val").textContent = $("wi-unlocks").value;
    $("wi-activity-val").textContent = `${parseFloat($("wi-activity").value).toFixed(1)}h`;
    $("wi-study-val").textContent = `${parseFloat($("wi-study").value).toFixed(1)}h`;
    $("wi-stress-val").textContent = $("wi-stress").value;
  }

  function scheduleSimulation() {
    if (!state.lastInputs || !state.lastResult) return;
    updateWhatIfLabels();
    clearTimeout(state.whatIfTimer);
    state.whatIfTimer = setTimeout(async () => {
      const simPayload = {
        ...state.lastInputs,
        sleep_hours_per_night: parseFloat($("wi-sleep").value),
        avg_daily_usage_hours: parseFloat($("wi-screen").value),
        daily_unlocks: parseInt($("wi-unlocks").value, 10),
        physical_activity_hours: parseFloat($("wi-activity").value),
        study_hours: parseFloat($("wi-study").value),
        stress_level: $("wi-stress").value,
      };
      try {
        const sim = await api(`/api/simulate?baseline_score=${state.lastResult.predicted_mental_health_score}`, {
          method: "POST",
          body: JSON.stringify(simPayload),
        });
        $("whatif-score").textContent = sim.predicted_mental_health_score.toFixed(2);
        const delta = sim.delta_from_baseline ?? 0;
        const d = $("whatif-delta");
        d.textContent = `Δ ${delta >= 0 ? "+" : ""}${delta.toFixed(2)}`;
        d.className = `whatif-delta ${delta > 0.02 ? "up" : delta < -0.02 ? "down" : ""}`;
      } catch {
        // Silent fail on rapid drag
      }
    }, 180);
  }

  function renderRecommendations(recs) {
    const grid = $("recommendations-grid");
    if (!recs.length) {
      grid.innerHTML = `<div class="chart-empty"><span>No extra upgrades needed right now.</span></div>`;
      return;
    }
    grid.innerHTML = recs
      .map(
        (r, i) => `
        <div class="rec-card">
          <div class="rec-top">
            <span class="rec-cat">${esc(r.category)}</span>
            <span class="rec-gain">${r.estimated_gain > 0 ? `+${r.estimated_gain.toFixed(2)} pts` : "Maintain"}</span>
          </div>
          <h4>${esc(r.title)}</h4>
          <p>${esc(r.description)}</p>
          <button type="button" class="btn btn-soft btn-sm add-rec-goal" data-idx="${i}">+ Add to Daily Goals</button>
        </div>`
      )
      .join("");

    grid.querySelectorAll(".add-rec-goal").forEach((btn) => {
      btn.addEventListener("click", async () => {
        const rec = recs[parseInt(btn.dataset.idx, 10)];
        try {
          await api("/api/goals", {
            method: "POST",
            body: JSON.stringify({
              title: rec.title,
              category: ["Sleep", "Digital Detox", "Fitness", "Study", "Mindfulness", "Stress", "Social"].includes(rec.category)
                ? rec.category
                : "Mindfulness",
              target_label: rec.target_label,
            }),
          });
          btn.textContent = "Added to Goals ✓";
          btn.disabled = true;
          toast("Goal added to your wellness tracker!", "ok");
        } catch (err) {
          toast(err.message, "err");
        }
      });
    });
  }

  async function loadPredictionHistory() {
    try {
      const data = await api("/api/predictions?limit=20");
      const wrap = $("prediction-history-wrap");
      if (!data.items.length) {
        wrap.innerHTML = `<div class="chart-empty"><strong>No saved predictions yet</strong><span>Submit the form above to build your personal history.</span></div>`;
        return;
      }
      wrap.innerHTML = `
        <table class="data-table">
          <thead>
            <tr><th>Date</th><th>Score</th><th>Status</th><th>Sleep</th><th>Screen</th><th>Unlocks</th><th>Stress</th><th></th></tr>
          </thead>
          <tbody>
            ${data.items
              .map((p) => {
                const key = p.predicted_mental_health_score < 4.8 ? "strained" : p.predicted_mental_health_score < 7 ? "balanced" : "strong";
                return `
                  <tr>
                    <td>${esc(fmtDateTime(p.created_at))}</td>
                    <td><strong style="font-family:var(--font-mono);">${p.predicted_mental_health_score.toFixed(2)}</strong></td>
                    <td><span class="pill-sm ${key}">${esc(p.band)}</span></td>
                    <td>${p.inputs.sleep_hours_per_night}h</td>
                    <td>${p.inputs.avg_daily_usage_hours}h</td>
                    <td>${p.inputs.daily_unlocks}</td>
                    <td>${esc(p.inputs.stress_level)}</td>
                    <td><button type="button" class="del-icon-btn del-pred" data-id="${p.id}" title="Delete">×</button></td>
                  </tr>`;
              })
              .join("")}
          </tbody>
        </table>`;
      wrap.querySelectorAll(".del-pred").forEach((b) => {
        b.addEventListener("click", async () => {
          try {
            await api(`/api/predictions/${b.dataset.id}`, { method: "DELETE" });
            toast("Prediction deleted.");
            loadPredictionHistory();
          } catch (err) {
            toast(err.message, "err");
          }
        });
      });
    } catch {
      toast("Could not load history.", "err");
    }
  }

  // ------------------------------------------------------------------------
  // Analytics & ML Benchmarks
  // ------------------------------------------------------------------------
  async function loadAnalytics() {
    const academic = $("flt-academic").value;
    const stress = $("flt-stress").value;
    const gender = $("flt-gender").value;
    const qs = new URLSearchParams({ academic_level: academic, stress_level: stress, gender });
    try {
      const [an, modelInfo, summary] = await Promise.all([
        api(`/api/analytics/overview?${qs}`),
        state.modelInfo ? Promise.resolve(state.modelInfo) : api("/api/model/info"),
        state.summary ? Promise.resolve(state.summary) : api("/api/dashboard/summary"),
      ]);
      state.analyticsFiltered = an;
      state.modelInfo = modelInfo;
      state.summary = summary;
      renderAnalyticsCharts();
    } catch {
      toast("Failed to load analytics.", "err");
    }
  }

  function renderAnalyticsCharts() {
    const an = state.analyticsFiltered || state.analytics;
    const mi = state.modelInfo;
    if (!an || an.empty) {
      $("an-count").textContent = "0";
      return;
    }

    $("an-count").textContent = an.total_records.toLocaleString();
    $("an-avg-score").textContent = an.summary.avg_score.toFixed(2);
    $("an-med-score").textContent = an.summary.median_score.toFixed(2);
    $("an-avg-screen").textContent = an.summary.avg_screen_hours.toFixed(2);
    $("an-avg-unlocks").textContent = String(an.summary.avg_unlocks);
    $("an-high-stress").textContent = an.summary.high_stress_pct.toFixed(1);
    $("an-avg-sleep").textContent = an.summary.avg_sleep_hours.toFixed(1);

    window.MansikCharts.renderHistogram($("an-histogram-chart"), an.histogram);
    window.MansikCharts.renderDivergingBars($("an-correlation-chart"), an.correlations, {
      valueKey: "correlation",
      labelKey: "label",
      maxAbs: 1.0,
    });

    const latestPred = state.summary?.latest_prediction;
    const userPt = latestPred
      ? { screen: latestPred.inputs.avg_daily_usage_hours, score: latestPred.predicted_mental_health_score }
      : null;
    window.MansikCharts.renderScatter($("an-scatter-chart"), an.scatter_sample, userPt);
    window.MansikCharts.renderHorizontalBars($("an-platform-chart"), an.platforms, {
      labelKey: "platform",
      valueKey: "avg_score",
      subKey: "count",
      color: "#0d9488",
      maxVal: 10,
    });
    window.MansikCharts.renderHeatmap($("an-heatmap-chart"), an.heatmap, an.sleep_labels);

    if (mi) {
      const impItems = (mi.feature_importances || []).slice(0, 8).map((f) => ({
        label: f.feature.replace(/_/g, " "),
        value: f.importance * 100,
      }));
      window.MansikCharts.renderHorizontalBars($("an-importance-chart"), impItems, {
        labelKey: "label",
        valueKey: "value",
        color: "#6366f1",
        suffix: "%",
      });
      $("an-model-meta").textContent = `Hold-out R² ${mi.holdout_metrics?.r2 ?? "—"} · ${mi.model_size_mb ?? "—"} MB`;

      const lb = mi.leaderboard || [];
      $("an-leaderboard-wrap").innerHTML = lb.length
        ? `<table class="data-table">
            <thead><tr><th>Model</th><th>CV R²</th><th>RMSE</th><th>MAE</th></tr></thead>
            <tbody>
              ${lb
                .map(
                  (m) => `
                  <tr class="${m.id === mi.model_id ? "best-row" : ""}">
                    <td>${esc(m.name)}${m.id === mi.model_id ? " ★" : ""}</td>
                    <td style="font-family:var(--font-mono);">${m.cv_r2_mean.toFixed(4)}</td>
                    <td style="font-family:var(--font-mono);">${m.cv_rmse_mean.toFixed(4)}</td>
                    <td style="font-family:var(--font-mono);">${m.cv_mae_mean.toFixed(4)}</td>
                  </tr>`
                )
                .join("")}
            </tbody>
          </table>`
        : `<div class="chart-empty"><span>Run train_model.py to view CV benchmarks.</span></div>`;
    }
  }

  // ------------------------------------------------------------------------
  // Mood Tracker (Monthly Calendar + Weekly Patterns + Trends)
  // ------------------------------------------------------------------------
  function renderMoodMonthCalendar(items) {
    const d = state.calDate;
    const year = d.getFullYear();
    const month = d.getMonth();
    $("mood-cal-title").textContent = d.toLocaleDateString(undefined, { month: "long", year: "numeric" });

    const byDate = {};
    items.forEach((m) => {
      if (!byDate[m.mood_date]) byDate[m.mood_date] = [];
      byDate[m.mood_date].push(m);
    });

    const firstDay = new Date(year, month, 1).getDay();
    const daysInMonth = new Date(year, month + 1, 0).getDate();
    const todayIso = new Date().toISOString().slice(0, 10);

    const cells = [];
    for (let i = 0; i < firstDay; i++) cells.push(`<div class="cal-day empty"></div>`);
    for (let day = 1; day <= daysInMonth; day++) {
      const iso = `${year}-${String(month + 1).padStart(2, "0")}-${String(day).padStart(2, "0")}`;
      const dayLogs = byDate[iso] || [];
      const top = dayLogs[0];
      const cls = `cal-day ${top ? `m${top.mood_score}` : ""} ${iso === todayIso ? "today" : ""}`;
      cells.push(
        `<button type="button" class="${cls}" data-iso="${iso}" title="${iso}${top ? `: ${top.mood_label}` : ""}">${day}</button>`
      );
    }
    const cal = $("mood-calendar");
    cal.innerHTML = cells.join("");

    cal.querySelectorAll(".cal-day[data-iso]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const iso = btn.dataset.iso;
        const logs = byDate[iso] || [];
        const box = $("mood-day-detail");
        box.hidden = false;
        if (!logs.length) {
          box.innerHTML = `<strong>${esc(iso)}</strong> — No mood check-in logged for this day.`;
        } else {
          box.innerHTML = `<strong>${esc(iso)}</strong> (${logs.length} log${logs.length > 1 ? "s" : ""})<br>` +
            logs.map((m) => `${MOOD_EMOJI[m.mood_score] || "🙂"} ${esc(m.mood_label)} (${m.mood_score}/5) · Energy ${m.energy_level}/5${m.note ? ` — "${esc(m.note)}"` : ""}`).join("<br>");
        }
      });
    });
  }

  async function loadMoods() {
    try {
      const [data, patterns] = await Promise.all([
        api("/api/moods?limit=180"),
        api("/api/moods/patterns"),
      ]);
      const items = data.items || [];

      renderMoodMonthCalendar(items);

      // Weekly pattern pills + weekday average bar chart
      $("mood-wow-pill").textContent =
        patterns.wow_delta === null ? `${patterns.this_week_count} logs / 7d` : `WoW ${patterns.wow_delta >= 0 ? "+" : ""}${patterns.wow_delta.toFixed(2)}`;
      const pillParts = [];
      if (patterns.best_day) pillParts.push(`<span class="pill-sm strong">Best: ${esc(patterns.best_day)}</span>`);
      if (patterns.toughest_day && patterns.toughest_day !== patterns.best_day) pillParts.push(`<span class="pill-sm strained">Lowest: ${esc(patterns.toughest_day)}</span>`);
      if (patterns.top_emotion) pillParts.push(`<span class="pill-sm balanced">Top: ${esc(patterns.top_emotion)}</span>`);
      $("mood-pattern-pills").innerHTML = pillParts.join("");

      const wdItems = (patterns.weekday_averages || []).map((w) => ({
        label: w.day,
        value: w.avg_mood,
        count: w.count,
      }));
      if (wdItems.some((w) => w.count > 0)) {
        window.MansikCharts.renderHorizontalBars($("mood-weekday-chart"), wdItems, {
          labelKey: "label",
          valueKey: "value",
          subKey: "count",
          color: "#0ea5a4",
          maxVal: 5,
        });
      } else {
        $("mood-weekday-chart").innerHTML = `<div class="chart-empty"><span>Log a few check-ins to reveal your weekly mood pattern.</span></div>`;
      }

      // Mood vs Energy chart
      const recent = [...items].slice(0, 16).reverse();
      window.MansikCharts.renderLineChart(
        $("mood-trend-chart"),
        [
          { name: "Mood", color: "#0d9488", points: recent.map((m) => ({ x: m.mood_date, y: m.mood_score, display: `${m.mood_label} (${m.mood_score}/5)` })) },
          { name: "Energy", color: "#f59e0b", points: recent.map((m) => ({ x: m.mood_date, y: m.energy_level, display: `${m.energy_level}/5` })) },
        ],
        { minY: 0.5, maxY: 5.5, height: 220, emptyTitle: "No mood logs yet", emptySub: "Submit your first check-in on the left." }
      );

      // History cards
      const list = $("mood-history-list");
      if (!items.length) {
        list.innerHTML = `<div class="chart-empty"><strong>No mood logs yet</strong><span>Start tracking daily feelings to spot emotional patterns.</span></div>`;
      } else {
        list.innerHTML = items
          .slice(0, 18)
          .map(
            (m) => `
            <div class="log-card">
              <div class="log-top">
                <strong>${MOOD_EMOJI[m.mood_score] || "🙂"} ${esc(m.mood_label)} (${m.mood_score}/5)</strong>
                <button type="button" class="del-icon-btn del-mood" data-id="${m.id}" title="Delete">×</button>
              </div>
              <span style="font-size:11.5px;color:var(--ink-muted);">${esc(m.mood_date)} · Energy ${m.energy_level}/5 · ${esc(m.stress_tag)} stress</span>
              ${m.emotions.length ? `<div class="chip-grid">${m.emotions.map((e) => `<span class="pill-sm balanced">${esc(e)}</span>`).join("")}</div>` : ""}
              ${m.note ? `<p style="margin:2px 0 0;font-size:12.5px;color:var(--ink-soft);">${esc(m.note)}</p>` : ""}
            </div>`
          )
          .join("");
        list.querySelectorAll(".del-mood").forEach((b) => {
          b.addEventListener("click", async () => {
            await api(`/api/moods/${b.dataset.id}`, { method: "DELETE" });
            toast("Mood log removed.");
            loadMoods();
          });
        });
      }
    } catch {
      toast("Unable to load mood logs.", "err");
    }
  }

  // ------------------------------------------------------------------------
  // Daily Journal
  // ------------------------------------------------------------------------
  function setPrompt(next = false) {
    if (next) state.promptIdx = (state.promptIdx + 1) % JOURNAL_PROMPTS.length;
    $("journal-prompt-banner").textContent = `Prompt: "${JOURNAL_PROMPTS[state.promptIdx]}"`;
  }

  async function loadJournals(search = "") {
    try {
      const qs = search ? `?search=${encodeURIComponent(search)}` : "";
      const data = await api(`/api/journals${qs}`);
      const items = data.items || [];
      const list = $("journal-list");
      if (!items.length) {
        list.innerHTML = `<div class="chart-empty"><strong>${search ? "No matching entries" : "Your journal is blank"}</strong><span>${search ? "Try another keyword." : "Write a quick reflection to get local sentiment insights."}</span></div>`;
        return;
      }
      list.innerHTML = items
        .map((j) => {
          const badgeCls = j.sentiment_score >= 0.12 ? "strong" : j.sentiment_score <= -0.12 ? "strained" : "balanced";
          return `
            <article class="entry-card">
              <div class="entry-head">
                <div>
                  <h4>${esc(j.title)}</h4>
                  <span style="font-size:11px;color:var(--ink-muted);">${esc(fmtDateTime(j.created_at))} · ${j.word_count} words</span>
                </div>
                <span class="pill-sm ${badgeCls}">${esc(j.sentiment_label)} (${j.sentiment_score >= 0 ? "+" : ""}${j.sentiment_score.toFixed(2)})</span>
              </div>
              <p class="entry-body">${esc(j.content)}</p>
              <div class="entry-reflection">${esc(j.reflection)}</div>
              <div class="entry-foot">
                <div class="chip-grid">${j.tags.map((t) => `<span class="hint-pill">#${esc(t)}</span>`).join("")}</div>
                <div style="display:flex;gap:6px;">
                  <button type="button" class="btn btn-ghost btn-sm edit-journal" data-id="${j.id}">Edit</button>
                  <button type="button" class="del-icon-btn del-journal" data-id="${j.id}" title="Delete">×</button>
                </div>
              </div>
            </article>`;
        })
        .join("");

      list.querySelectorAll(".edit-journal").forEach((b) => {
        b.addEventListener("click", () => {
          const entry = items.find((x) => String(x.id) === b.dataset.id);
          if (!entry) return;
          $("journal-edit-id").value = String(entry.id);
          $("journal-title").value = entry.title;
          $("journal-content").value = entry.content;
          $("journal-tags").value = entry.tags.join(", ");
          $("journal-form-heading").textContent = "Edit Journal Entry";
          $("journal-submit-btn").textContent = "Update & Re-Analyze";
          $("journal-cancel-edit").hidden = false;
          updateJournalWords();
        });
      });

      list.querySelectorAll(".del-journal").forEach((b) => {
        b.addEventListener("click", async () => {
          await api(`/api/journals/${b.dataset.id}`, { method: "DELETE" });
          toast("Journal entry deleted.");
          loadJournals($("journal-search").value);
        });
      });
    } catch {
      toast("Failed to load journal entries.", "err");
    }
  }

  function resetJournalForm() {
    $("journal-edit-id").value = "";
    $("journal-form").reset();
    $("journal-form-heading").textContent = "New Journal Entry";
    $("journal-submit-btn").textContent = "Save & Analyze";
    $("journal-cancel-edit").hidden = true;
    updateJournalWords();
  }

  function updateJournalWords() {
    const words = $("journal-content").value.trim().split(/\s+/).filter(Boolean).length;
    $("journal-word-count").textContent = `${words} word${words === 1 ? "" : "s"}`;
  }

  // ------------------------------------------------------------------------
  // Wellness Goals & Guided Breathing
  // ------------------------------------------------------------------------
  async function loadGoals() {
    try {
      const data = await api("/api/goals");
      const items = data.items || [];
      const doneToday = items.filter((g) => g.completed_today).length;
      $("goals-summary-pill").textContent = `${doneToday}/${items.length} done today`;

      const list = $("goals-list");
      if (!items.length) {
        list.innerHTML = `<div class="chart-empty"><strong>No goals yet</strong><span>Add a habit above or click "+ Add to Daily Goals" on any predictor recommendation.</span></div>`;
        return;
      }
      list.innerHTML = items
        .map(
          (g) => `
          <div class="goal-row">
            <button type="button" class="goal-check ${g.completed_today ? "done" : ""}" data-id="${g.id}" aria-label="Toggle goal">${g.completed_today ? "✓" : ""}</button>
            <div class="goal-info">
              <strong class="${g.completed_today ? "done" : ""}">${esc(g.title)}</strong>
              <span>${esc(g.category)} · ${esc(g.target_label)} · ${g.total_completions} total check-ins</span>
            </div>
            <span class="streak-pill">🔥 ${g.streak}d</span>
            <button type="button" class="del-icon-btn del-goal" data-id="${g.id}" title="Delete">×</button>
          </div>`
        )
        .join("");

      list.querySelectorAll(".goal-check").forEach((b) => {
        b.addEventListener("click", async () => {
          await api(`/api/goals/${b.dataset.id}/toggle`, { method: "POST", body: JSON.stringify({}) });
          loadGoals();
        });
      });
      list.querySelectorAll(".del-goal").forEach((b) => {
        b.addEventListener("click", async () => {
          await api(`/api/goals/${b.dataset.id}`, { method: "DELETE" });
          toast("Goal removed.");
          loadGoals();
        });
      });
    } catch {
      toast("Unable to load goals.", "err");
    }
  }

  function stopBreathing() {
    clearInterval(state.breath.timer);
    state.breath.running = false;
    $("breath-orb").className = "breath-orb";
    $("breath-phase").textContent = "Ready";
    $("breath-count").textContent = "—";
    $("breath-toggle-btn").textContent = "Start Session";
  }

  function stepBreathPhase() {
    const mode = BREATH_MODES[state.breath.mode];
    const phase = mode.phases[state.breath.phaseIdx];
    const orb = $("breath-orb");
    orb.style.transitionDuration = `${phase.secs}s`;
    orb.className = `breath-orb ${phase.cls}`;
    $("breath-phase").textContent = phase.name;
    $("breath-count").textContent = String(phase.secs);
    state.breath.remaining = phase.secs;
  }

  function toggleBreathing() {
    if (state.breath.running) return stopBreathing();
    state.breath.running = true;
    state.breath.phaseIdx = 0;
    $("breath-toggle-btn").textContent = "Stop Session";
    stepBreathPhase();
    state.breath.timer = setInterval(() => {
      state.breath.remaining -= 1;
      if (state.breath.remaining <= 0) {
        const mode = BREATH_MODES[state.breath.mode];
        state.breath.phaseIdx = (state.breath.phaseIdx + 1) % mode.phases.length;
        if (state.breath.phaseIdx === 0) {
          state.breath.cycles += 1;
          $("breath-cycles").textContent = `${state.breath.cycles} cycle${state.breath.cycles === 1 ? "" : "s"}`;
        }
        stepBreathPhase();
      } else {
        $("breath-count").textContent = String(state.breath.remaining);
      }
    }, 1000);
  }

  // ------------------------------------------------------------------------
  // AI Wellness Coach
  // ------------------------------------------------------------------------
  function appendChatBubble(msg) {
    const box = $("chat-messages");
    const div = document.createElement("div");
    div.className = `msg ${msg.role} ${msg.safety_flag ? "safety" : ""}`;
    const bubble = document.createElement("div");
    bubble.className = "msg-bubble";
    bubble.innerHTML = msg.role === "assistant" ? renderSafeMarkdown(msg.content) : esc(msg.content);
    div.appendChild(bubble);

    if (msg.actions && msg.actions.length) {
      const act = document.createElement("div");
      act.className = "msg-actions";
      msg.actions.forEach((a) => {
        const btn = document.createElement("button");
        btn.type = "button";
        btn.className = "chip-btn";
        btn.textContent = a.label;
        btn.addEventListener("click", () => navigate(a.route));
        act.appendChild(btn);
      });
      div.appendChild(act);
    }

    box.appendChild(div);
    box.scrollTop = box.scrollHeight;
  }

  async function loadCoach() {
    try {
      const [hist, threadsData, summary, health] = await Promise.all([
        api(`/api/chat/history?session_id=${encodeURIComponent(state.sessionId)}`),
        api("/api/chat/threads"),
        api("/api/dashboard/summary"),
        api("/api/health"),
      ]);
      state.summary = summary;
      $("coach-mode-label").textContent =
        health.ai_coach_mode === "gemini"
          ? "Powered by Gemini + your live wellness context"
          : "Context-aware Mansik wellness engine (runs locally)";

      // Render saved threads list
      const tList = $("chat-threads-list");
      const threads = threadsData.threads || [];
      if (!threads.length) {
        tList.innerHTML = `<span style="font-size:11.5px;color:var(--ink-muted);">Your conversations will appear here.</span>`;
      } else {
        tList.innerHTML = threads
          .map(
            (t) => `
            <button type="button" class="thread-item ${t.session_id === state.sessionId ? "active" : ""}" data-sid="${esc(t.session_id)}">
              <span>${esc(t.title || "Wellness Chat")}</span>
              <small style="opacity:0.65;">${t.message_count}</small>
            </button>`
          )
          .join("");
        tList.querySelectorAll(".thread-item").forEach((btn) => {
          btn.addEventListener("click", () => {
            state.sessionId = btn.dataset.sid;
            localStorage.setItem("mansik_chat_session", state.sessionId);
            loadCoach();
          });
        });
      }

      const box = $("chat-messages");
      box.innerHTML = "";
      if (!hist.messages.length) {
        appendChatBubble({
          role: "assistant",
          content:
            "Hi! I'm **Mansik AI**, your personal mental wellness coach. I can interpret your predicted score, suggest realistic habit upgrades, guide you through anxious moments, or help plan better sleep. What's on your mind?",
          actions: [
            { label: "Run Score Predictor", route: "predictor" },
            { label: "Open Breathing Studio", route: "wellness" },
          ],
        });
      } else {
        hist.messages.forEach(appendChatBubble);
      }

      const ctx = $("coach-context-list");
      const rows = [];
      if (summary.latest_prediction) {
        const p = summary.latest_prediction;
        rows.push(["Latest ML Score", `${p.predicted_mental_health_score.toFixed(2)}/10 (${p.band})`]);
        rows.push(["Sleep / Screen", `${p.inputs.sleep_hours_per_night}h sleep · ${p.inputs.avg_daily_usage_hours}h screen`]);
      } else {
        rows.push(["Latest ML Score", "Not recorded yet"]);
      }
      if (summary.latest_mood) {
        rows.push(["Latest Mood", `${summary.latest_mood.mood_label} (${summary.latest_mood.mood_score}/5)`]);
      }
      rows.push(["Journal Streak", `${summary.journal_streak} day(s)`]);
      rows.push(["Today's Goals", `${summary.counts.goals_completed_today}/${summary.counts.goals} completed`]);
      ctx.innerHTML = rows.map(([k, v]) => `<div class="ctx-item"><span>${esc(k)}</span><strong>${esc(v)}</strong></div>`).join("");
    } catch {
      toast("Unable to load AI Coach.", "err");
    }
  }

  async function sendChatMessage(text) {
    const clean = text.trim();
    if (!clean) return;
    $("chat-input").value = "";
    appendChatBubble({ role: "user", content: clean });
    $("chat-send-btn").disabled = true;

    const typing = document.createElement("div");
    typing.className = "msg assistant";
    typing.innerHTML = `<div class="msg-bubble" style="opacity:0.7;">Thinking…</div>`;
    $("chat-messages").appendChild(typing);
    $("chat-messages").scrollTop = $("chat-messages").scrollHeight;

    try {
      const res = await api("/api/chat", {
        method: "POST",
        body: JSON.stringify({ session_id: state.sessionId, message: clean }),
      });
      typing.remove();
      appendChatBubble(res.assistant_message);
    } catch (err) {
      typing.remove();
      toast(err.message, "err");
    } finally {
      $("chat-send-btn").disabled = false;
      $("chat-input").focus();
    }
  }

  // ------------------------------------------------------------------------
  // Wire All Events
  // ------------------------------------------------------------------------
  function bindEvents() {
    // Navigation buttons
    document.querySelectorAll("[data-route]").forEach((btn) => {
      btn.addEventListener("click", () => navigate(btn.dataset.route));
    });
    document.querySelectorAll("[data-goto]").forEach((btn) => {
      btn.addEventListener("click", () => navigate(btn.dataset.goto));
    });
    $("quick-predict-btn").addEventListener("click", () => navigate("predictor"));

    // Confirm modal
    $("confirm-cancel").addEventListener("click", () => {
      $("confirm-modal").hidden = true;
      state.confirmCallback = null;
    });
    $("confirm-ok").addEventListener("click", async () => {
      $("confirm-modal").hidden = true;
      if (state.confirmCallback) await state.confirmCallback();
      state.confirmCallback = null;
    });

    // Export & Clear data
    $("export-btn").addEventListener("click", async () => {
      try {
        const data = await api("/api/export");
        const blob = new Blob([JSON.stringify(data, null, 2)], { type: "application/json" });
        const a = document.createElement("a");
        a.href = URL.createObjectURL(blob);
        a.download = `mansik-ai-export-${new Date().toISOString().slice(0, 10)}.json`;
        a.click();
        URL.revokeObjectURL(a.href);
        toast("Exported your wellness data as JSON.", "ok");
      } catch {
        toast("Export failed.", "err");
      }
    });
    $("reset-data-btn").addEventListener("click", () => {
      openConfirm(
        "Clear all local records?",
        "This permanently removes saved predictions, mood logs, journal entries, goals, and chat history from SQLite.",
        async () => {
          await api("/api/data/reset", { method: "DELETE" });
          state.lastResult = null;
          state.lastInputs = null;
          $("deep-results").hidden = true;
          showResultState("idle");
          toast("All local records cleared.", "ok");
          navigate("overview");
        }
      );
    });

    // Predictor controls
    $("preset-balanced").addEventListener("click", () => applyPreset("balanced"));
    $("preset-stressed").addEventListener("click", () => applyPreset("stressed"));
    document.querySelectorAll("#stress-group .seg-btn").forEach((b) => {
      b.addEventListener("click", () => setStressButton(b.dataset.value));
    });
    $("range-screen").addEventListener("input", () => {
      const v = parseFloat($("range-screen").value);
      $("avg_daily_usage_hours").value = v.toFixed(1);
      $("val-screen").textContent = `${v.toFixed(1)} hrs`;
      updateTimeBudget();
    });
    $("avg_daily_usage_hours").addEventListener("input", () => {
      const v = parseFloat($("avg_daily_usage_hours").value) || 0;
      $("range-screen").value = String(Math.min(14, v));
      $("val-screen").textContent = `${v.toFixed(1)} hrs`;
      updateTimeBudget();
    });
    ["sleep_hours_per_night", "study_hours", "physical_activity_hours"].forEach((id) => {
      $(id).addEventListener("input", updateTimeBudget);
    });
    $("predict-form").querySelectorAll("input, select").forEach((el) => {
      el.addEventListener("input", () => clearFieldErr(el));
      el.addEventListener("change", () => clearFieldErr(el));
    });
    $("predict-form").addEventListener("submit", async (e) => {
      e.preventDefault();
      clearAllFieldErrs($("predict-form"));
      const payload = collectPredictPayload();
      const errs = validatePredictPayload(payload);
      if (errs.length) {
        errs.forEach(([el, msg]) => setFieldErr(el, msg));
        errs[0][0]?.focus?.();
        toast("Please fill in the highlighted fields.", "err");
        return;
      }
      const btn = $("predict-submit-btn");
      btn.disabled = true;
      btn.classList.add("loading");
      showResultState("loading");
      try {
        const res = await api("/api/predict", { method: "POST", body: JSON.stringify(payload) });
        renderPredictionResult(res, payload);
        loadPredictionHistory();
        toast(`Score ready: ${res.predicted_mental_health_score.toFixed(2)}/10`, "ok");
      } catch (err) {
        if (err.status === 422 && Array.isArray(err.detail)) {
          err.detail.forEach((d) => {
            const field = Array.isArray(d.loc) ? d.loc[d.loc.length - 1] : null;
            if (field && $(field)) setFieldErr($(field), d.msg || "Invalid");
          });
        }
        $("res-error-title").textContent = "Prediction failed";
        $("res-error-copy").textContent = err.message;
        showResultState("error");
      } finally {
        btn.disabled = false;
        btn.classList.remove("loading");
      }
    });
    $("res-retry-btn").addEventListener("click", () => showResultState("idle"));
    ["wi-sleep", "wi-screen", "wi-unlocks", "wi-activity", "wi-study", "wi-stress"].forEach((id) => {
      $(id).addEventListener("input", scheduleSimulation);
      $(id).addEventListener("change", scheduleSimulation);
    });
    $("whatif-reset-btn").addEventListener("click", () => {
      if (state.lastInputs && state.lastResult) syncWhatIfControls(state.lastInputs, state.lastResult.predicted_mental_health_score);
    });

    // Analytics filters
    ["flt-academic", "flt-stress", "flt-gender"].forEach((id) => {
      $(id).addEventListener("change", loadAnalytics);
    });

    // Mood Tracker
    document.querySelectorAll("#mood-picker .mood-opt").forEach((b) => {
      b.addEventListener("click", () => {
        document.querySelectorAll("#mood-picker .mood-opt").forEach((x) => x.classList.remove("active"));
        b.classList.add("active");
        $("mood-score").value = b.dataset.score;
      });
    });
    document.querySelector('#mood-picker .mood-opt[data-score="4"]')?.classList.add("active");
    $("mood-energy").addEventListener("input", () => {
      $("mood-energy-val").textContent = `${$("mood-energy").value}/5`;
    });
    document.querySelectorAll("#emotion-chips .tag-chip").forEach((c) => {
      c.addEventListener("click", () => c.classList.toggle("active"));
    });
    $("mood-form").addEventListener("submit", async (e) => {
      e.preventDefault();
      const emotions = [...document.querySelectorAll("#emotion-chips .tag-chip.active")].map((c) => c.dataset.emotion);
      try {
        await api("/api/moods", {
          method: "POST",
          body: JSON.stringify({
            mood_score: parseInt($("mood-score").value, 10),
            energy_level: parseInt($("mood-energy").value, 10),
            stress_tag: $("mood-stress").value,
            emotions,
            note: $("mood-note").value.trim(),
          }),
        });
        $("mood-note").value = "";
        document.querySelectorAll("#emotion-chips .tag-chip").forEach((c) => c.classList.remove("active"));
        toast("Mood check-in saved!", "ok");
        loadMoods();
      } catch (err) {
        toast(err.message, "err");
      }
    });

    // Journal
    setPrompt(false);
    $("new-prompt-btn").addEventListener("click", () => setPrompt(true));
    $("journal-content").addEventListener("input", updateJournalWords);
    $("journal-cancel-edit").addEventListener("click", resetJournalForm);
    $("journal-search").addEventListener("input", () => loadJournals($("journal-search").value));
    $("journal-form").addEventListener("submit", async (e) => {
      e.preventDefault();
      clearAllFieldErrs($("journal-form"));
      const title = $("journal-title").value.trim();
      const content = $("journal-content").value.trim();
      const tags = $("journal-tags").value.split(",").map((t) => t.trim()).filter(Boolean);
      if (!title) return setFieldErr($("journal-title"), "Add a title.");
      if (content.length < 3) return setFieldErr($("journal-content"), "Write at least a few words.");

      const editId = $("journal-edit-id").value;
      try {
        if (editId) {
          await api(`/api/journals/${editId}`, { method: "PUT", body: JSON.stringify({ title, content, tags }) });
          toast("Journal updated & re-analyzed!", "ok");
        } else {
          await api("/api/journals", {
            method: "POST",
            body: JSON.stringify({ title, content, tags, prompt_used: JOURNAL_PROMPTS[state.promptIdx] }),
          });
          toast("Journal saved with sentiment insight!", "ok");
        }
        resetJournalForm();
        loadJournals($("journal-search").value);
      } catch (err) {
        toast(err.message, "err");
      }
    });

    // Goals & Breathing
    $("goal-form").addEventListener("submit", async (e) => {
      e.preventDefault();
      const title = $("goal-title").value.trim();
      if (title.length < 2) return toast("Enter a short goal title.", "err");
      try {
        await api("/api/goals", {
          method: "POST",
          body: JSON.stringify({ title, category: $("goal-category").value, target_label: "Daily" }),
        });
        $("goal-title").value = "";
        toast("Daily goal added!", "ok");
        loadGoals();
      } catch (err) {
        toast(err.message, "err");
      }
    });
    document.querySelectorAll("#breath-modes .chip-btn").forEach((b) => {
      b.addEventListener("click", () => {
        stopBreathing();
        document.querySelectorAll("#breath-modes .chip-btn").forEach((x) => x.classList.remove("active"));
        b.classList.add("active");
        state.breath.mode = b.dataset.mode;
        $("breath-desc").textContent = BREATH_MODES[b.dataset.mode].desc;
      });
    });
    $("breath-toggle-btn").addEventListener("click", toggleBreathing);

    // AI Coach
    $("chat-form").addEventListener("submit", (e) => {
      e.preventDefault();
      sendChatMessage($("chat-input").value);
    });
    document.querySelectorAll("#quick-prompts .chip-btn").forEach((b) => {
      b.addEventListener("click", () => sendChatMessage(b.dataset.prompt));
    });
    $("chat-clear-btn").addEventListener("click", async () => {
      await api(`/api/chat/history?session_id=${encodeURIComponent(state.sessionId)}`, { method: "DELETE" });
      toast("Conversation cleared.");
      loadCoach();
    });
    $("chat-new-thread-btn").addEventListener("click", async () => {
      try {
        const th = await api("/api/chat/threads", { method: "POST", body: JSON.stringify({ title: "New Wellness Chat" }) });
        state.sessionId = th.session_id;
        localStorage.setItem("mansik_chat_session", state.sessionId);
        loadCoach();
      } catch (err) {
        toast(err.message, "err");
      }
    });

    // Monthly Calendar Navigation
    $("cal-prev-btn").addEventListener("click", () => {
      state.calDate = new Date(state.calDate.getFullYear(), state.calDate.getMonth() - 1, 1);
      loadMoods();
    });
    $("cal-next-btn").addEventListener("click", () => {
      state.calDate = new Date(state.calDate.getFullYear(), state.calDate.getMonth() + 1, 1);
      loadMoods();
    });

    // Weekly PDF Wellness Reports
    ["pdf-report-btn", "top-pdf-btn", "overview-pdf-btn"].forEach((id) => {
      const btn = $(id);
      if (btn) btn.addEventListener("click", downloadWeeklyPDF);
    });

    // Auth & Private Profile Modal
    $("account-btn").addEventListener("click", openAuthModal);
    $("top-auth-btn").addEventListener("click", openAuthModal);
    $("auth-close-btn").addEventListener("click", () => { $("auth-modal").hidden = true; });
    $("tab-login").addEventListener("click", () => switchAuthTab("login"));
    $("tab-register").addEventListener("click", () => switchAuthTab("register"));

    $("login-form").addEventListener("submit", async (e) => {
      e.preventDefault();
      $("login-err").textContent = "";
      try {
        const res = await api("/api/auth/login", {
          method: "POST",
          body: JSON.stringify({
            email: $("login-email").value.trim(),
            password: $("login-password").value,
          }),
        });
        state.user = res.user;
        updateAccountUI();
        $("auth-modal").hidden = true;
        toast(`Welcome back, ${res.user.name}!`, "ok");
        navigate(state.route);
      } catch (err) {
        $("login-err").textContent = err.message;
      }
    });

    $("register-form").addEventListener("submit", async (e) => {
      e.preventDefault();
      $("reg-err").textContent = "";
      try {
        const res = await api("/api/auth/register", {
          method: "POST",
          body: JSON.stringify({
            name: $("reg-name").value.trim(),
            email: $("reg-email").value.trim(),
            password: $("reg-password").value,
            migrate_guest_data: $("reg-migrate").checked,
          }),
        });
        state.user = res.user;
        updateAccountUI();
        $("auth-modal").hidden = true;
        toast(`Account created! Welcome, ${res.user.name}.`, "ok");
        navigate(state.route);
      } catch (err) {
        $("reg-err").textContent = err.message;
      }
    });

    $("profile-form").addEventListener("submit", async (e) => {
      e.preventDefault();
      try {
        const res = await api("/api/auth/profile", {
          method: "PUT",
          body: JSON.stringify({
            name: $("prof-name").value.trim(),
            focus_goal: $("prof-focus").value.trim(),
            sleep_target_hours: parseFloat($("prof-sleep").value) || 7.5,
            screen_limit_hours: parseFloat($("prof-screen").value) || 3.0,
            academic_level: $("prof-academic").value,
          }),
        });
        state.user = res.user;
        updateAccountUI();
        $("auth-modal").hidden = true;
        toast("Profile updated!", "ok");
      } catch (err) {
        toast(err.message, "err");
      }
    });

    $("logout-btn").addEventListener("click", async () => {
      await api("/api/auth/logout", { method: "POST" });
      state.user = null;
      state.lastResult = null;
      state.lastInputs = null;
      $("deep-results").hidden = true;
      updateAccountUI();
      $("auth-modal").hidden = true;
      toast("Signed out securely.");
      navigate("overview");
    });
  }

  // ------------------------------------------------------------------------
  // Auth, Profile & Weekly PDF Helpers
  // ------------------------------------------------------------------------
  function updateAccountUI() {
    const u = state.user;
    if (u) {
      $("account-avatar").textContent = (u.name || "U").slice(0, 1).toUpperCase();
      $("account-name").textContent = u.name;
      $("account-sub").textContent = u.email;
      $("top-auth-btn").textContent = u.name.split(" ")[0];
    } else {
      $("account-avatar").textContent = "G";
      $("account-name").textContent = "Guest Mode";
      $("account-sub").textContent = "Sign in for private sync";
      $("top-auth-btn").textContent = "Sign In";
    }
  }

  function switchAuthTab(tab) {
    $("tab-login").classList.toggle("active", tab === "login");
    $("tab-register").classList.toggle("active", tab === "register");
    $("login-form").hidden = tab !== "login";
    $("register-form").hidden = tab !== "register";
    $("login-err").textContent = "";
    $("reg-err").textContent = "";
  }

  function openAuthModal() {
    $("auth-modal").hidden = false;
    if (state.user) {
      $("auth-modal-title").textContent = "Your Wellness Profile";
      $("auth-forms-wrap").hidden = true;
      $("profile-wrap").hidden = false;
      $("prof-name").value = state.user.name || "";
      $("prof-email").value = state.user.email || "";
      $("prof-focus").value = state.user.focus_goal || "";
      $("prof-sleep").value = String(state.user.sleep_target_hours ?? 7.5);
      $("prof-screen").value = String(state.user.screen_limit_hours ?? 3.0);
      $("prof-academic").value = state.user.academic_level || "Undergraduate";
    } else {
      $("auth-modal-title").textContent = "Sign In to Mansik AI";
      $("auth-forms-wrap").hidden = false;
      $("profile-wrap").hidden = true;
      switchAuthTab("login");
    }
  }

  async function checkAuth() {
    try {
      const data = await api("/api/auth/me");
      state.user = data.authenticated ? data.user : null;
      updateAccountUI();
    } catch {
      state.user = null;
      updateAccountUI();
    }
  }

  async function downloadWeeklyPDF() {
    try {
      toast("Generating your Weekly PDF Report…");
      const res = await fetch("/api/reports/weekly/pdf");
      if (!res.ok) throw new Error("Could not generate PDF report.");
      const blob = await res.blob();
      const a = document.createElement("a");
      a.href = URL.createObjectURL(blob);
      a.download = `mansik-weekly-report-${new Date().toISOString().slice(0, 10)}.pdf`;
      a.click();
      URL.revokeObjectURL(a.href);
      toast("Weekly PDF Wellness Report downloaded!", "ok");
    } catch (err) {
      toast(err.message, "err");
    }
  }

  // ------------------------------------------------------------------------
  // Bootstrap
  // ------------------------------------------------------------------------
  initTheme();
  bindEvents();
  window.MansikCharts.renderGauge($("predictor-idle-gauge"), null, { lightOnDark: isDark() });
  updateTimeBudget();
  checkHealth();
  checkAuth().then(() => loadOverview());
})();
