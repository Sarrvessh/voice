/* audio.js — Browser microphone capture and audio playback.
   Uses MediaRecorder API for recording, <audio> for playback.
   Self-contained module — no dependencies on other app code. */

const AudioCapture = {
  mediaRecorder: null,
  audioChunks: [],
  stream: null,
  isRecording: false,
  onChunk: null,       // callback(audioBlob) per chunk
  onRecordingComplete: null, // callback(fullBlob) when stopped

  async start() {
    if (this.isRecording) return;
    try {
      this.stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      this.mediaRecorder = new MediaRecorder(this.stream, {
        mimeType: MediaRecorder.isTypeSupported('audio/webm;codecs=opus')
          ? 'audio/webm;codecs=opus'
          : 'audio/webm',
      });
      this.audioChunks = [];

      this.mediaRecorder.ondataavailable = (e) => {
        if (e.data.size > 0) {
          this.audioChunks.push(e.data);
          if (this.onChunk) this.onChunk(e.data);
        }
      };

      this.mediaRecorder.onstop = () => {
        const fullBlob = new Blob(this.audioChunks, { type: this.mediaRecorder.mimeType });
        if (this.onRecordingComplete) this.onRecordingComplete(fullBlob);
        this._cleanupStream();
      };

      this.mediaRecorder.start(250); // chunk every 250ms
      this.isRecording = true;
      return true;
    } catch (err) {
      console.error('Mic access denied:', err);
      return false;
    }
  },

  stop() {
    if (!this.isRecording || !this.mediaRecorder) return null;
    return new Promise((resolve) => {
      this.mediaRecorder.onstop = () => {
        const fullBlob = new Blob(this.audioChunks, { type: this.mediaRecorder.mimeType });
        if (this.onRecordingComplete) this.onRecordingComplete(fullBlob);
        this._cleanupStream();
        resolve(fullBlob);
      };
      this.mediaRecorder.stop();
      this.isRecording = false;
    });
  },

  _cleanupStream() {
    if (this.stream) {
      this.stream.getTracks().forEach(t => t.stop());
      this.stream = null;
    }
    this.mediaRecorder = null;
  },

  /** Convert a Blob to base64 string */
  async blobToBase64(blob) {
    return new Promise((resolve) => {
      const reader = new FileReader();
      reader.onloadend = () => {
        const base64 = reader.result.split(',')[1];
        resolve(base64);
      };
      reader.readAsDataURL(blob);
    });
  },

  /** Play a base64-encoded audio string (WAV format) */
  playBase64(base64Data, mimeType = 'audio/wav') {
    const audio = new Audio(`data:${mimeType};base64,${base64Data}`);
    audio.play().catch(() => {});
    return audio;
  },

  /** Check if microphone is available */
  isAvailable() {
    return !!(navigator.mediaDevices && navigator.mediaDevices.getUserMedia);
  },
};
