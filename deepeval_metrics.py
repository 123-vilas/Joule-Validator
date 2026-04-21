"""
Custom DeepEval metrics for evaluating SAP Joule AI responses
captured from HANA Cloud Central.

Each metric receives a LLMTestCase where:
  input           = the prompt sent to Joule
  actual_output   = JSON string with fields:
                      success, confidence, reasoning, issues, recommendations,
                      page_url, page_title,
                      joule_response_text, detected_buttons, clicked_button
  expected_output = keyword the page URL/title should contain (e.g. "tenants")
"""
import json
from deepeval.metrics import BaseMetric
from deepeval.test_case import LLMTestCase


class JouleSuccessMetric(BaseMetric):
    """Passes when Joule's AI-validated response is marked as successful."""

    name = "Joule Action Success"

    def __init__(self, threshold: float = 0.5):
        self.threshold = threshold

    def measure(self, test_case: LLMTestCase, *args, **kwargs) -> float:
        try:
            output = json.loads(test_case.actual_output)
            success = output.get("success", False)
            self.score = 1.0 if success else 0.0
            reasoning = output.get("reasoning", "No reasoning provided")[:150]
            self.reason = f"{'Success' if success else 'Failure'}: {reasoning}"
        except (json.JSONDecodeError, TypeError) as e:
            self.score = 0.0
            self.reason = f"JSON parse error: {e}"
        return self.score

    async def a_measure(self, test_case: LLMTestCase, *args, **kwargs) -> float:
        return self.measure(test_case)

    @property
    def is_successful(self) -> bool:
        return self.score >= self.threshold


class JouleConfidenceMetric(BaseMetric):
    """Passes when the AI validator's confidence score meets the threshold."""

    name = "Joule AI Confidence"

    def __init__(self, threshold: float = 0.7):
        self.threshold = threshold

    def measure(self, test_case: LLMTestCase, *args, **kwargs) -> float:
        try:
            output = json.loads(test_case.actual_output)
            confidence = output.get("confidence", 0)
            self.score = confidence / 100.0
            self.reason = (
                f"AI confidence: {confidence}% "
                f"(threshold: {int(self.threshold * 100)}%)"
            )
        except (json.JSONDecodeError, TypeError) as e:
            self.score = 0.0
            self.reason = f"JSON parse error: {e}"
        return self.score

    async def a_measure(self, test_case: LLMTestCase, *args, **kwargs) -> float:
        return self.measure(test_case)

    @property
    def is_successful(self) -> bool:
        return self.score >= self.threshold


class JouleNavigationMetric(BaseMetric):
    """
    Passes when the resulting page URL or title contains the expected keyword.
    Uses test_case.expected_output as the keyword (e.g. "tenants", "alerts").
    Falls back to the success flag when no expected keyword is provided.
    """

    name = "Joule Navigation Accuracy"

    def __init__(self, threshold: float = 0.5):
        self.threshold = threshold

    def measure(self, test_case: LLMTestCase, *args, **kwargs) -> float:
        try:
            output = json.loads(test_case.actual_output)
            expected = (test_case.expected_output or "").lower().strip()

            if not expected:
                self.score = 1.0 if output.get("success") else 0.0
                self.reason = "No navigation keyword set; using success flag"
                return self.score

            page_url = output.get("page_url", "").lower()
            page_title = output.get("page_title", "").lower()
            reasoning = output.get("reasoning", "").lower()

            url_match = expected in page_url
            title_match = expected in page_title
            reason_match = expected in reasoning

            if url_match and title_match:
                self.score = 1.0
                self.reason = f"URL and title both contain '{expected}'"
            elif url_match or title_match:
                self.score = 0.7
                loc = "URL" if url_match else "title"
                self.reason = f"Page {loc} contains '{expected}'"
            elif reason_match:
                self.score = 0.4
                self.reason = (
                    f"'{expected}' found in AI reasoning but not in URL/title"
                )
            else:
                self.score = 0.0
                self.reason = (
                    f"Expected '{expected}' not found — "
                    f"URL: '{page_url[:60]}', title: '{page_title[:40]}'"
                )
        except (json.JSONDecodeError, TypeError) as e:
            self.score = 0.0
            self.reason = f"JSON parse error: {e}"
        return self.score

    async def a_measure(self, test_case: LLMTestCase, *args, **kwargs) -> float:
        return self.measure(test_case)

    @property
    def is_successful(self) -> bool:
        return self.score >= self.threshold


class JouleNoIssuesMetric(BaseMetric):
    """
    Passes when Joule's response has no issues.
    Score degrades to 0.5 for minor issues and 0.0 for critical issues.
    """

    name = "Joule Issue-Free Response"

    _CRITICAL_KEYWORDS = {"error", "failed", "crash", "timeout", "not found", "exception"}

    def __init__(self, threshold: float = 0.5):
        self.threshold = threshold

    def measure(self, test_case: LLMTestCase, *args, **kwargs) -> float:
        try:
            output = json.loads(test_case.actual_output)
            issues = output.get("issues", [])

            if not issues:
                self.score = 1.0
                self.reason = "No issues detected"
                return self.score

            critical = [
                i for i in issues
                if any(kw in i.lower() for kw in self._CRITICAL_KEYWORDS)
            ]
            if critical:
                self.score = 0.0
                self.reason = f"Critical issues: {'; '.join(critical[:2])}"
            else:
                self.score = 0.5
                self.reason = f"Minor issues: {'; '.join(str(i) for i in issues[:2])}"
        except (json.JSONDecodeError, TypeError) as e:
            self.score = 0.0
            self.reason = f"JSON parse error: {e}"
        return self.score

    async def a_measure(self, test_case: LLMTestCase, *args, **kwargs) -> float:
        return self.measure(test_case)

    @property
    def is_successful(self) -> bool:
        return self.score >= self.threshold


class JouleActionExecutedMetric(BaseMetric):
    """
    Checks whether Joule presented an action button AND the system clicked it.

    Scoring:
      1.0 — action button was detected and successfully clicked
      0.8 — no buttons appeared but Joule handled the request directly (success=True)
      0.3 — no buttons appeared and Joule did not handle the request (success=False)
      0.0 — buttons were detected but none were clicked (click failed)
    """

    name = "Joule Action Executed"

    def __init__(self, threshold: float = 0.5):
        self.threshold = threshold

    def measure(self, test_case: LLMTestCase, *args, **kwargs) -> float:
        try:
            output = json.loads(test_case.actual_output)
            detected = output.get("detected_buttons", [])
            clicked = output.get("clicked_button")
            success = output.get("success", False)

            if clicked:
                self.score = 1.0
                self.reason = f"Action button clicked: '{clicked}'"
            elif not detected:
                self.score = 0.8 if success else 0.3
                outcome = "handled request directly" if success else "did not handle request"
                self.reason = f"No action buttons in response — Joule {outcome}"
            else:
                self.score = 0.0
                self.reason = f"Buttons detected {detected[:3]} but none were clicked"

        except (json.JSONDecodeError, TypeError) as e:
            self.score = 0.0
            self.reason = f"JSON parse error: {e}"
        return self.score

    async def a_measure(self, test_case: LLMTestCase, *args, **kwargs) -> float:
        return self.measure(test_case)

    @property
    def is_successful(self) -> bool:
        return self.score >= self.threshold
