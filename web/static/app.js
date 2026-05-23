const codeInput = document.getElementById("codeInput");
const reviewBtn = document.getElementById("reviewBtn");
const loadSampleBtn = document.getElementById("loadSampleBtn");
const useLlmToggle = document.getElementById("useLlmToggle");
const charCount = document.getElementById("charCount");
const output = document.getElementById("output");
const statusBadge = document.getElementById("statusBadge");

const updateCharCount = () => {
  const n = codeInput.value.length;
  charCount.textContent = `${n} chars`;
};
codeInput.addEventListener("input", updateCharCount);
updateCharCount();

const setStatus = (s, label) => {
  statusBadge.className = `badge ${s}`;
  statusBadge.textContent = label;
};

loadSampleBtn.addEventListener("click", async () => {
  try {
    const res = await fetch("/api/sample");
    const data = await res.json();
    if (data.code) {
      codeInput.value = data.code;
      updateCharCount();
    }
  } catch (e) {
    console.error(e);
  }
});

reviewBtn.addEventListener("click", async () => {
  const code = codeInput.value.trim();
  if (!code) {
    output.innerHTML = `<div class="empty-state"><p>Please paste some code first.</p></div>`;
    return;
  }

  setStatus("running", "RUNNING");
  reviewBtn.disabled = true;
  output.innerHTML = `
    <div class="loading">
      <div class="loading-bars"><span></span><span></span><span></span><span></span></div>
      <p>Three agents analyzing in parallel...</p>
    </div>`;

  try {
    const res = await fetch("/api/review", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        code,
        filename: "snippet.py",
        use_llm: useLlmToggle.checked,
      }),
    });
    const data = await res.json();

    if (!res.ok) {
      throw new Error(data.error || "Review failed");
    }

    renderReport(data);
    setStatus("done", "DONE");
  } catch (e) {
    output.innerHTML = `<div class="empty-state"><p style="color:var(--critical)">Error: ${e.message}</p></div>`;
    setStatus("error", "ERROR");
  } finally {
    reviewBtn.disabled = false;
  }
});

const scoreClass = (s) => (s >= 75 ? "score-good" : s >= 45 ? "score-mid" : "score-bad");

const sevClass = (sev) => `sev-${(sev || "info").toLowerCase()}`;

function renderReport(report) {
  const overall = Math.round(report.overall_score ?? 0);
  const critical = report.critical_count ?? 0;
  const high = report.high_count ?? 0;
  const totalFindings = (report.agents_results || []).reduce(
    (acc, a) => acc + (a.findings || []).length, 0
  );

  let html = `
    <div class="report-summary">
      <div class="score-circle ${scoreClass(overall)}">
        <span class="num">${overall}</span>
        <span class="label">SCORE</span>
      </div>
      <div class="summary-text">
        <div>${escapeHtml(report.final_summary || "Review complete.")}</div>
        <div class="meta">
          <span>FILE: ${escapeHtml(report.filename || "snippet.py")}</span>
          <span>FINDINGS: ${totalFindings}</span>
          <span>CRITICAL: ${critical}</span>
          <span>HIGH: ${high}</span>
        </div>
      </div>
    </div>
  `;

  // Recommendations
  if (report.recommendations && report.recommendations.length > 0) {
    html += `<div class="section-title">TOP RECOMMENDATIONS</div>`;
    html += `<ol class="recs">`;
    for (const r of report.recommendations) {
      html += `<li>${escapeHtml(r)}</li>`;
    }
    html += `</ol>`;
  }

  // Per-agent breakdown
  html += `<div class="section-title">AGENT BREAKDOWN</div>`;
  for (const agent of report.agents_results || []) {
    const score = Math.round(agent.score ?? 0);
    html += `
      <div class="agent-section">
        <div class="agent-section-header">
          <h4>${escapeHtml(agent.agent || "Agent")} — ${escapeHtml(agent.role || "")}</h4>
          <span class="agent-score">${score}/100</span>
        </div>
        ${renderFindings(agent.findings || [])}
      </div>
    `;
  }

  output.innerHTML = html;
}

function renderFindings(findings) {
  if (!findings.length) {
    return `<div class="no-findings">No issues found by this agent.</div>`;
  }
  // Sort by severity
  const order = { critical: 0, high: 1, medium: 2, low: 3, info: 4 };
  findings.sort((a, b) => (order[a.severity] ?? 9) - (order[b.severity] ?? 9));

  let html = `<ul class="findings">`;
  for (const f of findings) {
    html += `
      <li class="finding">
        <div class="finding-head">
          <span class="sev-badge ${sevClass(f.severity)}">${(f.severity || "info").toUpperCase()}</span>
          <span class="finding-id">${escapeHtml(f.rule_id || "")}</span>
          <span class="finding-name">${escapeHtml(f.name || "")}</span>
          ${f.line ? `<span class="finding-line">line ${f.line}</span>` : ""}
        </div>
        ${f.snippet ? `<pre class="finding-snippet">${escapeHtml(f.snippet)}</pre>` : ""}
        ${f.description ? `<div class="finding-desc">${escapeHtml(f.description)}</div>` : ""}
      </li>
    `;
  }
  html += `</ul>`;
  return html;
}

function escapeHtml(s) {
  if (s == null) return "";
  return String(s)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#039;");
}
