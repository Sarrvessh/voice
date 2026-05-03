"""Component 3 — Evaluator.

Takes the interview transcript, the original question set, and the job
description, then produces a structured EvaluationReport. Works purely
from the transcript — no live interaction. Can be re-run on saved
transcripts for re-evaluation.
"""

from __future__ import annotations

import json
from datetime import datetime

from .llm_client import LLMClient
from .models import (
    DimensionEvaluation,
    EvaluationReport,
    QuestionEvaluation,
    QuestionSet,
    Transcript,
)

EVAL_PER_QUESTION_PROMPT = """You are an expert technical interviewer evaluating a candidate's response to a SINGLE interview question.

You will receive:
- The question text and evaluation criteria
- The candidate's verbatim response (possibly including follow-up exchanges)

Evaluate the response on a 1-10 scale where:
- 1-3: Fundamentally wrong, no understanding
- 4-5: Superficial, missing key concepts
- 6-7: Adequate, covers basics
- 8-9: Strong, demonstrates depth
- 10: Exceptional, expert-level insight

Output JSON:
{
  "score": number,
  "response_summary": "1-2 sentence summary of what the candidate said",
  "citation": "EXACT verbatim quote from the candidate that best illustrates their level",
  "notes": "brief commentary on what was good or missing"
}

CRITICAL: The "citation" field MUST be an exact word-for-word quote from the transcript. Do NOT paraphrase."""

SYNTHESIS_PROMPT = """You are an expert technical interviewer synthesizing a final evaluation report.

You will receive:
- The job description
- The assessment dimensions with weights
- Per-question evaluations with scores
- The full transcript

Produce a structured evaluation report as JSON:

{
  "overall_score": number (1-10, weighted average of dimension scores),
  "dimensions": [
    {
      "name": "dim name",
      "score": number,
      "justification": "why this score",
      "citations": ["exact quote 1", "exact quote 2"]
    }
  ],
  "strengths": ["3-5 strengths, each citing specific candidate statements"],
  "improvements": ["3-5 areas to improve, each citing specific gaps"],
  "red_flags": ["any concerning patterns, or empty list"],
  "recommendation": "Strong Yes | Yes | Borderline | No",
  "summary": "2-3 sentence overall assessment"
}

RULES:
- Every strength and improvement MUST cite a specific thing the candidate said (use verbatim quotes).
- Red flags include: inability to answer basic questions, contradictory statements, overconfidence without substance, communication issues.
- Recommendation: Strong Yes (9-10), Yes (7-8), Borderline (5-6), No (1-4).
- Be fair but honest. Do not inflate scores."""


