/* app.js — SPA router + global state management.
   Orchestrates the 3-step wizard: Setup → Interview → Report. */

const App = {
  state: {
    step: 'setup',       // 'setup' | 'interview' | 'report'
    sessionId: null,
    questionSet: null,
    transcript: null,
    report: null,
  },

  init() {
    this.navigate('setup');
  },

  navigate(step) {
    this.state.step = step;
    this._updateNav();
    this._renderStep();
  },

  setState(partial) {
    Object.assign(this.state, partial);
    this._updateNav();
    this._renderStep();
  },

  _updateNav() {
    const tabs = document.querySelectorAll('.step-tab');
    const steps = ['setup', 'interview', 'report'];
    const currentIdx = steps.indexOf(this.state.step);

    tabs.forEach((tab, i) => {
      tab.classList.toggle('active', steps[i] === this.state.step);
      // Enable tabs that have been reached
      if (i <= currentIdx || (i === 1 && this.state.sessionId) || (i === 2 && this.state.transcript)) {
        tab.disabled = false;
      } else {
        tab.disabled = true;
      }

      // Click handler
      tab.onclick = () => {
        if (!tab.disabled) this.navigate(steps[i]);
      };
    });
  },

  _renderStep() {
    // Hide all panels
    document.querySelectorAll('.step-panel').forEach(p => p.classList.remove('active'));

    const step = this.state.step;
    const panel = document.getElementById(`step-${step}`);
    panel.classList.add('active');

    switch (step) {
      case 'setup':
        SetupStep.render(panel);
        break;
      case 'interview':
        InterviewStep.render(panel);
        break;
      case 'report':
        ReportStep.render(panel);
        break;
    }
  },
};

// Boot
document.addEventListener('DOMContentLoaded', () => App.init());
