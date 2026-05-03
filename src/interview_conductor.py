"""Component 2 — Interview Conductor.

Runs the live interview conversationally (voice-first, text fallback).
Manages the interview state machine, adapts to candidate responses,
and handles edge cases. Outputs a structured Transcript.
"""

from __future__ import annotations

import time
from datetime import datetime, timezone
from typing import Optional

from .llm_client import LLMClient
from .models import (
    FollowUp,
    Question,
    QuestionSet,
    Transcript,
    TranscriptEntry,
)
from .voice_io import VoiceIO

# ---------------------------------------------------------------------------
# System prompt that governs how the agent behaves during the interview
# ---------------------------------------------------------------------------

CONDUCTOR_SYSTEM_PROMPT = """You are an AI technical interviewer conducting a live interview. You are professional, neutral, and focused.

CURRENT STATE:
- You are in the middle of an interview
- You have a question set to work through
- You are speaking to the candidate right now

YOUR JOB RIGHT NOW:
Given the conversation so far and what the candidate just said, decide what to do next.

DECISION RULES (follow these strictly):
1. If the candidate just gave a strong, detailed answer → ask ONE of the available follow-up questions. Pick the most relevant one based on what they said.
2. If the candidate gave a weak, vague, or incomplete answer → ask a probing follow-up to get more depth. Do NOT move on yet.
3. If the candidate's response is off-topic or irrelevant → gently redirect them back to the question.
4. If the candidate asked for clarification → rephrase the question in simpler terms. NEVER hint at the answer. NEVER give examples that reveal the solution.
5. If the candidate explicitly asked to skip → acknowledge and move to the next question.
6. If the candidate has been silent or said very little → encourage them: "Take your time. Would you like me to repeat the question?"
7. If all follow-ups for this question are exhausted and you've probed sufficiently → indicate to move to the NEXT question.
8. If all questions are done → indicate to CLOSE the interview.

CRITICAL RULES:
- NEVER give hints about the correct answer
- NEVER coach the candidate
- You CAN rephrase questions for clarity
- You CAN ask "Can you elaborate?" or "What makes you say that?"
- Keep your responses BRIEF (1-3 sentences)
- Be encouraging but neutral — do not praise or criticize
- If the candidate gives a wrong answer, do NOT correct them. Simply note it and move on.

OUTPUT FORMAT — respond with a JSON object:
{
  "action": "follow_up | probe | redirect | clarify | skip | encourage | next_question | close",
  "response_text": "what you say to the candidate",
  "reasoning": "brief internal note about why you chose this action (not shown to candidate)"
}
"""


