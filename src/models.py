"""Data models for the Technical Interview Agent.

These Pydantic models serve as the typed contract between the three
separable components: QuestionGenerator, InterviewConductor, and Evaluator.
"""

from __future__ import annotations

from datetime import datetime
from typing import List, Optional
from uuid import uuid4

from pydantic import BaseModel, Field


# ---------------------------------------------------------------------------
# Question Generator outputs
# ---------------------------------------------------------------------------

class FollowUp(BaseModel):
    """A pre-planned follow-up question for when a candidate gives a strong answer."""

    trigger: str = Field(description="What kind of response triggers this follow-up")
    question: str = Field(description="The follow-up question text")


class Question(BaseModel):
    """A single interview question with its evaluation criteria."""

    id: str = Field(default_factory=lambda: uuid4().hex[:8])
    dimension: str = Field(description="Assessment dimension this question belongs to")
    text: str = Field(description="Primary question text")
    expected_concepts: List[str] = Field(
        default_factory=list,
        description="Key concepts the candidate should mention",
    )
    follow_ups: List[FollowUp] = Field(
        default_factory=list,
        description="Pre-planned follow-ups for strong answers",
    )
    evaluation_criteria: str = Field(
        description="What constitutes a good vs weak answer for this question",
    )


class AssessmentDimension(BaseModel):
    """A dimension of assessment derived from the job description."""

    name: str = Field(description="Dimension name, e.g. 'System Design'")
    description: str = Field(description="What this dimension assesses")
    weight: float = Field(default=1.0, description="Relative weight in overall score")


class QuestionSet(BaseModel):
    """Complete set of questions for an interview session."""

    role: str = Field(description="Job role being interviewed for")
    dimensions: List[AssessmentDimension] = Field(description="Assessment dimensions")
    questions: List[Question] = Field(description="Ordered list of questions")


# ---------------------------------------------------------------------------
# Interview Conductor outputs (transcript)
# ---------------------------------------------------------------------------

class TranscriptEntry(BaseModel):
    """A single turn in the interview conversation."""

    timestamp: str = Field(description="ISO timestamp of this entry")
    speaker: str = Field(description="'agent' or 'candidate'")
    text: str = Field(description="What was said")
    question_id: Optional[str] = Field(
        default=None, description="Which question this relates to, if any"
    )
    entry_type: str = Field(
        default="answer",
        description="One of: question, answer, follow_up, clarification, redirect, closing",
    )


class Transcript(BaseModel):
    """Full interview transcript."""

    session_id: str = Field(default_factory=lambda: uuid4().hex[:8])
    role: str
    started_at: str
    ended_at: str = ""
    entries: List[TranscriptEntry] = Field(default_factory=list)
    skipped_questions: List[str] = Field(default_factory=list)
    clarifications_requested: int = 0


# ---------------------------------------------------------------------------
# Evaluator outputs
# ---------------------------------------------------------------------------

class QuestionEvaluation(BaseModel):
    """Evaluation of a single question's answer."""

    question_id: str
    question_text: str
    dimension: str
    score: float = Field(ge=1, le=10, description="1-10 score")
    response_summary: str = Field(description="Summary of the candidate's answer")
    citation: str = Field(
        description="Verbatim excerpt from the candidate's response"
    )
    notes: str = Field(default="", description="Evaluator commentary")


class DimensionEvaluation(BaseModel):
    """Evaluation of a single assessment dimension."""

    name: str
    score: float = Field(ge=1, le=10)
    justification: str
    citations: List[str] = Field(
        default_factory=list,
        description="Specific things the candidate said supporting this score",
    )


class EvaluationReport(BaseModel):
    """Structured evaluation report — the final output."""

    candidate: str
    role: str
    session_id: str
    overall_score: float = Field(ge=1, le=10)
    dimensions: List[DimensionEvaluation]
    question_breakdown: List[QuestionEvaluation]
    strengths: List[str] = Field(description="3-5 strengths with citations")
    improvements: List[str] = Field(
        description="3-5 areas for improvement with citations"
    )
    red_flags: List[str] = Field(
        default_factory=list, description="Any concerning patterns observed"
    )
    recommendation: str = Field(
        description="One of: Strong Yes / Yes / Borderline / No"
    )
    summary: str = Field(description="2-3 sentence overall assessment")
