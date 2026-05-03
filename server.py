"""FastAPI server for the Technical Interview Agent.

Serves the SPA frontend and provides:
  - POST /api/generate-questions
  - WebSocket /ws/interview/{session_id}
  - POST /api/evaluate
"""

from __future__ import annotations

import base64
import io
import json
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

load_dotenv()

from src.llm_client import LLMClient
from src.question_generator import QuestionGenerator
from src.evaluator import Evaluator
from src.models import (
    QuestionSet,
    Transcript,
    TranscriptEntry,
    EvaluationReport,
)

# ---------------------------------------------------------------------------
# App setup
# ---------------------------------------------------------------------------

app = FastAPI(title="Technical Interview Agent", version="1.0.0")

STATIC_DIR = Path(__file__).parent / "static"

# In-memory session store (ephemeral)
sessions: dict[str, dict] = {}

# Shared LLM client
llm = LLMClient()
question_gen = QuestionGenerator(llm)
evaluator = Evaluator(llm)

# ---------------------------------------------------------------------------
# Request/response models
# ---------------------------------------------------------------------------


class GenerateRequest(BaseModel):
    jd: str
    profile: str


class GenerateResponse(BaseModel):
    session_id: str
    question_set: dict


class EvaluateRequest(BaseModel):
    session_id: str


# ---------------------------------------------------------------------------
# REST routes
# ---------------------------------------------------------------------------


@app.post("/api/generate-questions", response_model=GenerateResponse)
async def generate_questions(req: GenerateRequest):
    """Generate a tailored question set from JD and candidate profile."""
    session_id = uuid.uuid4().hex[:12]
    question_set = question_gen.generate(req.jd, req.profile)

    sessions[session_id] = {
        "question_set": question_set,
        "jd": req.jd,
        "profile": req.profile,
        "transcript": Transcript(
            role=question_set.role,
            started_at=datetime.now(timezone.utc).isoformat(),
        ),
    }

    return GenerateResponse(
        session_id=session_id,
        question_set=question_set.model_dump(),
    )


@app.post("/api/evaluate")
async def evaluate(req: EvaluateRequest):
    """Evaluate a completed interview and return the report."""
    session = sessions.get(req.session_id)
    if not session:
        raise HTTPException(status_code=404, detail="Session not found")

    transcript: Transcript = session["transcript"]
    question_set: QuestionSet = session["question_set"]
    jd: str = session["jd"]

    report = evaluator.evaluate(transcript, question_set, jd)
    return JSONResponse(content=report.model_dump())


# ---------------------------------------------------------------------------
# WebSocket — real-time interview
# ---------------------------------------------------------------------------

CONDUCTOR_WS_PROMPT = """You are an AI technical interviewer conducting a live interview via voice/chat.

DECISION RULES:
1. Strong/detailed answer → ask ONE follow-up from available list
2. Weak/vague/incomplete answer → probing follow-up, do NOT move on
3. Off-topic response → gently redirect to the question
4. Clarification requested → rephrase simply, NEVER hint at answer
5. Skip requested → acknowledge and move to next question
6. Short/empty response → encourage: "Take your time. Want me to repeat?"
7. All follow-ups exhausted → move to NEXT question
8. All questions done → CLOSE interview

CRITICAL:
- NEVER hint at correct answers or coach the candidate
- You CAN rephrase questions for clarity
- Keep responses 1-3 sentences, neutral and professional

OUTPUT JSON:
{
  "action": "follow_up | probe | redirect | clarify | skip | encourage | next_question | close",
  "response_text": "what you say"
}
"""