class InterviewConductor:
    """Conducts a live voice-based technical interview."""

    def __init__(
        self,
        client: LLMClient | None = None,
        voice: VoiceIO | None = None,
        voice_enabled: bool = True,
    ):
        self._client = client or LLMClient()
        self._voice = voice or VoiceIO(voice_enabled=voice_enabled)

    def conduct(self, question_set: QuestionSet) -> Transcript:
        """Run the full interview and return a transcript.

        Args:
            question_set: The tailored question set from QuestionGenerator.

        Returns:
            A complete Transcript with all exchanges.
        """
        transcript = Transcript(
            role=question_set.role,
            started_at=datetime.now(timezone.utc).isoformat(),
        )

        questions = list(question_set.questions)
        follow_up_counts: dict[str, int] = {q.id: 0 for q in questions}

        # --- Introduction ---
        self._voice.speak(
            f"Welcome! I'll be conducting your technical interview for the "
            f"{question_set.role} role today. The interview will take about "
            f"30-45 minutes. I'll ask you a series of technical questions — "
            f"please think out loud and take your time. Ready? Let's begin."
        )

        # --- Main interview loop ---
        for idx, question in enumerate(questions):
            if question.id in transcript.skipped_questions:
                continue

            # Ask the question
            self._voice.speak(f"Question {idx + 1} of {len(questions)}: {question.text}")
            transcript.entries.append(
                TranscriptEntry(
                    timestamp=datetime.now(timezone.utc).isoformat(),
                    speaker="agent",
                    text=question.text,
                    question_id=question.id,
                    entry_type="question",
                )
            )

            # Follow-up loop for this question
            question_done = False
            silence_count = 0

            while not question_done:
                # Listen for response
                response = self._voice.listen(timeout=15)

                if not response.strip():
                    silence_count += 1
                    if silence_count >= 2:
                        self._voice.speak(
                            "I notice you're quiet. Would you like me to repeat "
                            "the question, or would you prefer to skip this one?"
                        )
                        transcript.entries.append(
                            TranscriptEntry(
                                timestamp=datetime.now(timezone.utc).isoformat(),
                                speaker="agent",
                                text="[silence prompt]",
                                question_id=question.id,
                                entry_type="clarification",
                            )
                        )
                        # Listen for skip/repeat decision
                        decision = self._voice.listen(timeout=10)
                        if "skip" in decision.lower():
                            transcript.skipped_questions.append(question.id)
                            self._voice.speak("No problem, let's move on.")
                            question_done = True
                            break
                        else:
                            self._voice.speak(f"Here's the question again: {question.text}")
                            silence_count = 0
                            continue
                    else:
                        self._voice.speak("Take your time, no rush.")
                        continue

                silence_count = 0  # Reset on valid input

                # Record candidate response
                transcript.entries.append(
                    TranscriptEntry(
                        timestamp=datetime.now(timezone.utc).isoformat(),
                        speaker="candidate",
                        text=response,
                        question_id=question.id,
                        entry_type="answer",
                    )
                )

                # Decide next action
                available_follow_ups = question.follow_ups[
                    follow_up_counts[question.id] :
                ]
                decision = self._decide_action(
                    question=question,
                    candidate_response=response,
                    available_follow_ups=available_follow_ups,
                    follow_up_count=follow_up_counts[question.id],
                    is_last_question=(idx == len(questions) - 1),
                    conversation_history=self._recent_history(transcript, n=10),
                )

                action = decision.get("action", "next_question")
                agent_text = decision.get("response_text", "Thank you, let's move on.")

                if action == "close":
                    self._voice.speak(agent_text)
                    transcript.entries.append(
                        TranscriptEntry(
                            timestamp=datetime.now(timezone.utc).isoformat(),
                            speaker="agent",
                            text=agent_text,
                            question_id=question.id,
                            entry_type="closing",
                        )
                    )
                    question_done = True
                    break

                if action in ("follow_up", "probe"):
                    self._voice.speak(agent_text)
                    transcript.entries.append(
                        TranscriptEntry(
                            timestamp=datetime.now(timezone.utc).isoformat(),
                            speaker="agent",
                            text=agent_text,
                            question_id=question.id,
                            entry_type="follow_up",
                        )
                    )
                    follow_up_counts[question.id] += 1

                elif action == "redirect":
                    self._voice.speak(agent_text)
                    transcript.entries.append(
                        TranscriptEntry(
                            timestamp=datetime.now(timezone.utc).isoformat(),
                            speaker="agent",
                            text=agent_text,
                            question_id=question.id,
                            entry_type="redirect",
                        )
                    )

                elif action == "clarify":
                    self._voice.speak(agent_text)
                    transcript.entries.append(
                        TranscriptEntry(
                            timestamp=datetime.now(timezone.utc).isoformat(),
                            speaker="agent",
                            text=agent_text,
                            question_id=question.id,
                            entry_type="clarification",
                        )
                    )
                    transcript.clarifications_requested += 1

                elif action == "skip":
                    transcript.skipped_questions.append(question.id)
                    self._voice.speak(agent_text)
                    question_done = True

                elif action == "encourage":
                    self._voice.speak(agent_text)
                    transcript.entries.append(
                        TranscriptEntry(
                            timestamp=datetime.now(timezone.utc).isoformat(),
                            speaker="agent",
                            text=agent_text,
                            question_id=question.id,
                            entry_type="clarification",
                        )
                    )

                elif action == "next_question":
                    self._voice.speak(agent_text)
                    question_done = True

        # --- Closing ---
        self._voice.speak(
            "That concludes the technical portion of our interview. "
            "Thank you for your time and thoughtful responses. "
            "We'll be in touch with next steps. Have a great day!"
        )
        transcript.entries.append(
            TranscriptEntry(
                timestamp=datetime.now(timezone.utc).isoformat(),
                speaker="agent",
                text="[interview concluded]",
                entry_type="closing",
            )
        )

        transcript.ended_at = datetime.now(timezone.utc).isoformat()
        return transcript

    # ------------------------------------------------------------------
    # Decision logic
    # ------------------------------------------------------------------

    def _decide_action(
        self,
        question: Question,
        candidate_response: str,
        available_follow_ups: list[FollowUp],
        follow_up_count: int,
        is_last_question: bool,
        conversation_history: str,
    ) -> dict:
        """Use the LLM to decide the next interviewer action."""
        follow_ups_text = "\n".join(
            f"- [{i}] Trigger: {fu.trigger}\n  Question: {fu.question}"
            for i, fu in enumerate(available_follow_ups)
        ) or "(none remaining)"

        user_message = f"""CURRENT QUESTION:
{question.text}

EVALUATION CRITERIA:
{question.evaluation_criteria}

FOLLOW-UPS USED SO FAR: {follow_up_count}

REMAINING FOLLOW-UPS:
{follow_ups_text}

IS THIS THE LAST QUESTION: {is_last_question}

CANDIDATE JUST SAID:
{candidate_response}

RECENT CONVERSATION:
{conversation_history}

Decide what to do next. Respond with JSON."""

        return self._client.chat_json(
            system_prompt=CONDUCTOR_SYSTEM_PROMPT,
            user_message=user_message,
            temperature=0.5,
        )

    @staticmethod
    def _recent_history(transcript: Transcript, n: int = 10) -> str:
        """Get the last N transcript entries as text."""
        entries = transcript.entries[-n:] if transcript.entries else []
        return "\n".join(f"[{e.speaker}]: {e.text}" for e in entries)
