# Technical Interview Agent — Design Rationale

## How the Three Components Are Separated

The system is designed around three independently usable components that communicate through typed Pydantic data models. Each has a single responsibility, a clear input/output contract, and zero knowledge of the others' internals.

### Separation Mechanism

The components are coupled only through **data**, never through control flow or shared state:

```
QuestionGenerator  ──(QuestionSet)──▶  InterviewConductor  ──(Transcript)──▶  Evaluator
       ▲                                    │                                      │
       │                                    │                                      │
       └──(JD + Profile)────────────────────┴──────────────────────────────────────┘
```

| Component | Input | Output | Depends On |
|---|---|---|---|
| **QuestionGenerator** | JD text + profile text | `QuestionSet` (Pydantic model) | LLM only |
| **InterviewConductor** | `QuestionSet` | `Transcript` (Pydantic model) | LLM + VoiceIO |
| **Evaluator** | `Transcript` + `QuestionSet` + JD | `EvaluationReport` (Pydantic model) | LLM only |

### Why This Matters

1. **Swap the question strategy without touching anything else.** Want questions from a static bank instead of LLM-generated? Write a new generator that produces the same `QuestionSet` shape. The conductor and evaluator don't care how questions were created.

2. **Re-evaluate old interviews.** The evaluator works purely from a saved transcript + question set. You can re-run it with different evaluation criteria, a different LLM, or even a different evaluator implementation — no need to re-interview the candidate.

3. **Test components in isolation.** The question generator can be tested by checking that its `QuestionSet` output is well-formed. The evaluator can be tested with synthetic transcripts. The conductor's decision logic can be tested with canned candidate responses.

4. **Swap the LLM provider.** All three components use a shared `LLMClient` that wraps the OpenAI-compatible API. To change from OpenRouter to a direct Anthropic or Google provider, modify only `llm_client.py` — the three components remain untouched.

### Voice/Text Decoupling

The voice layer (`voice_io.py`) is injected into the conductor as a dependency. To switch from voice to text-only mode, pass `voice_enabled=False` or replace the `VoiceIO` instance. The conductor's interview logic does not change.

---

## Design Decisions

### Pydantic as the Contract

All inter-component data uses Pydantic models (`QuestionSet`, `Transcript`, `EvaluationReport`). This gives us:
- **Type safety**: IDE autocompletion, mypy validation
- **Serialization**: `.model_dump()` for JSON persistence, `.model_validate()` for loading
- **Documentation**: Field descriptions serve as inline documentation
- **Evolution**: Add optional fields without breaking existing consumers

### LLM-Based Decision Making in the Conductor

Rather than hard-coding rules for when to follow up vs move on, the conductor delegates to the LLM. The system prompt encodes the decision rules but the LLM applies nuanced judgment — it can detect subtle cues that a rule engine would miss (e.g., a candidate who *sounds* confident but is actually evading).

### Multi-Pass Evaluation

The evaluator uses two passes:
1. **Per-question scoring**: Each question is evaluated independently with its specific criteria
2. **Synthesis**: Per-question scores are aggregated into dimensions and an overall report

This prevents recency bias and anchoring effects that would occur if the LLM tried to score everything at once.

### Citations Are Enforced

The evaluation prompt explicitly demands verbatim quotes ("citation" field). This forces the LLM to ground its assessment in actual candidate responses rather than hallucinating a narrative.

---

## Edge Cases Handled

| Scenario | Conductor Behavior |
|---|---|
| **Candidate goes silent** | After 15s timeout, gentle prompt. After second silence, offers to repeat or skip. |
| **Off-topic response** | LLM detects irrelevance and generates a redirect response. |
| **Clarification requested** | LLM rephrases the question. System prompt forbids hinting at answers. |
| **Candidate wants to skip** | Detected via keyword matching ("skip"), question marked as skipped. |
| **Very short/vague answer** | LLM classifies it as "weak" and generates a probing follow-up. |
| **All follow-ups exhausted** | LLM receives empty follow-up list and correctly generates "next_question" action. |

---

## Running the Agent

```bash
# Install dependencies
pip install -r requirements.txt

# Set your OpenRouter API key
cp .env.example .env
# Edit .env with your actual key

# Run a full interview (voice mode)
python run_interview.py --jd demos/swe_jd.md --profile demos/swe_candidate.md

# Run in text-only mode
python run_interview.py --jd demos/swe_jd.md --profile demos/swe_candidate.md --text-only

# Evaluate an existing transcript
python run_interview.py --jd demos/swe_jd.md --profile demos/swe_candidate.md --eval-only output/transcript.json

# Run the Data Scientist demo
python run_interview.py --jd demos/ds_jd.md --profile demos/ds_candidate.md --text-only
```