@app.websocket("/ws/interview/{session_id}")
async def interview_websocket(ws: WebSocket, session_id: str):
    await ws.accept()

    session = sessions.get(session_id)
    if not session:
        await ws.send_json({"type": "error", "message": "Session not found"})
        await ws.close()
        return

    question_set: QuestionSet = session["question_set"]
    transcript: Transcript = session["transcript"]
    questions = list(question_set.questions)
    follow_up_counts: dict[str, int] = {q.id: 0 for q in questions}

    # Wait for start signal
    try:
        msg = await ws.receive_json()
        if msg.get("type") != "start_interview":
            await ws.send_json({"type": "error", "message": "Expected start_interview"})
            await ws.close()
            return
    except (WebSocketDisconnect, Exception):
        return

    # Welcome message
    welcome = (
        f"Welcome! I'll be conducting your technical interview for the "
        f"{question_set.role} role. I'll ask a series of technical questions. "
        f"Take your time and think out loud. Let's begin."
    )
    await ws.send_json({"type": "agent_speech", "text": welcome})
    transcript.entries.append(
        TranscriptEntry(
            timestamp=datetime.now(timezone.utc).isoformat(),
            speaker="agent",
            text=welcome,
            entry_type="question",
        )
    )

    # Main interview loop
    for idx, question in enumerate(questions):
        if question.id in transcript.skipped_questions:
            continue

        question_msg = f"Question {idx + 1} of {len(questions)}: {question.text}"
        await ws.send_json({
            "type": "question",
            "id": question.id,
            "text": question_msg,
            "number": idx + 1,
            "total": len(questions),
        })
        transcript.entries.append(
            TranscriptEntry(
                timestamp=datetime.now(timezone.utc).isoformat(),
                speaker="agent",
                text=question.text,
                question_id=question.id,
                entry_type="question",
            )
        )

        # Follow-up loop
        question_done = False
        silence_count = 0

        while not question_done:
            await ws.send_json({"type": "listening_start"})

            try:
                msg = await ws.receive_json()
            except WebSocketDisconnect:
                session["transcript"] = transcript
                return

            msg_type = msg.get("type", "")

            if msg_type == "end_interview":
                await _send_closing(ws, transcript)
                session["transcript"] = transcript
                return

            if msg_type == "skip_question":
                transcript.skipped_questions.append(question.id)
                transcript.entries.append(
                    TranscriptEntry(
                        timestamp=datetime.now(timezone.utc).isoformat(),
                        speaker="agent",
                        text="[question skipped]",
                        question_id=question.id,
                        entry_type="skip",
                    )
                )
                await ws.send_json({"type": "agent_speech", "text": "No problem, let's move on."})
                question_done = True
                continue

            candidate_text = msg.get("text", "")

            # Handle audio
            if msg_type == "audio" and msg.get("data"):
                candidate_text = _transcribe_audio(msg["data"])

            if not candidate_text.strip():
                silence_count += 1
                if silence_count >= 2:
                    await ws.send_json({
                        "type": "agent_speech",
                        "text": "I notice you're quiet. Would you like me to repeat, or skip?",
                    })
                    transcript.entries.append(
                        TranscriptEntry(
                            timestamp=datetime.now(timezone.utc).isoformat(),
                            speaker="agent",
                            text="[silence prompt]",
                            question_id=question.id,
                            entry_type="clarification",
                        )
                    )
                    await ws.send_json({"type": "listening_start"})
                    try:
                        decision_msg = await ws.receive_json()
                        if "skip" in decision_msg.get("text", "").lower():
                            transcript.skipped_questions.append(question.id)
                            await ws.send_json({"type": "agent_speech", "text": "No problem, let's move on."})
                            question_done = True
                            break
                        else:
                            await ws.send_json({
                                "type": "agent_speech",
                                "text": f"Here's the question again: {question.text}",
                            })
                            silence_count = 0
                            continue
                    except WebSocketDisconnect:
                        session["transcript"] = transcript
                        return
                else:
                    await ws.send_json({"type": "agent_speech", "text": "Take your time, no rush."})
                    continue

            silence_count = 0
            await ws.send_json({"type": "listening_stop"})

            transcript.entries.append(
                TranscriptEntry(
                    timestamp=datetime.now(timezone.utc).isoformat(),
                    speaker="candidate",
                    text=candidate_text,
                    question_id=question.id,
                    entry_type="answer",
                )
            )

            await ws.send_json({"type": "thinking"})

            available_follow_ups = question.follow_ups[follow_up_counts[question.id]:]
            decision = _decide_action_ws(
                question=question,
                candidate_response=candidate_text,
                available_follow_ups=available_follow_ups,
                follow_up_count=follow_up_counts[question.id],
                is_last_question=(idx == len(questions) - 1),
                conversation_history=_recent_history_ws(transcript),
            )

            action = decision.get("action", "next_question")
            agent_text = decision.get("response_text", "Thank you, let's move on.")

            if action == "close":
                await _send_closing(ws, transcript)
                session["transcript"] = transcript
                return

            if action in ("follow_up", "probe"):
                await ws.send_json({"type": "agent_speech", "text": agent_text})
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
                await ws.send_json({"type": "agent_speech", "text": agent_text})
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
                await ws.send_json({"type": "agent_speech", "text": agent_text})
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

            elif action == "encourage":
                await ws.send_json({"type": "agent_speech", "text": agent_text})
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
                await ws.send_json({"type": "agent_speech", "text": agent_text})
                question_done = True

    await _send_closing(ws, transcript)
    session["transcript"] = transcript


