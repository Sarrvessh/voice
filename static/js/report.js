/* report.js — Step 3: Structured evaluation report with citations */

const ReportStep = {
  report: null,

  async render(container) {
    container.innerHTML = `
      <div class="loading-overlay">
        <span class="spinner"></span>
        <span>Generating evaluation report...</span>
      </div>
    `;

    try {
      const res = await fetch('/api/evaluate', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ session_id: App.state.sessionId }),
      });

      if (!res.ok) throw new Error('Evaluation failed');

      this.report = await res.json();
      this._renderReport(container);
    } catch (e) {
      container.innerHTML = `
        <div class="card" style="text-align:center;padding:40px">
          <p style="color:var(--red);margin-bottom:16px">Error: ${e.message}</p>
          <p style="color:var(--text-muted);margin-bottom:20px">
            Make sure your OPENROUTER_API_KEY is set and the server is running.
          </p>
          <button class="btn btn-primary" onclick="App.navigate('setup')">Try Again</button>
        </div>
      `;
    }
  },

  _renderReport(container) {
    const r = this.report;

    const scoreClass = r.overall_score >= 7 ? 'high' : r.overall_score >= 5 ? 'mid' : 'low';
    const recClass = r.recommendation.includes('Strong') ? 'badge-success'
      : r.recommendation === 'Yes' ? 'badge-success'
      : r.recommendation === 'Borderline' ? 'badge-warning'
      : 'badge-danger';

    // Dimension bars
    const dimBars = (r.dimensions || []).map(d => {
      const barClass = d.score >= 7 ? 'high' : d.score >= 5 ? 'mid' : 'low';
      return `
        <div class="dim-bar-row">
          <span class="dim-bar-label">${this._esc(d.name)}</span>
          <div class="dim-bar-track">
            <div class="dim-bar-fill ${barClass}" style="width:${d.score * 10}%"></div>
          </div>
          <span class="dim-bar-score">${d.score.toFixed(1)}/10</span>
        </div>
      `;
    }).join('');

    // Strengths
    const strengths = (r.strengths || []).map(s => {
      // Extract citation if present
      const match = s.match(/\(candidate said:?\s*["\u201c]([^"\u201d]+)["\u201d]\)/i);
      const citation = match ? match[1] : '';
      const text = match ? s.replace(match[0], '').trim().replace(/\s*-\s*$/, '') : s;
      return `<div class="strength-item">${this._esc(text)}${citation ? `<div class="citation">"${this._esc(citation)}"</div>` : ''}</div>`;
    }).join('');

    // Improvements
    const improvements = (r.improvements || []).map(s => {
      const match = s.match(/\(candidate said:?\s*["\u201c]([^"\u201d]+)["\u201d]\)/i);
      const citation = match ? match[1] : '';
      const text = match ? s.replace(match[0], '').trim().replace(/\s*-\s*$/, '') : s;
      return `<div class="improve-item">${this._esc(text)}${citation ? `<div class="citation">"${this._esc(citation)}"</div>` : ''}</div>`;
    }).join('');

    // Question breakdown (expandable)
    const qBreakdown = (r.question_breakdown || []).map((q, i) => `
      <div class="question-breakdown-item">
        <div class="qb-header" onclick="this.nextElementSibling.classList.toggle('open')">
          <span>Q${i + 1}: ${this._esc(this._truncate(q.question_text, 80))}</span>
          <span class="qb-score">${q.score.toFixed(1)}/10</span>
        </div>
        <div class="qb-body">
          <p><strong>Response:</strong> ${this._esc(q.response_summary || '')}</p>
          ${q.citation ? `<p class="citation">"${this._esc(q.citation)}"</p>` : ''}
          ${q.notes ? `<p style="margin-top:8px;color:var(--text-muted)">${this._esc(q.notes)}</p>` : ''}
        </div>
      </div>
    `).join('');

    // Red flags
    const redFlags = (r.red_flags || []).length > 0
      ? `<div class="card">
          <span class="section-label">Red Flags</span>
          ${(r.red_flags || []).map(rf => `<div class="red-flag-item">${this._esc(rf)}</div>`).join('')}
        </div>`
      : '';

    container.innerHTML = `
      <div class="report-header">
        <div class="score-display">
          <div class="score-circle ${scoreClass}">
            <span class="score-num">${r.overall_score.toFixed(1)}</span>
            <span class="score-label">/ 10</span>
          </div>
          <span class="recommendation-badge ${recClass}">${this._esc(r.recommendation || 'N/A')}</span>
        </div>
        <p style="margin-top:16px;color:var(--text-muted);max-width:600px;margin-left:auto;margin-right:auto">
          ${this._esc(r.summary || '')}
        </p>
        <p style="margin-top:8px;font-size:13px;color:var(--text-muted)">
          Role: ${this._esc(r.role || '')} &middot; Session: ${this._esc(r.session_id || '')}
        </p>
      </div>

      <div class="card">
        <span class="section-label">Assessment Dimensions</span>
        <div class="dim-bars">${dimBars}</div>
        ${(r.dimensions || []).map(d => `
          <details style="margin-bottom:12px;font-size:13px">
            <summary style="cursor:pointer;color:var(--accent);font-weight:500">${this._esc(d.name)} details</summary>
            <p style="margin-top:8px;color:var(--text-muted)">${this._esc(d.justification || '')}</p>
            ${(d.citations || []).map(c => `<p class="citation">"${this._esc(c)}"</p>`).join('')}
          </details>
        `).join('')}
      </div>

      <div class="card">
        <span class="section-label">Strengths</span>
        ${strengths}
      </div>

      <div class="card">
        <span class="section-label">Areas for Improvement</span>
        ${improvements}
      </div>

      ${redFlags}

      <div class="card">
        <span class="section-label">Question-by-Question Breakdown</span>
        ${qBreakdown}
      </div>

      <div class="report-actions">
        <button class="btn btn-primary" id="btn-download-json">Download JSON</button>
        <button class="btn btn-secondary" id="btn-new-interview">New Interview</button>
      </div>
    `;

    document.getElementById('btn-download-json').onclick = () => this._downloadJSON();
    document.getElementById('btn-new-interview').onclick = () => App.navigate('setup');
  },

  _downloadJSON() {
    const blob = new Blob([JSON.stringify(this.report, null, 2)], { type: 'application/json' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `interview-report-${this.report.session_id || 'unknown'}.json`;
    a.click();
    URL.revokeObjectURL(url);
  },

  _esc(s) { return String(s).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;'); },
  _truncate(t, m) { return t && t.length > m ? t.substring(0, m) + '...' : t; },
};
