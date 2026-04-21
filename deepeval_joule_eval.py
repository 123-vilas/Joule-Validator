#!/usr/bin/env python3
"""
DeepEval evaluation for SAP Joule AI in HANA Cloud Central.

Two-phase workflow:
  Phase 1 — Capture:
    Opens a browser, sends each prompt to Joule, WAITS for Joule to fully
    respond, detects and CLICKS any action buttons Joule presents, waits for
    the resulting navigation / dialog to complete, then captures a screenshot
    of the final state and runs AI validation via SAP AI Core (Claude).

  Phase 2 — Evaluate:
    DeepEval applies 5 custom metrics to every captured response and
    produces a JSON report.

Usage:
  python deepeval_joule_eval.py                         # capture + evaluate
  python deepeval_joule_eval.py --results-file PATH     # skip capture, re-evaluate saved JSON
  python deepeval_joule_eval.py --capture-only          # capture only, no evaluation
"""

import argparse
import json
import time
from datetime import datetime
from pathlib import Path

from deepeval import evaluate
from deepeval.test_case import LLMTestCase

from deepeval_metrics import (
    JouleActionExecutedMetric,
    JouleConfidenceMetric,
    JouleNavigationMetric,
    JouleNoIssuesMetric,
    JouleSuccessMetric,
)

# ---------------------------------------------------------------------------
# Test suite — one entry per Joule interaction to be evaluated
# ---------------------------------------------------------------------------
JOULE_TEST_SUITE = [
    {
        "name": "Create Instance",
        "prompt": "create Instance",
        "expected_navigation": "instance",
        "description": "Joule should open the Create Instance wizard or dialog",
    },
    {
        "name": "Show Alerts Overview",
        "prompt": "Show Alerts Overview",
        "expected_navigation": "alerts",
        "description": "Joule should display the Alerts Overview section",
    },
    {
        "name": "Create Migration",
        "prompt": "Create Migration",
        "expected_navigation": "migration",
        "description": "Joule should open the Create Migration workflow",
    },
    {
        "name": "Open Tenants",
        "prompt": "open Tenants",
        "expected_navigation": "tenants",
        "description": "Joule should navigate to the Tenants listing page",
    },
    {
        "name": "Performance Monitor",
        "prompt": "open performance monitor",
        "expected_navigation": "performance",
        "description": "Joule should navigate to the Performance Monitor section",
    },
    {
        "name": "Show All Instances",
        "prompt": "show all instances",
        "expected_navigation": "instances",
        "description": "Joule should display all available HANA Cloud instances",
    },
]


# ---------------------------------------------------------------------------
# Phase 1: Capture — uses JouleResponseHandler for smart waits + auto-click
# ---------------------------------------------------------------------------

def capture_joule_responses(test_suite: list) -> list:
    """
    For each test case:
      1. Sends the prompt to Joule.
      2. Waits for Joule to stop "thinking" (no fixed sleeps).
      3. Waits for the response text to stabilise.
      4. Detects action buttons in Joule's response.
      5. Clicks the best matching button (if any).
      6. Waits for the resulting navigation / dialog to settle.
      7. Captures a screenshot of the FINAL state.
      8. AI-validates the final state via SAP AI Core (Claude).
    """
    from browser_automation import JouleAutomation
    from ai_validator import AIValidator
    from joule_response_handler import JouleResponseHandler

    _section("Phase 1 — Capturing Joule Responses")

    browser = JouleAutomation()
    ai_validator = AIValidator()
    handler = JouleResponseHandler(browser, ai_validator)

    captured = []

    try:
        browser.initialize_browser(headless=False)
        browser.login_to_hana_cloud()
        ai_validator.get_access_token()

        for idx, case in enumerate(test_suite, 1):
            print(f"\n[{idx}/{len(test_suite)}] {case['name']}")
            print(f"  Prompt: \"{case['prompt']}\"")

            result = handler.execute(case["prompt"], case["expected_navigation"])

            # Attach test-suite metadata not produced by the handler
            result["name"] = case["name"]
            result["description"] = case["description"]

            captured.append(result)

            # Brief pause between tests so the page settles
            time.sleep(2)

    finally:
        browser.close_browser()

    return captured


def save_captured(captured: list) -> str:
    """Persists captured responses to results/joule_captured_<ts>.json."""
    Path("results").mkdir(exist_ok=True)
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    path = f"results/joule_captured_{ts}.json"
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(captured, fh, indent=2)
    print(f"\nCaptured responses saved: {path}")
    return path


# ---------------------------------------------------------------------------
# Phase 2: DeepEval evaluation
# ---------------------------------------------------------------------------

def build_test_cases(captured: list) -> list:
    """
    Converts captured Joule results into DeepEval LLMTestCase objects.

    actual_output carries everything the metrics need as a JSON string,
    including the new fields added by JouleResponseHandler:
      joule_response_text, detected_buttons, clicked_button.
    """
    test_cases = []
    for resp in captured:
        v = resp.get("validation", {})
        actual_output = json.dumps(
            {
                "success": v.get("success", False),
                "confidence": v.get("confidence", 0),
                "reasoning": v.get("reasoning", ""),
                "issues": v.get("issues", []),
                "recommendations": v.get("recommendations", []),
                "page_url": resp.get("page_url", ""),
                "page_title": resp.get("page_title", ""),
                # Handler-specific fields
                "joule_response_text": resp.get("joule_response_text", ""),
                "detected_buttons": resp.get("detected_buttons", []),
                "clicked_button": resp.get("clicked_button"),
            }
        )
        tc = LLMTestCase(
            input=resp["prompt"],
            actual_output=actual_output,
            expected_output=resp.get("expected_navigation", ""),
            additional_metadata={
                "name": resp.get("name", resp["prompt"]),
                "description": resp.get("description", ""),
                "captured_at": resp.get("captured_at", ""),
                "screenshot": resp.get("screenshot", ""),
                "clicked_button": resp.get("clicked_button"),
            },
        )
        test_cases.append(tc)
    return test_cases


