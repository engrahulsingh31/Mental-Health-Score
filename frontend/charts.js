/* ==========================================================================
   Mansik AI — Zero-Dependency Interactive SVG Chart Engine
   All charts support dark/light themes via CSS vars, responsive sizing,
   smooth animations, and crisp hover tooltips.
   ========================================================================== */
(() => {
  "use strict";

  const SVG_NS = "http://www.w3.org/2000/svg";

  function el(tag, attrs = {}, parent = null) {
    const node = document.createElementNS(SVG_NS, tag);
    for (const [k, v] of Object.entries(attrs)) {
      node.setAttribute(k, String(v));
    }
    if (parent) parent.appendChild(node);
    return node;
  }

  function clearAndPrep(container) {
    if (!container) return null;
    container.innerHTML = "";
    let tip = container.querySelector(".chart-tooltip");
    if (!tip) {
      tip = document.createElement("div");
      tip.className = "chart-tooltip";
      container.appendChild(tip);
    }
    return tip;
  }

  function showTip(container, tip, x, y, html) {
    tip.innerHTML = html;
    const rect = container.getBoundingClientRect();
    const clampedX = Math.max(54, Math.min(rect.width - 54, x));
    const clampedY = Math.max(36, y);
    tip.style.left = `${clampedX}px`;
    tip.style.top = `${clampedY}px`;
    tip.classList.add("show");
  }

  function hideTip(tip) {
    tip.classList.remove("show");
  }

  function emptyMsg(container, text, sub = "") {
    if (!container) return;
    container.innerHTML = `<div class="chart-empty"><strong>${escapeHtml(text)}</strong>${sub ? `<span>${escapeHtml(sub)}</span>` : ""}</div>`;
  }

  function escapeHtml(s) {
    return String(s ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function cssVar(name, fallback) {
    return getComputedStyle(document.documentElement).getPropertyValue(name).trim() || fallback;
  }

  // ------------------------------------------------------------------------
  // 1. Radial Score Gauge (with optional CI arc)
  // ------------------------------------------------------------------------
  function renderGauge(container, score, opts = {}) {
    if (!container) return;
    const {
      lightOnDark = true,
      ciLow = null,
      ciHigh = null,
      showLabel = true,
      subtitle = "",
    } = opts;
    container.innerHTML = "";

    const svg = el("svg", { viewBox: "0 0 240 164", class: "gauge-svg" });
    svg.style.width = "100%";
    svg.style.display = "block";
    svg.style.overflow = "visible";

    const gradId = `g-${Math.random().toString(36).slice(2, 8)}`;
    const defs = el("defs", {}, svg);
    const grad = el("linearGradient", { id: gradId, x1: "0%", y1: "0%", x2: "100%", y2: "0%" }, defs);
    el("stop", { offset: "0%", "stop-color": "#fb7185" }, grad);
    el("stop", { offset: "45%", "stop-color": "#fbbf24" }, grad);
    el("stop", { offset: "100%", "stop-color": "#2dd4bf" }, grad);

    const cx = 120, cy = 128, r = 92;
    const startAngle = Math.PI * 1.08;
    const totalArc = Math.PI * 1.16;

    function pt(frac) {
      const a = startAngle - frac * totalArc;
      return [cx + r * Math.cos(a), cy - r * Math.sin(a)];
    }

    function arcPath(f0, f1) {
      const [x0, y0] = pt(f0);
      const [x1, y1] = pt(f1);
      const large = Math.abs(f1 - f0) * totalArc > Math.PI ? 1 : 0;
      return `M ${x0.toFixed(2)} ${y0.toFixed(2)} A ${r} ${r} 0 ${large} 1 ${x1.toFixed(2)} ${y1.toFixed(2)}`;
    }

    const trackColor = lightOnDark ? "rgba(255,255,255,0.14)" : "rgba(15, 76, 70, 0.11)";
    el("path", { d: arcPath(0, 1), fill: "none", stroke: trackColor, "stroke-width": 15, "stroke-linecap": "round" }, svg);

    // Subtle ticks
    for (let i = 0; i <= 10; i += 2) {
      const f = i / 10;
      const a = startAngle - f * totalArc;
      const x1 = cx + (r - 12) * Math.cos(a), y1 = cy - (r - 12) * Math.sin(a);
      const x2 = cx + (r - 18) * Math.cos(a), y2 = cy - (r - 18) * Math.sin(a);
      el("line", {
        x1: x1.toFixed(1), y1: y1.toFixed(1), x2: x2.toFixed(1), y2: y2.toFixed(1),
        stroke: lightOnDark ? "rgba(255,255,255,0.28)" : "rgba(15, 76, 70, 0.24)",
        "stroke-width": 1.5,
      }, svg);
    }

    if (ciLow !== null && ciHigh !== null) {
      const f0 = Math.max(0, Math.min(1, ciLow / 10));
      const f1 = Math.max(0, Math.min(1, ciHigh / 10));
      el("path", {
        d: arcPath(f0, f1), fill: "none",
        stroke: lightOnDark ? "rgba(94,234,212,0.34)" : "rgba(14, 165, 164, 0.22)",
        "stroke-width": 23, "stroke-linecap": "round",
      }, svg);
    }

    if (typeof score === "number" && !Number.isNaN(score)) {
      const clamped = Math.max(0, Math.min(10, score));
      const fill = el("path", {
        d: arcPath(0, Math.max(0.015, clamped / 10)),
        fill: "none", stroke: `url(#${gradId})`,
        "stroke-width": 15, "stroke-linecap": "round",
      }, svg);
      const len = fill.getTotalLength();
      fill.style.strokeDasharray = `${len}`;
      fill.style.strokeDashoffset = `${len}`;
      fill.style.transition = "stroke-dashoffset 1s cubic-bezier(0.22, 1, 0.36, 1)";
      requestAnimationFrame(() => { fill.style.strokeDashoffset = "0"; });

      const [kx, ky] = pt(clamped / 10);
      el("circle", { cx: kx, cy: ky, r: 6.5, fill: "#ffffff", stroke: "#0f766e", "stroke-width": 2.5 }, svg);

      if (showLabel) {
        const txt = el("text", {
          x: cx, y: cy - 6, "text-anchor": "middle",
          fill: lightOnDark ? "#ffffff" : cssVar("--ink", "#0f211d"),
          "font-family": "JetBrains Mono, monospace", "font-size": 40, "font-weight": 700,
        }, svg);
        txt.textContent = clamped.toFixed(2);
        const sub = el("text", {
          x: cx, y: cy + 16, "text-anchor": "middle",
          fill: lightOnDark ? "rgba(236,251,247,0.65)" : cssVar("--ink-muted", "#64748b"),
          "font-family": "Inter, sans-serif", "font-size": 12, "font-weight": 500,
        }, svg);
        sub.textContent = subtitle || "out of 10";
      }
    } else if (showLabel) {
      const txt = el("text", {
        x: cx, y: cy - 2, "text-anchor": "middle",
        fill: lightOnDark ? "rgba(236,251,247,0.5)" : cssVar("--ink-muted", "#94a3b8"),
        "font-family": "JetBrains Mono, monospace", "font-size": 34, "font-weight": 600,
      }, svg);
      txt.textContent = "—";
    }

    container.appendChild(svg);
  }

  // ------------------------------------------------------------------------
  // 2. Diverging Horizontal Waterfall / Impact Chart (Explainable AI & Corr)
  // ------------------------------------------------------------------------
  function renderDivergingBars(container, items, opts = {}) {
    if (!items || !items.length) return emptyMsg(container, "No impact data yet");
    const { valueKey = "impact", labelKey = "label", maxAbs = null, unit = "" } = opts;
    const tip = clearAndPrep(container);

    const rowH = 30;
    const padL = 136, padR = 54, padT = 14, padB = 18;
    const W = 520;
    const H = padT + padB + items.length * rowH;
    const plotW = W - padL - padR;
    const midX = padL + plotW / 2;
    const limit = maxAbs || Math.max(0.2, ...items.map((d) => Math.abs(d[valueKey]))) * 1.1;

    const svg = el("svg", { viewBox: `0 0 ${W} ${H}` });
    svg.style.width = "100%";
    svg.style.display = "block";

    el("line", {
      x1: midX, y1: padT - 4, x2: midX, y2: H - padB + 4,
      stroke: cssVar("--line-strong", "#cbd5e1"), "stroke-width": 1.5, "stroke-dasharray": "3 3",
    }, svg);

    items.forEach((d, i) => {
      const val = Number(d[valueKey]) || 0;
      const y = padT + i * rowH;
      const barW = Math.max(2, (Math.abs(val) / limit) * (plotW / 2));
      const x = val >= 0 ? midX : midX - barW;
      const color = val > 0.005 ? cssVar("--emerald", "#10b981") : val < -0.005 ? cssVar("--coral", "#e11d48") : cssVar("--ink-muted", "#94a3b8");

      const lbl = el("text", {
        x: padL - 10, y: y + rowH / 2 + 4, "text-anchor": "end",
        fill: cssVar("--ink-soft", "#475569"), "font-size": 11.5, "font-weight": 600,
        "font-family": "Inter, sans-serif",
      }, svg);
      lbl.textContent = String(d[labelKey]).slice(0, 20);

      const bar = el("rect", {
        x, y: y + 6, width: barW, height: rowH - 12, rx: 5, fill: color, opacity: 0.88,
      }, svg);
      bar.style.cursor = "pointer";
      bar.addEventListener("mousemove", (e) => {
        const r = container.getBoundingClientRect();
        const extra = d.value !== undefined ? `<br>Yours: <b>${escapeHtml(d.value)}</b> · Avg: ${escapeHtml(d.baseline_value)}` : "";
        showTip(container, tip, e.clientX - r.left, e.clientY - r.top, `<b>${escapeHtml(d[labelKey])}</b>: ${val >= 0 ? "+" : ""}${val.toFixed(2)}${unit}${extra}`);
      });
      bar.addEventListener("mouseleave", () => hideTip(tip));

      const vTxt = el("text", {
        x: val >= 0 ? midX + barW + 6 : midX - barW - 6,
        y: y + rowH / 2 + 4,
        "text-anchor": val >= 0 ? "start" : "end",
        fill: color, "font-family": "JetBrains Mono, monospace", "font-size": 10.5, "font-weight": 700,
      }, svg);
      vTxt.textContent = `${val >= 0 ? "+" : ""}${val.toFixed(2)}${unit}`;
    });

    container.insertBefore(svg, tip);
  }

  // ------------------------------------------------------------------------
  // 3. Horizontal Ranked Bar Chart
  // ------------------------------------------------------------------------
  function renderHorizontalBars(container, items, opts = {}) {
    if (!items || !items.length) return emptyMsg(container, "No data available");
    const { labelKey = "label", valueKey = "value", color = "#0d9488", maxVal = null, suffix = "", subKey = null } = opts;
    const tip = clearAndPrep(container);

    const rowH = 28;
    const padL = 122, padR = 54, padT = 10, padB = 10;
    const W = 500;
    const H = padT + padB + items.length * rowH;
    const plotW = W - padL - padR;
    const top = maxVal || Math.max(...items.map((d) => d[valueKey]), 0.01) * 1.12;

    const svg = el("svg", { viewBox: `0 0 ${W} ${H}` });
    svg.style.width = "100%";
    svg.style.display = "block";

    items.forEach((d, i) => {
      const y = padT + i * rowH;
      const val = Number(d[valueKey]) || 0;
      const w = Math.max(3, (val / top) * plotW);

      const lbl = el("text", {
        x: padL - 10, y: y + rowH / 2 + 4, "text-anchor": "end",
        fill: cssVar("--ink-soft", "#475569"), "font-size": 11.5, "font-weight": 600,
      }, svg);
      lbl.textContent = String(d[labelKey]).slice(0, 18);

      el("rect", { x: padL, y: y + 6, width: plotW, height: rowH - 12, rx: 5, fill: cssVar("--surface-hover", "#e2e8f0") }, svg);
      const bar = el("rect", { x: padL, y: y + 6, width: w, height: rowH - 12, rx: 5, fill: color, opacity: 0.9 }, svg);
      bar.style.cursor = "pointer";
      bar.addEventListener("mousemove", (e) => {
        const r = container.getBoundingClientRect();
        const extra = subKey && d[subKey] !== undefined ? ` (n=${d[subKey]})` : "";
        showTip(container, tip, e.clientX - r.left, e.clientY - r.top, `<b>${escapeHtml(d[labelKey])}</b>: ${val.toFixed(suffix === "%" ? 1 : 2)}${suffix}${extra}`);
      });
      bar.addEventListener("mouseleave", () => hideTip(tip));

      const vt = el("text", {
        x: padL + plotW + 8, y: y + rowH / 2 + 4, "text-anchor": "start",
        fill: cssVar("--ink", "#0f211d"), "font-family": "JetBrains Mono, monospace", "font-size": 10.5, "font-weight": 600,
      }, svg);
      vt.textContent = `${val.toFixed(suffix === "%" ? 1 : 2)}${suffix}`;
    });

    container.insertBefore(svg, tip);
  }

  // ------------------------------------------------------------------------
  // 4. Vertical Histogram / Bar Chart
  // ------------------------------------------------------------------------
  function renderHistogram(container, items) {
    if (!items || !items.length) return emptyMsg(container, "No histogram data");
    const tip = clearAndPrep(container);

    const W = 500, H = 240, padL = 38, padR = 14, padT = 18, padB = 34;
    const plotW = W - padL - padR, plotH = H - padT - padB;
    const maxC = Math.max(...items.map((d) => d.count), 1);

    const svg = el("svg", { viewBox: `0 0 ${W} ${H}` });
    svg.style.width = "100%";
    svg.style.display = "block";

    const defs = el("defs", {}, svg);
    const gid = `h-${Math.random().toString(36).slice(2, 7)}`;
    const gr = el("linearGradient", { id: gid, x1: "0", y1: "0", x2: "0", y2: "1" }, defs);
    el("stop", { offset: "0%", "stop-color": "#14b8a6" }, gr);
    el("stop", { offset: "100%", "stop-color": "#6366f1", "stop-opacity": "0.65" }, gr);

    for (let i = 0; i <= 3; i++) {
      const y = padT + (i / 3) * plotH;
      el("line", { x1: padL, y1: y, x2: W - padR, y2: y, stroke: cssVar("--line", "#e2e8f0") }, svg);
      const t = el("text", { x: padL - 6, y: y + 4, "text-anchor": "end", fill: cssVar("--ink-muted", "#64748b"), "font-size": 10, "font-family": "JetBrains Mono, monospace" }, svg);
      t.textContent = Math.round(maxC * (1 - i / 3));
    }

    const gap = 5;
    const bw = (plotW - gap * (items.length - 1)) / items.length;
    items.forEach((d, i) => {
      const h = (d.count / maxC) * plotH;
      const x = padL + i * (bw + gap);
      const y = padT + plotH - h;
      const rect = el("rect", { x, y, width: bw, height: Math.max(2, h), rx: 4, fill: `url(#${gid})` }, svg);
      rect.style.cursor = "pointer";
      rect.addEventListener("mousemove", (e) => {
        const r = container.getBoundingClientRect();
        showTip(container, tip, e.clientX - r.left, e.clientY - r.top, `Score <b>${escapeHtml(d.range)}</b>: ${d.count} students`);
      });
      rect.addEventListener("mouseleave", () => hideTip(tip));

      if (i % 2 === 0) {
        const lx = el("text", { x: x + bw / 2, y: H - 12, "text-anchor": "middle", fill: cssVar("--ink-muted", "#64748b"), "font-size": 9.5, "font-family": "JetBrains Mono, monospace" }, svg);
        lx.textContent = d.range.split("–")[0];
      }
    });

    container.insertBefore(svg, tip);
  }

  // ------------------------------------------------------------------------
  // 5. Multi-series Area/Line Chart (Trends)
  // ------------------------------------------------------------------------
  function renderLineChart(container, series, opts = {}) {
    const hasData = series.some((s) => s.points && s.points.length > 0);
    if (!hasData) {
      return emptyMsg(container, opts.emptyTitle || "No trend data yet", opts.emptySub || "Log a score prediction or mood check-in to start charting progress.");
    }
    const tip = clearAndPrep(container);
    const { minY = 0, maxY = 10, height = 250 } = opts;
    const W = 720, H = height, padL = 38, padR = 20, padT = 18, padB = 30;
    const plotW = W - padL - padR, plotH = H - padT - padB;
    const maxLen = Math.max(...series.map((s) => s.points.length), 2);

    const svg = el("svg", { viewBox: `0 0 ${W} ${H}` });
    svg.style.width = "100%";
    svg.style.display = "block";

    for (let i = 0; i <= 4; i++) {
      const y = padT + (i / 4) * plotH;
      const val = maxY - (i / 4) * (maxY - minY);
      el("line", { x1: padL, y1: y, x2: W - padR, y2: y, stroke: cssVar("--line", "#e2e8f0") }, svg);
      const t = el("text", { x: padL - 8, y: y + 4, "text-anchor": "end", fill: cssVar("--ink-muted", "#64748b"), "font-size": 10.5, "font-family": "JetBrains Mono, monospace" }, svg);
      t.textContent = val.toFixed(0);
    }

    series.forEach((s, si) => {
      if (!s.points || !s.points.length) return;
      const coords = s.points.map((p, idx) => {
        const x = s.points.length === 1 ? padL + plotW / 2 : padL + (idx / (maxLen - 1)) * plotW;
        const y = padT + (1 - (Math.max(minY, Math.min(maxY, p.y)) - minY) / (maxY - minY)) * plotH;
        return { x, y, raw: p };
      });

      if (coords.length > 1) {
        const lineD = coords.map((c, i) => `${i === 0 ? "M" : "L"} ${c.x.toFixed(1)} ${c.y.toFixed(1)}`).join(" ");
        const areaD = `${lineD} L ${coords[coords.length - 1].x.toFixed(1)} ${(padT + plotH).toFixed(1)} L ${coords[0].x.toFixed(1)} ${(padT + plotH).toFixed(1)} Z`;
        const gid = `lg-${si}-${Math.random().toString(36).slice(2, 6)}`;
        const defs = el("defs", {}, svg);
        const gr = el("linearGradient", { id: gid, x1: "0", y1: "0", x2: "0", y2: "1" }, defs);
        el("stop", { offset: "0%", "stop-color": s.color, "stop-opacity": "0.26" }, gr);
        el("stop", { offset: "100%", "stop-color": s.color, "stop-opacity": "0.0" }, gr);
        el("path", { d: areaD, fill: `url(#${gid})` }, svg);
        el("path", { d: lineD, fill: "none", stroke: s.color, "stroke-width": 2.6, "stroke-linecap": "round", "stroke-linejoin": "round" }, svg);
      }

      coords.forEach((c) => {
        const dot = el("circle", { cx: c.x, cy: c.y, r: 4.5, fill: s.color, stroke: cssVar("--surface", "#fff"), "stroke-width": 2 }, svg);
        dot.style.cursor = "pointer";
        dot.addEventListener("mousemove", (e) => {
          const r = container.getBoundingClientRect();
          showTip(container, tip, e.clientX - r.left, e.clientY - r.top, `<b>${escapeHtml(s.name)}</b>: ${escapeHtml(c.raw.display || c.raw.y.toFixed(2))}<br>${escapeHtml(c.raw.x)}`);
        });
        dot.addEventListener("mouseleave", () => hideTip(tip));
      });
    });

    container.insertBefore(svg, tip);
  }

  // ------------------------------------------------------------------------
  // 6. Radar / Spider Chart (Your Habits vs Dataset Benchmark)
  // ------------------------------------------------------------------------
  function renderRadar(container, axes, userVals, avgVals) {
    if (!axes || !axes.length) return emptyMsg(container, "No benchmark data");
    const tip = clearAndPrep(container);
    const W = 320, H = 260, cx = 160, cy = 132, R = 84;
    const svg = el("svg", { viewBox: `0 0 ${W} ${H}` });
    svg.style.width = "100%";
    svg.style.maxWidth = "340px";
    svg.style.margin = "0 auto";
    svg.style.display = "block";

    const N = axes.length;
    const angleFor = (i) => -Math.PI / 2 + (i / N) * Math.PI * 2;

    for (let ring = 1; ring <= 4; ring++) {
      const rr = (ring / 4) * R;
      const pts = axes.map((_, i) => {
        const a = angleFor(i);
        return `${(cx + rr * Math.cos(a)).toFixed(1)},${(cy + rr * Math.sin(a)).toFixed(1)}`;
      }).join(" ");
      el("polygon", { points: pts, fill: "none", stroke: cssVar("--line-strong", "#cbd5e1"), "stroke-width": 1 }, svg);
    }

    axes.forEach((lbl, i) => {
      const a = angleFor(i);
      const x2 = cx + R * Math.cos(a), y2 = cy + R * Math.sin(a);
      el("line", { x1: cx, y1: cy, x2, y2, stroke: cssVar("--line", "#e2e8f0") }, svg);
      const tx = cx + (R + 22) * Math.cos(a), ty = cy + (R + 18) * Math.sin(a) + 4;
      const t = el("text", { x: tx, y: ty, "text-anchor": "middle", fill: cssVar("--ink-soft", "#475569"), "font-size": 10.5, "font-weight": 600 }, svg);
      t.textContent = lbl;
    });

    function poly(vals, fill, stroke, dash = "") {
      const pts = vals.map((v, i) => {
        const a = angleFor(i);
        const rr = Math.max(0.08, Math.min(1, v)) * R;
        return `${(cx + rr * Math.cos(a)).toFixed(1)},${(cy + rr * Math.sin(a)).toFixed(1)}`;
      }).join(" ");
      const attrs = { points: pts, fill, stroke, "stroke-width": 2.2 };
      if (dash) attrs["stroke-dasharray"] = dash;
      el("polygon", attrs, svg);
    }

    poly(avgVals, "rgba(99,102,241,0.14)", "#6366f1", "4 3");
    if (userVals) {
      poly(userVals, "rgba(20,184,166,0.28)", "#0d9488");
      userVals.forEach((v, i) => {
        const a = angleFor(i);
        const rr = Math.max(0.08, Math.min(1, v)) * R;
        const c = el("circle", { cx: cx + rr * Math.cos(a), cy: cy + rr * Math.sin(a), r: 4, fill: "#0d9488", stroke: "#fff", "stroke-width": 1.5 }, svg);
        c.addEventListener("mousemove", (e) => {
          const r = container.getBoundingClientRect();
          showTip(container, tip, e.clientX - r.left, e.clientY - r.top, `<b>${escapeHtml(axes[i])}</b>: ${Math.round(v * 100)}% vs avg ${Math.round(avgVals[i] * 100)}%`);
        });
        c.addEventListener("mouseleave", () => hideTip(tip));
      });
    }

    const leg = el("text", { x: W / 2, y: H - 6, "text-anchor": "middle", fill: cssVar("--ink-muted", "#64748b"), "font-size": 10 }, svg);
    leg.textContent = userVals ? "Teal = Your latest reading · Indigo dashed = Dataset avg" : "Indigo dashed = Dataset benchmark (run a prediction to overlay yours)";

    container.insertBefore(svg, tip);
  }

  // ------------------------------------------------------------------------
  // 7. Interactive Scatter Plot (Screen Time vs Mental Health Score)
  // ------------------------------------------------------------------------
  function renderScatter(container, points, userPoint = null) {
    if (!points || !points.length) return emptyMsg(container, "No scatter points");
    const tip = clearAndPrep(container);
    const W = 720, H = 290, padL = 42, padR = 20, padT = 18, padB = 38;
    const plotW = W - padL - padR, plotH = H - padT - padB;
    const maxX = 9.5, minY = 3.2, maxY = 10;

    const sx = (x) => padL + (Math.max(0, Math.min(maxX, x)) / maxX) * plotW;
    const sy = (y) => padT + (1 - (Math.max(minY, Math.min(maxY, y)) - minY) / (maxY - minY)) * plotH;

    const svg = el("svg", { viewBox: `0 0 ${W} ${H}` });
    svg.style.width = "100%";
    svg.style.display = "block";

    for (let yv = 4; yv <= 10; yv += 2) {
      el("line", { x1: padL, y1: sy(yv), x2: W - padR, y2: sy(yv), stroke: cssVar("--line", "#e2e8f0") }, svg);
      const t = el("text", { x: padL - 8, y: sy(yv) + 4, "text-anchor": "end", fill: cssVar("--ink-muted", "#64748b"), "font-size": 10.5, "font-family": "JetBrains Mono, monospace" }, svg);
      t.textContent = yv;
    }
    for (let xv = 0; xv <= 9; xv += 2) {
      const t = el("text", { x: sx(xv), y: H - 14, "text-anchor": "middle", fill: cssVar("--ink-muted", "#64748b"), "font-size": 10.5, "font-family": "JetBrains Mono, monospace" }, svg);
      t.textContent = `${xv}h`;
    }

    points.forEach((p) => {
      const high = p.stress === "High" || p.stress === "Very High";
      const c = el("circle", {
        cx: sx(p.screen), cy: sy(p.score), r: 4.3,
        fill: high ? "#f43f5e" : "#14b8a6", opacity: 0.62,
      }, svg);
      c.style.cursor = "pointer";
      c.addEventListener("mousemove", (e) => {
        const r = container.getBoundingClientRect();
        showTip(container, tip, e.clientX - r.left, e.clientY - r.top, `<b>${escapeHtml(p.platform)}</b> · ${escapeHtml(p.stress)}<br>Screen: ${p.screen}h · Sleep: ${p.sleep}h<br>Score: <b>${p.score.toFixed(1)}/10</b>`);
      });
      c.addEventListener("mouseleave", () => hideTip(tip));
    });

    if (userPoint) {
      el("circle", { cx: sx(userPoint.screen), cy: sy(userPoint.score), r: 12, fill: "rgba(245,158,11,0.25)" }, svg);
      const uc = el("circle", { cx: sx(userPoint.screen), cy: sy(userPoint.score), r: 6.5, fill: "#f59e0b", stroke: "#fff", "stroke-width": 2.2 }, svg);
      uc.addEventListener("mousemove", (e) => {
        const r = container.getBoundingClientRect();
        showTip(container, tip, e.clientX - r.left, e.clientY - r.top, `<b>You (Latest Reading)</b><br>Screen: ${userPoint.screen}h · Score: <b>${userPoint.score.toFixed(2)}/10</b>`);
      });
      uc.addEventListener("mouseleave", () => hideTip(tip));
    }

    container.insertBefore(svg, tip);
  }

  // ------------------------------------------------------------------------
  // 8. Heatmap Matrix (Stress × Sleep Hours)
  // ------------------------------------------------------------------------
  function renderHeatmap(container, rows, sleepLabels) {
    if (!rows || !rows.length) return emptyMsg(container, "No heatmap data");
    const tip = clearAndPrep(container);
    const W = 500, H = 225, padL = 82, padT = 26, padR = 12, padB = 14;
    const cols = sleepLabels.length;
    const cw = (W - padL - padR) / cols;
    const ch = (H - padT - padB) / rows.length;

    const svg = el("svg", { viewBox: `0 0 ${W} ${H}` });
    svg.style.width = "100%";
    svg.style.display = "block";

    sleepLabels.forEach((lbl, ci) => {
      const t = el("text", { x: padL + ci * cw + cw / 2, y: 16, "text-anchor": "middle", fill: cssVar("--ink-soft", "#475569"), "font-size": 10.5, "font-weight": 600 }, svg);
      t.textContent = lbl;
    });

    function colorFor(score) {
      if (score === null) return cssVar("--surface-hover", "#e2e8f0");
      if (score < 4.9) return "#e11d48";
      if (score < 5.7) return "#f97316";
      if (score < 6.5) return "#eab308";
      if (score < 7.3) return "#10b981";
      return "#0d9488";
    }

    rows.forEach((row, ri) => {
      const rl = el("text", { x: padL - 10, y: padT + ri * ch + ch / 2 + 4, "text-anchor": "end", fill: cssVar("--ink-soft", "#475569"), "font-size": 11, "font-weight": 600 }, svg);
      rl.textContent = row.stress_level;

      row.cells.forEach((cell, ci) => {
        const x = padL + ci * cw + 3, y = padT + ri * ch + 3;
        const rect = el("rect", { x, y, width: cw - 6, height: ch - 6, rx: 7, fill: colorFor(cell.avg_score), opacity: cell.avg_score === null ? 0.35 : 0.9 }, svg);
        rect.style.cursor = "pointer";
        rect.addEventListener("mousemove", (e) => {
          const r = container.getBoundingClientRect();
          const valStr = cell.avg_score === null ? "No samples" : `<b>${cell.avg_score.toFixed(2)}/10</b> (${cell.count} students)`;
          showTip(container, tip, e.clientX - r.left, e.clientY - r.top, `${escapeHtml(row.stress_level)} stress · ${escapeHtml(cell.sleep_bin)}<br>${valStr}`);
        });
        rect.addEventListener("mouseleave", () => hideTip(tip));

        if (cell.avg_score !== null) {
          const txt = el("text", {
            x: x + (cw - 6) / 2, y: y + (ch - 6) / 2 + 4, "text-anchor": "middle",
            fill: "#fff", "font-family": "JetBrains Mono, monospace", "font-size": 11.5, "font-weight": 700,
          }, svg);
          txt.style.pointerEvents = "none";
          txt.textContent = cell.avg_score.toFixed(1);
        }
      });
    });

    container.insertBefore(svg, tip);
  }

  // ------------------------------------------------------------------------
  // 9. Donut Chart (Emotions)
  // ------------------------------------------------------------------------
  function renderDonut(container, items) {
    if (!items || !items.length) {
      return emptyMsg(container, "No emotions logged yet", "Add a mood check-in with emotion tags to see your emotional mix.");
    }
    const palette = ["#0d9488", "#6366f1", "#10b981", "#f59e0b", "#f43f5e", "#06b6d4"];
    const total = items.reduce((s, d) => s + d.count, 0);
    const wrap = document.createElement("div");
    wrap.style.cssText = "display:grid;grid-template-columns:150px 1fr;gap:14px;align-items:center;";

    const svg = el("svg", { viewBox: "0 0 120 120" });
    svg.style.width = "140px";
    const r = 42, circ = 2 * Math.PI * r;
    let offset = 0;

    items.forEach((d, i) => {
      const frac = d.count / total;
      const seg = frac * circ;
      el("circle", {
        cx: 60, cy: 60, r, fill: "none", stroke: palette[i % palette.length],
        "stroke-width": 16, "stroke-dasharray": `${seg} ${circ - seg}`,
        "stroke-dashoffset": `${-offset}`, transform: "rotate(-90 60 60)",
      }, svg);
      offset += seg;
    });
    const center = el("text", { x: 60, y: 65, "text-anchor": "middle", fill: cssVar("--ink", "#0f211d"), "font-family": "JetBrains Mono, monospace", "font-size": 16, "font-weight": 700 }, svg);
    center.textContent = String(total);

    const legend = document.createElement("div");
    legend.style.cssText = "display:flex;flex-direction:column;gap:7px;font-size:12.5px;";
    items.forEach((d, i) => {
      const row = document.createElement("div");
      row.style.cssText = "display:flex;justify-content:space-between;align-items:center;gap:8px;";
      row.innerHTML = `<span style="display:flex;align-items:center;gap:7px;"><i style="width:9px;height:9px;border-radius:3px;background:${palette[i % palette.length]};display:inline-block;"></i>${escapeHtml(d.emotion)}</span><strong style="font-family:var(--font-mono);font-size:11.5px;">${Math.round((d.count / total) * 100)}%</strong>`;
      legend.appendChild(row);
    });

    container.innerHTML = "";
    wrap.appendChild(svg);
    wrap.appendChild(legend);
    container.appendChild(wrap);
  }

  window.MansikCharts = {
    renderGauge,
    renderDivergingBars,
    renderHorizontalBars,
    renderHistogram,
    renderLineChart,
    renderRadar,
    renderScatter,
    renderHeatmap,
    renderDonut,
  };
})();
