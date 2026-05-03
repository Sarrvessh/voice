"""Voice I/O utilities for the interview agent.

Provides speech-to-text (STT) and text-to-speech (TTS) capabilities.
All voice logic is isolated here — swap to text-only mode by setting
VOICE_ENABLED=False or by swapping this module entirely.
"""

from __future__ import annotations

import threading
import time
from typing import Optional


class VoiceIO:
    """Handles speech-to-text input and text-to-speech output.

    Uses SpeechRecognition for STT (multiple backend support) and
    pyttsx3 for offline TTS. Falls back gracefully to text I/O when
    voice hardware or libraries are unavailable.
    """

    def __init__(self, voice_enabled: bool = True):
        self.voice_enabled = voice_enabled
        self._stt_available = False
        self._tts_available = False
        self._recognizer = None
        self._tts_engine = None

        if voice_enabled:
            self._init_stt()
            self._init_tts()

    # ------------------------------------------------------------------
    # Initialization
    # ------------------------------------------------------------------

    def _init_stt(self) -> None:
        """Initialize speech recognition."""
        try:
            import speech_recognition as sr

            self._recognizer = sr.Recognizer()
            # Adjust for ambient noise on next listen
            self._recognizer.dynamic_energy_threshold = True
            self._recognizer.pause_threshold = 1.5
            self._stt_available = True
        except (ImportError, OSError) as e:
            print(f"[voice] STT unavailable: {e}")
            print("[voice] Will fall back to text input.")

    def _init_tts(self) -> None:
        """Initialize text-to-speech engine."""
        try:
            import pyttsx3

            self._tts_engine = pyttsx3.init()
            self._tts_engine.setProperty("rate", 170)
            self._tts_available = True
        except (ImportError, Exception) as e:
            print(f"[voice] TTS unavailable: {e}")
            print("[voice] Will fall back to text output.")

    # ------------------------------------------------------------------
    # Speech → Text
    # ------------------------------------------------------------------

    def listen(self, timeout: int = 30, phrase_time_limit: int = 120) -> str:
        """Listen to the candidate's spoken response.

        Args:
            timeout: Seconds to wait before giving up (silence detection).
            phrase_time_limit: Max seconds for a single utterance.

        Returns:
            Transcribed text, or empty string if nothing heard.
        """
        if not self._stt_available or not self.voice_enabled:
            return input("\n[You — type your answer]: ")

        try:
            import speech_recognition as sr

            with sr.Microphone() as source:
                self._recognizer.adjust_for_ambient_noise(source, duration=0.5)
                print("\n[Listening... speak now]")
                try:
                    audio = self._recognizer.listen(
                        source, timeout=timeout, phrase_time_limit=phrase_time_limit
                    )
                except sr.WaitTimeoutError:
                    print("[No speech detected]")
                    return ""

            print("[Transcribing...]")
            text = self._recognizer.recognize_google(audio)
            print(f"[You said]: {text}")
            return text
        except sr.UnknownValueError:
            print("[Could not understand audio]")
            return ""
        except sr.RequestError as e:
            print(f"[STT service error: {e}]")
            return input("\n[You — type your answer instead]: ")
        except Exception as e:
            print(f"[STT error: {e}]")
            return input("\n[You — type your answer instead]: ")

    # ------------------------------------------------------------------
    # Text → Speech
    # ------------------------------------------------------------------

    def speak(self, text: str) -> None:
        """Speak text to the candidate and also print it.

        TTS runs in a background thread so the interview loop is not blocked.
        """
        print(f"\n[Agent]: {text}")

        if not self._tts_available or not self.voice_enabled:
            return

        def _speak():
            try:
                self._tts_engine.say(text)
                self._tts_engine.runAndWait()
            except Exception as e:
                pass  # Silently fail TTS — text was already printed

        t = threading.Thread(target=_speak, daemon=True)
        t.start()
