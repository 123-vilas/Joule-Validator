# promptfoo_joule_provider.py
"""
Promptfoo Python provider for SAP Joule AI in HANA Cloud Central.

Promptfoo calls call_api(prompt, options, context) for each test case.
A module-level singleton keeps the browser open across all test cases so
we don't pay the browser-launch cost on every prompt.

Run via promptfoo:
  npx promptfoo eval --config promptfoo_config.yaml
"""

import atexit
import json
import time

from browser_automation import JouleAutomation
from ai_validator import AIValidator
from config import Config


class JouleProvider:
    def __init__(self):
        self.browser = None
        self.ai_validator = None

    def setup(self):
        if not self.browser:
            self.browser = JouleAutomation()
            self.browser.initialize_browser(headless=True)
            self.browser.login_to_hana_cloud()

        if not self.ai_validator:
            self.ai_validator = AIValidator()
            self.ai_validator.get_access_token()

    def call_api(self, prompt, options=None):
        """
        Called by promptfoo for each test case.

        Returns a dict with:
          output   – JSON string with success, confidence, reasoning, issues, etc.
          metadata – latency and timestamp
        """
        try:
            self.setup()

            self.browser.send_joule_prompt(prompt)
            time.sleep(Config.JOULE_RESPONSE_WAIT)

            screenshot_path = self.browser.capture_screenshot()
            page_info = self.browser.get_page_info()

            validation = self.ai_validator.validate_screenshot(
                screenshot_path, prompt, page_info
            )

            return {
                "output": json.dumps(
                    {
                        "success": validation.get("success"),
                        "confidence": validation.get("confidence"),
                        "reasoning": validation.get("reasoning"),
                        "issues": validation.get("issues", []),
                        "recommendations": validation.get("recommendations", []),
                        "page_url": page_info["url"],
                        "page_title": page_info["title"],
                        "screenshot": screenshot_path,
                    }
                ),
                "metadata": {
                    "latency": Config.JOULE_RESPONSE_WAIT * 1000,
                    "timestamp": page_info["timestamp"],
                },
            }

        except Exception as exc:
            return {
                "output": json.dumps(
                    {
                        "success": False,
                        "confidence": 0,
                        "reasoning": f"Error: {exc}",
                        "issues": [str(exc)],
                        "recommendations": [],
                        "page_url": "",
                        "page_title": "",
                        "screenshot": "",
                    }
                ),
                "error": str(exc),
            }

    def cleanup(self):
        if self.browser:
            self.browser.close_browser()
            self.browser = None


# ---------------------------------------------------------------------------
# Module-level singleton — one browser for the entire promptfoo run
# ---------------------------------------------------------------------------
_provider: JouleProvider | None = None


def _cleanup():
    global _provider
    if _provider:
        _provider.cleanup()
        _provider = None


atexit.register(_cleanup)


def call_api(prompt, options=None, context=None):
    """Promptfoo entry point."""
    global _provider
    if _provider is None:
        _provider = JouleProvider()
    return _provider.call_api(prompt, options)


if __name__ == "__main__":
    import sys

    if len(sys.argv) > 1:
        result = call_api(sys.argv[1])
        print(json.dumps(result, indent=2))