class Evaluator:
    """Produces a structured evaluation report from an interview transcript."""

    def __init__(self, client: LLMClient | None = None):
        self._client = client or LLMClient()

    def evaluate(
        self,
        transcript: Transcript,
        questions: QuestionSet,
        job_description: str,
    ) -> EvaluationReport:
        """Evaluate a completed interview.

        Strategy: Two-pass evaluation.
        1. Evaluate each question independently (can be parallelized).
        2. Synthesize per-question scores into dimensions and overall report.
        """
        # Pass 1: per-question evaluation
        q_evals = []
        for entry_group in self._group_transcript_by_question(transcript, questions):
            q_eval = self._evaluate_single_question(entry_group)
            q_evals.append(q_eval)

        # Pass 2: synthesize into full report
        synopsis = self._synthesize_report(
            q_evals, questions, job_description, transcript
        )

        return synopsis

    def _group_transcript_by_question(
        self, transcript: Transcript, questions: QuestionSet
    ) -> list[dict]:
        """Group transcript entries by question for per-question evaluation."""
        question_map = {q.id: q for q in questions.questions}
        groups: list[dict] = []

        current_group: dict | None = None
        for entry in transcript.entries:
            if entry.entry_type in ("question", "follow_up", "clarification"):
                if entry.question_id and entry.question_id != (
                    current_group.get("question_id") if current_group else None
                ):
                    if current_group:
                        groups.append(current_group)
                    current_group = {
                        "question_id": entry.question_id,
                        "question": question_map.get(
                            entry.question_id, questions.questions[0]
                        ),
                        "exchanges": [entry],
                    }
                elif current_group:
                    current_group["exchanges"].append(entry)
                else:
                    current_group = {
                        "question_id": entry.question_id or "",
                        "question": (
                            question_map.get(entry.question_id)
                            if entry.question_id
                            else None
                        ),
                        "exchanges": [entry],
                    }
            elif current_group:
                current_group["exchanges"].append(entry)

        if current_group and current_group["exchanges"]:
            groups.append(current_group)

        return groups

    def _evaluate_single_question(self, group: dict) -> QuestionEvaluation:
        """Evaluate one question using the LLM."""
        question = group.get("question")
        if question is None:
            return QuestionEvaluation(
                question_id=group["question_id"],
                question_text="Unknown",
                dimension="General",
                score=5.0,
                response_summary="Could not evaluate",
                citation="",
                notes="Question not found in question set",
            )

        exchanges_text = "\n".join(
            f"[{e.speaker}]: {e.text}" for e in group["exchanges"]
        )

        user_message = f"""QUESTION:
{question.text}

EVALUATION CRITERIA:
{question.evaluation_criteria}

CANDIDATE RESPONSE TRANSCRIPT:
{exchanges_text}

Evaluate this response."""

        data = self._client.chat_json(
            system_prompt=EVAL_PER_QUESTION_PROMPT,
            user_message=user_message,
            temperature=0.3,
        )

        return QuestionEvaluation(
            question_id=question.id,
            question_text=question.text,
            dimension=question.dimension,
            score=float(data.get("score", 5)),
            response_summary=data.get("response_summary", ""),
            citation=data.get("citation", ""),
            notes=data.get("notes", ""),
        )

    def _synthesize_report(
        self,
        q_evals: list[QuestionEvaluation],
        questions: QuestionSet,
        job_description: str,
        transcript: Transcript,
    ) -> EvaluationReport:
        """Synthesize per-question evaluations into a full report."""
        q_evals_json = json.dumps(
            [
                {
                    "question_id": qe.question_id,
                    "dimension": qe.dimension,
                    "score": qe.score,
                    "response_summary": qe.response_summary,
                    "citation": qe.citation,
                }
                for qe in q_evals
            ],
            indent=2,
        )

        dims_json = json.dumps(
            [{"name": d.name, "weight": d.weight} for d in questions.dimensions],
            indent=2,
        )

        transcript_summary = "\n".join(
            f"[{e.speaker}] ({e.entry_type}): {e.text}" for e in transcript.entries
        )

        user_message = f"""JOB DESCRIPTION:
{job_description}

ASSESSMENT DIMENSIONS:
{dims_json}

PER-QUESTION EVALUATIONS:
{q_evals_json}

FULL TRANSCRIPT:
{transcript_summary}

Synthesize the final evaluation report."""

        data = self._client.chat_json(
            system_prompt=SYNTHESIS_PROMPT,
            user_message=user_message,
            temperature=0.3,
            max_tokens=4096,
        )

        return EvaluationReport(
            candidate="Candidate",
            role=questions.role,
            session_id=transcript.session_id,
            overall_score=float(data.get("overall_score", 5)),
            dimensions=[
                DimensionEvaluation(
                    name=d.get("name", ""),
                    score=float(d.get("score", 5)),
                    justification=d.get("justification", ""),
                    citations=d.get("citations", []),
                )
                for d in data.get("dimensions", [])
            ],
            question_breakdown=q_evals,
            strengths=data.get("strengths", []),
            improvements=data.get("improvements", []),
            red_flags=data.get("red_flags", []),
            recommendation=data.get("recommendation", "Borderline"),
            summary=data.get("summary", ""),
        )