def run_evaluation(test_cases: list) -> dict:
    """
    Applies all 5 custom metrics via DeepEval's evaluate() and returns a
    structured JSON-serialisable report.
    """
    _section("Phase 2 — DeepEval Evaluation")

    metrics = [
        JouleSuccessMetric(threshold=0.5),
        JouleConfidenceMetric(threshold=0.7),
        JouleNavigationMetric(threshold=0.5),
        JouleNoIssuesMetric(threshold=0.5),
        JouleActionExecutedMetric(threshold=0.5),
    ]

    print(f"Metrics : {[m.name for m in metrics]}")
    print(f"Cases   : {len(test_cases)}\n")

    try:
        evaluate(test_cases, metrics)
    except Exception as exc:
        # Graceful degradation if Confident AI login is unavailable
        print(f"[Warning] evaluate() raised: {exc}")
        print("Continuing with local metric scoring ...\n")

    return _build_report(test_cases, metrics)


def _build_report(test_cases: list, metrics: list) -> dict:
    """Re-applies metrics and assembles the final JSON report."""
    case_results = []
    for tc in test_cases:
        meta = tc.additional_metadata or {}
        case_summary = {
            "name": meta.get("name", tc.input),
            "prompt": tc.input,
            "description": meta.get("description", ""),
            "screenshot": meta.get("screenshot", ""),
            "clicked_button": meta.get("clicked_button"),
            "metrics": {},
        }

        for m in metrics:
            m.measure(tc)
            case_summary["metrics"][m.name] = {
                "score": round(m.score, 3),
                "passed": m.is_successful,
                "reason": m.reason,
                "threshold": m.threshold,
            }

        case_summary["overall_passed"] = all(
            case_summary["metrics"][m.name]["passed"] for m in metrics
        )
        case_results.append(case_summary)

    total = len(case_results)
    passed = sum(1 for c in case_results if c["overall_passed"])

    return {
        "evaluation_timestamp": datetime.now().isoformat(),
        "framework": "deepeval",
        "summary": {
            "total_tests": total,
            "passed": passed,
            "failed": total - passed,
            "pass_rate": round(passed / total * 100, 1) if total else 0,
        },
        "metrics_overview": {
            m.name: {
                "threshold": m.threshold,
                "pass_count": sum(
                    1 for c in case_results if c["metrics"][m.name]["passed"]
                ),
                "avg_score": (
                    round(
                        sum(c["metrics"][m.name]["score"] for c in case_results) / total,
                        3,
                    )
                    if total
                    else 0
                ),
            }
            for m in metrics
        },
        "test_cases": case_results,
    }


# ---------------------------------------------------------------------------
# Output helpers
# ---------------------------------------------------------------------------

def print_report(report: dict) -> None:
    s = report["summary"]
    _section("Joule DeepEval Evaluation Report")
    print(f"Pass Rate : {s['pass_rate']}%  ({s['passed']}/{s['total_tests']} passed)")
    print()

    print("Metrics Overview:")
    for mname, m in report["metrics_overview"].items():
        print(
            f"  {mname}"
            f"\n    Passed {m['pass_count']}/{s['total_tests']}"
            f"  |  avg_score = {m['avg_score']}"
        )
    print()

    print("Per-Test Results:")
    for case in report["test_cases"]:
        icon = "PASS" if case["overall_passed"] else "FAIL"
        clicked = f"  [clicked: {case['clicked_button']}]" if case["clicked_button"] else ""
        print(f"  [{icon}] {case['name']}{clicked}")
        for mname, m in case["metrics"].items():
            tick = "+" if m["passed"] else "-"
            print(f"    {tick} {mname}: {m['score']:.3f} | {m['reason'][:90]}")
    print("=" * 60)


def save_report(report: dict) -> str:
    Path("results").mkdir(exist_ok=True)
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    path = f"results/deepeval_report_{ts}.json"
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(report, fh, indent=2)
    print(f"\nReport saved: {path}")
    return path


def _section(title: str) -> None:
    print("\n" + "=" * 60)
    print(title)
    print("=" * 60)


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

def main() -> None:
    parser = argparse.ArgumentParser(
        description="Evaluate SAP Joule AI responses using DeepEval"
    )
    parser.add_argument(
        "--results-file",
        metavar="PATH",
        help="Path to a previously captured JSON file (skips browser automation)",
    )
    parser.add_argument(
        "--capture-only",
        action="store_true",
        help="Only capture Joule responses; skip DeepEval evaluation",
    )
    args = parser.parse_args()

    # ---- Phase 1 ----
    if args.results_file:
        print(f"Loading captured responses: {args.results_file}")
        with open(args.results_file, encoding="utf-8") as fh:
            captured = json.load(fh)
    else:
        captured = capture_joule_responses(JOULE_TEST_SUITE)
        save_captured(captured)

    if args.capture_only:
        print("\nCapture-only mode — evaluation skipped.")
        return

    # ---- Phase 2 ----
    test_cases = build_test_cases(captured)
    report = run_evaluation(test_cases)
    print_report(report)
    save_report(report)


if __name__ == "__main__":
    main()