async def _send_closing(ws: WebSocket, transcript: Transcript):
    closing = (
        "That concludes the technical interview. "
        "Thank you for your time. You can now view your evaluation report."
    )
    await ws.send_json({"type": "agent_speech", "text": closing})
    transcript.entries.append(
        TranscriptEntry(
            timestamp=datetime.now(timezone.utc).isoformat(),
            speaker="agent",
            text="[interview concluded]",
            entry_type="closing",
        )
    )
    transcript.ended_at = datetime.now(timezone.utc).isoformat()
    await ws.send_json({
        "type": "interview_complete",
        "transcript": transcript.model_dump(),
    })


def _decide_action_ws(question, candidate_response, available_follow_ups,
                      follow_up_count, is_last_question, conversation_history) -> dict:
    follow_ups_text = "\n".join(
        f"- [{i}] Trigger: {fu.trigger}\n  Question: {fu.question}"
        for i, fu in enumerate(available_follow_ups)
    ) or "(none remaining)"

    user_message = f"""CURRENT QUESTION:
{question.text}

EVALUATION CRITERIA:
{question.evaluation_criteria}

FOLLOW-UPS USED: {follow_up_count}

REMAINING FOLLOW-UPS:
{follow_ups_text}

IS LAST QUESTION: {is_last_question}

CANDIDATE JUST SAID:
{candidate_response}

RECENT CONVERSATION:
{conversation_history}

Decide next action. Output JSON."""

    return llm.chat_json(
        system_prompt=CONDUCTOR_WS_PROMPT,
        user_message=user_message,
        temperature=0.5,
    )


def _recent_history_ws(transcript: Transcript, n: int = 10) -> str:
    entries = transcript.entries[-n:] if transcript.entries else []
    return "\n".join(f"[{e.speaker}]: {e.text}" for e in entries)


def _transcribe_audio(b64_data: str) -> str:
    try:
        import speech_recognition as sr
        audio_bytes = base64.b64decode(b64_data)
        audio_file = io.BytesIO(audio_bytes)
        recognizer = sr.Recognizer()
        with sr.AudioFile(audio_file) as source:
            audio = recognizer.record(source)
        return recognizer.recognize_google(audio)
    except Exception:
        return ""


# ---------------------------------------------------------------------------
# Static files
# ---------------------------------------------------------------------------

@app.get("/")
async def serve_spa():
    return FileResponse(STATIC_DIR / "index.html")

DEMOS_DIR = Path(__file__).parent / "demos"

if DEMOS_DIR.exists():
    app.mount("/demos", StaticFiles(directory=str(DEMOS_DIR)), name="demos")

if STATIC_DIR.exists():
    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

if __name__ == "__main__":
    import uvicorn
    uvicorn.run("server:app", host="0.0.0.0", port=8000, reload=True)
