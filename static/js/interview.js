/* interview.js — Step 2: Live interview with voice + text via WebSocket */

const InterviewStep = {
  ws: null,
  sessionId: null,
  questionSet: null,
  isMicActive: false,
  currentQuestionId: null,

  render(container) {
    this.sessionId = App.state.sessionId;
    this.questionSet = App.state.questionSet;

    const questions = this.questionSet.questions || [];
    let progressHTML = questions.map((q, i) => `
      <div class="progress-item" id="prog-${q.id}">
        <span class="progress-status pending"></span>
        <span>Q${i + 1}: ${this._truncate(q.text, 40)}</span>
      </div>
    `).join('');

    container.innerHTML = `
      <div class="interview-layout">
        <div class="chat-panel">
          <div class="chat-messages" id="chat-messages">
            <div class="chat-bubble system">Connecting to interview session...</div>
          </div>
          <div class="status-bar" id="status-bar">
            <span class="status-dot"></span>
            <span id="status-text">Connecting...</span>
          </div>
          <div class="chat-input-area">
            <button class="mic-btn" id="mic-btn" title="Hold to speak">&#127908;</button>
            <input type="text" class="chat-input" id="chat-input" placeholder="Type your answer or use the mic..." disabled>
            <button class="send-btn" id="send-btn" disabled>&#9654;</button>
          </div>
        </div>
        <div class="progress-panel">
          <div class="progress-title">Progress</div>
          ${progressHTML}
          <div class="interview-actions">
            <button class="btn btn-secondary btn-sm" id="btn-skip">Skip Question</button>
            <button class="btn btn-danger btn-sm" id="btn-end">End Interview</button>
          </div>
        </div>
      </div>
    `;

    this._bindEvents();
    this._connectWebSocket();
  },

  _truncate(text, max) {
    return text.length > max ? text.substring(0, max) + '...' : text;
  },

  _bindEvents() {
    const micBtn = document.getElementById('mic-btn');
    const chatInput = document.getElementById('chat-input');
    const sendBtn = document.getElementById('send-btn');

    // Mic button — click to toggle recording
    micBtn.onclick = () => this._toggleMic();

    // Enter key to send
    chatInput.onkeydown = (e) => {
      if (e.key === 'Enter' && !e.shiftKey) {
        e.preventDefault();
        this._sendText();
      }
    };

    sendBtn.onclick = () => this._sendText();

    document.getElementById('btn-skip').onclick = () => this._skipQuestion();
    document.getElementById('btn-end').onclick = () => this._endInterview();
  },

  async _toggleMic() {
    if (this.isMicActive) {
      // Stop recording
      const blob = await AudioCapture.stop();
      const micBtn = document.getElementById('mic-btn');
      micBtn.classList.remove('recording');
      this.isMicActive = false;

      if (blob && this.ws && this.ws.readyState === WebSocket.OPEN) {
        const b64 = await AudioCapture.blobToBase64(blob);
        this.ws.send(JSON.stringify({ type: 'audio', data: b64 }));
        this._setStatus('Transcribing...');
      }
    } else {
      // Start recording
      const ok = await AudioCapture.start();
      if (ok) {
        this.isMicActive = true;
        document.getElementById('mic-btn').classList.add('recording');
        this._setStatus('Listening... (click mic to stop)');
      } else {
        this._addMessage('system', 'Microphone access denied. Please use text input instead.');
      }
    }
  },

  _sendText() {
    const input = document.getElementById('chat-input');
    const text = input.value.trim();
    if (!text || !this.ws || this.ws.readyState !== WebSocket.OPEN) return;

    this._addMessage('candidate', text);
    this.ws.send(JSON.stringify({ type: 'text_response', text }));
    input.value = '';
    this._setStatus('Agent is thinking...');
  },

  _skipQuestion() {
    if (!this.ws || this.ws.readyState !== WebSocket.OPEN) return;
    this.ws.send(JSON.stringify({ type: 'skip_question' }));
    this._addMessage('system', 'Question skipped');
  },

  _endInterview() {
    if (!this.ws || this.ws.readyState !== WebSocket.OPEN) return;
    if (confirm('End the interview early?')) {
      this.ws.send(JSON.stringify({ type: 'end_interview' }));
    }
  },

  _connectWebSocket() {
    const protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
    const wsUrl = `${protocol}//${window.location.host}/ws/interview/${this.sessionId}`;

    this.ws = new WebSocket(wsUrl);

    this.ws.onopen = () => {
      this._addMessage('system', 'Connected. Starting interview...');
      document.getElementById('chat-input').disabled = false;
      document.getElementById('send-btn').disabled = false;

      // Send start signal
      this.ws.send(JSON.stringify({ type: 'start_interview' }));
    };

    this.ws.onmessage = (event) => {
      const msg = JSON.parse(event.data);
      this._handleMessage(msg);
    };

    this.ws.onerror = () => {
      this._addMessage('system', 'WebSocket connection error');
    };

    this.ws.onclose = () => {
      this._addMessage('system', 'Connection closed');
      this._setStatus('Disconnected');
      document.getElementById('chat-input').disabled = true;
      document.getElementById('send-btn').disabled = true;
    };
  },

  _handleMessage(msg) {
    switch (msg.type) {
      case 'agent_speech':
        this._addMessage('agent', msg.text);
        // Play audio if provided
        if (msg.audio) {
          AudioCapture.playBase64(msg.audio);
        }
        this._setStatus('Waiting for your response...');
        break;

      case 'question':
        this._addMessage('agent', msg.text);
        this.currentQuestionId = msg.id;
        this._updateProgress(msg.id, 'active');
        this._setStatus('Waiting for your response...');
        // Scroll to bottom
        this._scrollChat();
        break;

      case 'listening_start':
        this._setStatus('Listening...');
        break;

      case 'listening_stop':
        this._setStatus('Processing...');
        break;

      case 'thinking':
        this._setStatus('Agent is thinking...');
        break;

      case 'interview_complete':
        this._addMessage('system', 'Interview complete! Loading your report...');
        this._setStatus('Complete');
        this.ws.close();

        // Store transcript and move to report
        App.setState({
          step: 'report',
          sessionId: this.sessionId,
          questionSet: this.questionSet,
          transcript: msg.transcript,
        });
        break;

      case 'error':
        this._addMessage('system', 'Error: ' + msg.message);
        this._setStatus('Error');
        break;
    }
  },

  _addMessage(speaker, text) {
    const container = document.getElementById('chat-messages');
    const div = document.createElement('div');
    div.className = `chat-bubble ${speaker}`;
    div.textContent = text;
    container.appendChild(div);
    this._scrollChat();
  },

  _scrollChat() {
    const container = document.getElementById('chat-messages');
    if (container) container.scrollTop = container.scrollHeight;
  },

  _setStatus(text) {
    const el = document.getElementById('status-text');
    if (el) el.textContent = text;
  },

  _updateProgress(questionId, status) {
    const el = document.getElementById(`prog-${questionId}`);
    if (!el) return;
    const statusEl = el.querySelector('.progress-status');
    if (statusEl) {
      statusEl.className = `progress-status ${status}`;
    }
    // Mark previous as done
    const allItems = document.querySelectorAll('.progress-item');
    let found = false;
    allItems.forEach(item => {
      const id = item.id.replace('prog-', '');
      if (id === questionId) found = true;
      else if (!found && item.querySelector('.progress-status.active')) {
        item.querySelector('.progress-status').className = 'progress-status done';
      }
    });
  },
};
