#!/usr/bin/env python3
"""CLI entry point for the Technical Interview Agent.

Usage:
    python run_interview.py --jd demos/swe_jd.md --profile demos/swe_candidate.md
    python run_interview.py --jd demos/ds_jd.md --profile demos/ds_candidate.md
    python run_interview.py --jd demos/swe_jd.md --profile demos/swe_candidate.md --text-only
    python run_interview.py --jd demos/swe_jd.md --profile demos/swe_candidate.md --eval-only transcript.json
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

# Add src to path
sys.path.insert(0, str(Path(__file__).parent))

from src.llm_client import LLMClient
from src.question_generator import QuestionGenerator
from src.interview_conductor import InterviewConductor
from src.evaluator import Evaluator
from src.voice_io import VoiceIO
from src.models import Transcript

try:
    from rich.console import Console
    from rich.panel import Panel
    from rich.table import Table
    from rich.markdown import Markdown

    console = Console()
    HAS_RICH = True
except ImportError:
    HAS_RICH = False
    console = None


def load_file(path: str) -> str:
    """Load text from a file."""
    with open(path, encoding="utf-8") as f:
        return f.read()


def save_json(data, path: str) -> None:
    """Save data as formatted JSON."""
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, default=str, ensure_ascii=False)
    print(f"Saved: {path}")


def print_report(report) -> None:
    """Pretty-print an evaluation report."""
    if HAS_RICH:
        console.print(
            Panel.fit(
                f"[bold]Evaluation Report[/bold]\n"
                f"Candidate: {report.candidate}\n"
                f"Role: {report.role}\n"
                f"Session: {report.session_id}",
                title="Technical Interview Agent",
            )
        )

        # Overall score
        color = "green" if report.overall_score >= 7 else "yellow" if report.overall_score >= 5 else "red"
        console.print(f"\n[bold]Overall Score:[/bold] [{color}]{report.overall_score:.1f}/10[/{color}]")
        console.print(f"[bold]Recommendation:[/bold] {report.recommendation}")
        console.print(f"\n[italic]{report.summary}[/italic]\n")

        # Dimensions table
        table = Table(title="Assessment Dimensions")
        table.add_column("Dimension", style="cyan")
        table.add_column("Score", style="bold")
        table.add_column("Justification")

        for d in report.dimensions:
            table.add_row(d.name, f"{d.score:.1f}/10", d.justification[:120] + "...")
        console.print(table)

        # Strengths
        console.print("\n[bold green]Strengths:[/bold green]")
        for s in report.strengths:
            console.print(f"  + {s}")

        # Improvements
        console.print("\n[bold yellow]Areas for Improvement:[/bold yellow]")
        for imp in report.improvements:
            console.print(f"  - {imp}")

        # Red flags
        if report.red_flags:
            console.print("\n[bold red]Red Flags:[/bold red]")
            for rf in report.red_flags:
                console.print(f"  ! {rf}")

        # Question breakdown
        console.print("\n[bold]Question-by-Question Breakdown:[/bold]")
        for qe in report.question_breakdown:
            console.print(
                f"  Q: {qe.question_text[:100]}...\n"
                f"     Score: {qe.score:.1f}/10 | {qe.notes}\n"
                f'     Citation: "{qe.citation}"\n'
            )
    else:
        print(f"\n{'='*60}")
        print(f"EVALUATION REPORT")
        print(f"{'='*60}")
        print(f"Candidate: {report.candidate}")
        print(f"Role: {report.role}")
        print(f"Overall Score: {report.overall_score:.1f}/10")
        print(f"Recommendation: {report.recommendation}")
        print(f"\n{report.summary}\n")
        print("Dimensions:")
        for d in report.dimensions:
            print(f"  {d.name}: {d.score:.1f}/10 — {d.justification[:100]}...")
        print("\nStrengths:")
        for s in report.strengths:
            print(f"  + {s}")
        print("\nImprovements:")
        for imp in report.improvements:
            print(f"  - {imp}")
        if report.red_flags:
            print("\nRed Flags:")
            for rf in report.red_flags:
                print(f"  ! {rf}")


def main():
    parser = argparse.ArgumentParser(
        description="Technical Interview Agent — AI-powered technical interviews"
    )
    parser.add_argument(
        "--jd", required=True, help="Path to job description file (markdown or text)"
    )
    parser.add_argument(
        "--profile",
        required=True,
        help="Path to candidate profile file (resume, LinkedIn summary, etc.)",
    )
    parser.add_argument(
        "--text-only",
        action="store_true",
        help="Run in text-only mode (no voice I/O)",
    )
    parser.add_argument(
        "--eval-only",
        metavar="TRANSCRIPT",
        help="Skip interview, evaluate an existing transcript JSON file",
    )
    parser.add_argument(
        "--output-dir",
        default="output",
        help="Directory for output files (default: output/)",
    )
    parser.add_argument(
        "--model",
        default=None,
        help="Override the LLM model (default from OPENROUTER_MODEL env)",
    )

    args = parser.parse_args()

    # Ensure output directory exists
    Path(args.output_dir).mkdir(parents=True, exist_ok=True)

    # Load inputs
    jd_text = load_file(args.jd)
    profile_text = load_file(args.profile)

    print("=" * 60)
    print("TECHNICAL INTERVIEW AGENT")
    print("=" * 60)

    # Initialize shared LLM client
    client = LLMClient(model=args.model) if args.model else LLMClient()
    voice_enabled = not args.text_only

    # --- Evaluation-only mode ---
    if args.eval_only:
        print("\n[Mode: Evaluation only]")
        transcript_data = json.loads(load_file(args.eval_only))
        transcript = Transcript(**transcript_data)

        generator = QuestionGenerator(client)
        question_set = generator.generate(jd_text, profile_text)

        evaluator = Evaluator(client)
        report = evaluator.evaluate(transcript, question_set, jd_text)

        report_path = Path(args.output_dir) / "evaluation_report.json"
        save_json(report.model_dump(), str(report_path))
        print_report(report)
        return

    # --- Full pipeline ---
    print("\n[Step 1/3] Generating tailored question set...")
    generator = QuestionGenerator(client)
    question_set = generator.generate(jd_text, profile_text)

    qs_path = Path(args.output_dir) / "question_set.json"
    save_json(question_set.model_dump(), str(qs_path))

    print(f"  Generated {len(question_set.questions)} questions across "
          f"{len(question_set.dimensions)} dimensions:")
    for d in question_set.dimensions:
        print(f"    - {d.name} (weight: {d.weight})")

    print("\n[Step 2/3] Conducting interview...")
    voice = VoiceIO(voice_enabled=voice_enabled)
    conductor = InterviewConductor(client, voice=voice, voice_enabled=voice_enabled)
    transcript = conductor.conduct(question_set)

    transcript_path = Path(args.output_dir) / "transcript.json"
    save_json(transcript.model_dump(), str(transcript_path))

    print(f"\n  Interview complete. {len(transcript.entries)} exchanges recorded.")
    if transcript.skipped_questions:
        print(f"  Skipped questions: {transcript.skipped_questions}")

    print("\n[Step 3/3] Evaluating responses...")
    evaluator = Evaluator(client)
    report = evaluator.evaluate(transcript, question_set, jd_text)

    report_path = Path(args.output_dir) / "evaluation_report.json"
    save_json(report.model_dump(), str(report_path))

    print("\n" + "=" * 60)
    print_report(report)

    print(f"\nAll outputs saved to: {args.output_dir}/")
    print(f"  - question_set.json")
    print(f"  - transcript.json")
    print(f"  - evaluation_report.json")


if __name__ == "__main__":
    main()
