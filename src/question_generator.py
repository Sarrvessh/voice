"""Component 1 — Question Generator.

Takes a job description and candidate profile as input, produces a
structured QuestionSet tailored to both. The output is a pure data object
— no side effects, no coupling to the other components.
"""

from __future__ import annotations

from .llm_client import LLMClient
from .models import (
    AssessmentDimension,
    FollowUp,
    Question,
    QuestionSet,
)

SYSTEM_PROMPT = """You are an expert technical interviewer designing a question set for a job interview.

Your task: given a Job Description and Candidate Profile, generate a tailored set of interview questions.

Rules:
1. Extract 3-5 assessment dimensions from the JD. These are the *skills or areas* the role requires (e.g. "System Design", "Python Depth", "Debugging", "ML Theory"). Name them clearly.
2. For each dimension, write 1-3 questions ordered by increasing difficulty.
3. Each question must have:
   - A clear primary text
   - A list of key concepts the candidate should mention
   - 2-3 pre-planned follow-up questions for strong answers (each with a trigger condition)
   - Evaluation criteria explaining what makes a good vs weak answer
4. Questions should probe the candidate's *actual experience* — reference specific items from their profile where appropriate.
5. Avoid trivia or gotcha questions. Focus on reasoning, design thinking, and depth of understanding.
6. Total questions: 6-10.

Output MUST be a valid JSON object with this structure:
{
  "role": "string",
  "dimensions": [{"name": "string", "description": "string", "weight": number}],
  "questions": [
    {
      "id": "q1",
      "dimension": "dimension name",
      "text": "question text",
      "expected_concepts": ["concept1", "concept2"],
      "follow_ups": [
        {"trigger": "when candidate mentions X", "question": "follow-up text"}
      ],
      "evaluation_criteria": "what good vs weak looks like"
    }
  ]
}
"""


class QuestionGenerator:
    """Generates tailored interview questions from JD + candidate profile."""

    def __init__(self, client: LLMClient | None = None):
        self._client = client or LLMClient()

    def generate(self, job_description: str, candidate_profile: str) -> QuestionSet:
        """Generate a complete question set for the given role and candidate.

        Args:
            job_description: Full text of the job description.
            candidate_profile: Resume, LinkedIn summary, or similar.

        Returns:
            A structured QuestionSet ready for the interview conductor.
        """
        user_message = f"""JOB DESCRIPTION:
{job_description}

CANDIDATE PROFILE:
{candidate_profile}

Generate the interview question set as JSON."""

        data = self._client.chat_json(
            system_prompt=SYSTEM_PROMPT,
            user_message=user_message,
            temperature=0.7,
            max_tokens=4096,
        )

        return self._parse_response(data)

    def _parse_response(self, data: dict) -> QuestionSet:
        """Parse the LLM JSON response into our Pydantic models."""
        dimensions = [
            AssessmentDimension(
                name=d["name"],
                description=d.get("description", ""),
                weight=float(d.get("weight", 1.0)),
            )
            for d in data.get("dimensions", [])
        ]

        questions = []
        for i, q in enumerate(data.get("questions", [])):
            follow_ups = [
                FollowUp(trigger=f.get("trigger", ""), question=f.get("question", ""))
                for f in q.get("follow_ups", [])
            ]
            questions.append(
                Question(
                    id=q.get("id", f"q{i+1}"),
                    dimension=q.get("dimension", "General"),
                    text=q.get("text", ""),
                    expected_concepts=q.get("expected_concepts", []),
                    follow_ups=follow_ups,
                    evaluation_criteria=q.get("evaluation_criteria", ""),
                )
            )

        return QuestionSet(
            role=data.get("role", "Unknown"),
            dimensions=dimensions,
            questions=questions,
        )
