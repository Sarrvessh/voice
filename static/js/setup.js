/* setup.js — Step 1: Job Description + Candidate Profile input */

const SetupStep = {
  jd: '',
  profile: '',
  sessionId: null,
  questionSet: null,

  render(container) {
    container.innerHTML = `
      <div class="card">
        <span class="section-label">Demo</span>
        <div class="demo-select">
          <select id="demo-selector">
            <option value="">-- Load a demo --</option>
            <option value="swe">Senior Software Engineer (Backend)</option>
            <option value="ds">Data Scientist (ML)</option>
          </select>
          <button class="btn btn-secondary btn-sm" id="btn-load-demo">Load Demo</button>
        </div>
      </div>

      <div class="setup-grid">
        <div class="card">
          <span class="section-label">Job Description</span>
          <textarea id="input-jd" placeholder="Paste the full job description here..."></textarea>
        </div>
        <div class="card">
          <span class="section-label">Candidate Profile</span>
          <textarea id="input-profile" placeholder="Paste the candidate's resume, LinkedIn summary, or background..."></textarea>
        </div>
      </div>

      <div class="setup-actions">
        <button class="btn btn-primary" id="btn-generate">
          <span id="btn-generate-text">Generate Questions</span>
          <span id="btn-generate-spinner" class="spinner" style="display:none"></span>
        </button>
        <button class="btn btn-secondary" id="btn-start-interview" style="display:none">
          Start Interview →
        </button>
      </div>

      <div id="questions-preview" class="questions-preview" style="display:none"></div>
      <div id="setup-error" style="color:var(--red);margin-top:12px;display:none"></div>
    `;

    this._bindEvents();
  },

  _bindEvents() {
    document.getElementById('btn-load-demo').onclick = () => this._loadDemo();
    document.getElementById('btn-generate').onclick = () => this._generate();
    document.getElementById('btn-start-interview').onclick = () => this._startInterview();
  },

  async _loadDemo() {
    const selector = document.getElementById('demo-selector').value;
    if (!selector) return;

    // Fetch demo files from the server
    try {
      const jdRes = await fetch(`/demos/${selector}_jd.md`);
      const profRes = await fetch(`/demos/${selector}_candidate.md`);
      if (!jdRes.ok || !profRes.ok) throw new Error('Demo files not found');

      document.getElementById('input-jd').value = await jdRes.text();
      document.getElementById('input-profile').value = await profRes.text();
    } catch (e) {
      // Fallback: embedded demo data
      this._loadEmbeddedDemo(selector);
    }
  },

  _loadEmbeddedDemo(type) {
    const demos = {
      swe: {
        jd: `Senior Software Engineer — Backend\n\nAbout the Role\nWe are looking for a Senior Software Engineer to join our backend platform team. You will design, build, and maintain distributed systems that serve millions of users.\n\nResponsibilities\n- Design and implement high-throughput, low-latency backend services in Python and Go\n- Architect distributed systems handling 100K+ requests per second\n- Optimize database queries and design efficient data models across PostgreSQL and Redis\n- Build robust APIs (REST and gRPC) with comprehensive testing\n- Lead technical design reviews and mentor junior engineers\n- Debug production issues across the stack\n\nRequirements\n- 5+ years backend engineering experience\n- Deep proficiency in Python and familiarity with Go\n- Strong distributed systems knowledge\n- Experience with PostgreSQL, Redis, Kafka/RabbitMQ\n- Docker, Kubernetes, cloud platforms`,
        profile: `Candidate: Alex Chen\n\nSenior backend engineer with 7 years of experience building distributed systems at scale. Currently at a fintech startup leading the payments infrastructure team.\n\nExperience\n- Staff Engineer at FinPay (2023–Present): Leading team of 5 building real-time payment processing (50K transactions/min). Event-driven architecture with Kafka, saga patterns. Python (FastAPI), Go (gRPC), PostgreSQL, Redis, Kubernetes.\n- Senior Engineer at ShopMax (2019–2023): Built inventory sync across 12 warehouses. CQRS, database sharding (500M+ records). Python (Django), PostgreSQL, RabbitMQ.\n\nSkills: Python (expert), Go (proficient), Distributed systems, PostgreSQL, Redis, Kafka, Docker, Kubernetes, CQRS, Event Sourcing, Saga patterns\n\nOpen source: Contributor to kafka-python, built rate-limiting library (2K+ stars)`,
      },
      ds: {
        jd: `Data Scientist — Machine Learning\n\nAbout the Role\nWe are looking for a Data Scientist to join our ML team. You will develop models for our recommendation engine, fraud detection, and customer segmentation platform.\n\nResponsibilities\n- Design, train, and evaluate ML models for production\n- Perform exploratory data analysis and feature engineering\n- Build and maintain ML pipelines\n- Design and analyze A/B tests\n- Monitor model performance and implement retraining strategies\n\nRequirements\n- 3+ years data science or ML engineering experience\n- Strong Python and SQL\n- Deep understanding of ML algorithms, model evaluation, feature engineering\n- Familiarity with PyTorch or TensorFlow\n- Statistical concepts: hypothesis testing, confidence intervals\n- Strong communication skills`,
        profile: `Candidate: Priya Mehta\n\nData Scientist with 4 years building ML models for consumer products. Currently at a food delivery company working on recommendations.\n\nExperience\n- Data Scientist at QuickBite (2022–Present): Built restaurant recommendation engine (collaborative filtering, two-tower NN). Improved CTR by 18%. Designed A/B testing framework for 15+ experiments. Python, PyTorch, scikit-learn, MLflow, AWS SageMaker.\n- Junior Data Scientist at Analytix (2020–2022): Churn prediction with XGBoost. Customer segmentation with k-means + PCA. Python, pandas, scikit-learn, SQL.\n\nSkills: Python (expert), SQL, PyTorch, scikit-learn, XGBoost, Recommendation systems, A/B testing, Feature engineering, Statistical analysis\n\nEducation: MS Statistics, UC Davis\n\nProjects: Music genre classifier (CNNs + spectrograms), blog on A/B testing pitfalls`,
      },
    };

    const d = demos[type];
    if (d) {
      document.getElementById('input-jd').value = d.jd;
      document.getElementById('input-profile').value = d.profile;
    }
  },

  async _generate() {
    const jd = document.getElementById('input-jd').value.trim();
    const profile = document.getElementById('input-profile').value.trim();

    if (!jd || !profile) {
      this._showError('Please fill in both the Job Description and Candidate Profile.');
      return;
    }

    const btn = document.getElementById('btn-generate');
    const btnText = document.getElementById('btn-generate-text');
    const spinner = document.getElementById('btn-generate-spinner');
    btn.disabled = true;
    btnText.style.display = 'none';
    spinner.style.display = 'inline-block';

    try {
      const res = await fetch('/api/generate-questions', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ jd, profile }),
      });

      if (!res.ok) throw new Error('Failed to generate questions');

      const data = await res.json();
      this.sessionId = data.session_id;
      this.questionSet = data.question_set;

      this._showPreview(data.question_set);
      document.getElementById('btn-start-interview').style.display = 'inline-flex';
      document.getElementById('setup-error').style.display = 'none';
    } catch (e) {
      this._showError('Error generating questions: ' + e.message);
    } finally {
      btn.disabled = false;
      btnText.style.display = 'inline';
      spinner.style.display = 'none';
    }
  },

  _showPreview(qs) {
    const preview = document.getElementById('questions-preview');
    let html = `<div class="card"><span class="section-label">Generated Question Set</span>`;
    html += `<p style="margin:8px 0;font-size:14px"><strong>${qs.questions.length} questions</strong> across <strong>${qs.dimensions.length} dimensions</strong></p>`;

    for (const dim of qs.dimensions) {
      const qCount = qs.questions.filter(q => q.dimension === dim.name).length;
      html += `<div class="preview-item">
        <span class="preview-dim">${dim.name}</span>
        <span class="preview-q">${qCount} question${qCount > 1 ? 's' : ''}</span>
      </div>`;
    }
    html += `</div>`;
    preview.innerHTML = html;
    preview.style.display = 'block';
  },

  _startInterview() {
    if (!this.sessionId || !this.questionSet) return;
    App.setState({
      step: 'interview',
      sessionId: this.sessionId,
      questionSet: this.questionSet,
    });
  },

  _showError(msg) {
    const el = document.getElementById('setup-error');
    el.textContent = msg;
    el.style.display = 'block';
  },
};
