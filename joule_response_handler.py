"""
JouleResponseHandler — AI-Driven Interaction Cycle
----------------------------------------------------
The cycle for each prompt:

  1. reset_conversation()          ← click "Reset Conversation" / "New Chat"
                                      so every test starts from a clean state
  2. send_prompt()                 ← type + submit the prompt (Joule assumed open)
  3. wait_for_thinking_complete()  ← poll until Joule stops "thinking"
  4. wait_for_response_stable()    ← poll until response text stops changing
  5. screenshot (intermediate)     ← capture Joule's full response
  6. ai_analyze_response()         ← Claude looks at the screen:
                                      "What buttons are visible? Which one fulfils
                                       the user's request?"
  7. find_and_click()              ← locate the recommended button in the frame
                                      and click it (3-strategy escalation)
  8. wait_for_action_result()      ← wait for navigation / dialog to settle
  9. screenshot (final)            ← capture the outcome
 10. ai_validator.validate()       ← Claude evaluates the final state

Key design principles:
- Joule panel is opened ONCE by the caller; the handler keeps it open.
- Between tests the handler resets the conversation (not the whole panel).
- Button selection is done by Claude's vision, not word-overlap heuristics.
- Every wait is event-driven; sleep() is used only as a last-resort buffer.
"""

import re
import time
from datetime import datetime
from playwright.sync_api import TimeoutError as PlaywrightTimeout


# ---------------------------------------------------------------------------
# Timeouts
# ---------------------------------------------------------------------------
THINKING_TIMEOUT  = 45   # max wait for Joule to stop "thinking"  (seconds)
STABILITY_WINDOW  = 2.5  # response text must be unchanged for this long  (s)
STABILITY_TIMEOUT = 25   # absolute ceiling for stability wait  (s)
ACTION_TIMEOUT    = 20   # max wait after clicking an action button  (s)
RESET_TIMEOUT     = 8    # max wait for reset to take effect  (s)


# ---------------------------------------------------------------------------
# Selectors for Joule's "thinking" / loading state
# ---------------------------------------------------------------------------
_THINKING_SELECTORS = [
    ':text("Joule is thinking")',
    ':text("Thinking...")',
    ':text("Processing...")',
    ':text("Generating")',
    '[class*="thinking" i]',
    '[class*="generating" i]',
    '[class*="typing" i]',
    '[class*="loading" i][role="status"]',
    '[class*="spinner" i]:visible',
    '[class*="busy" i]:visible',
    '.sapUiLocalBusyIndicator',
    '[aria-label*="loading" i]:visible',
    '[aria-busy="true"]',
    '[class*="dots" i]:visible',
]

# Selectors for Joule's latest response bubble
_RESPONSE_TEXT_SELECTORS = [
    '[class*="message" i]:last-child',
    '[class*="assistant" i]:last-child',
    '[class*="response" i]:last-child',
    '[class*="chat-message" i]:last-child',
    '[role="log"] > *:last-child',
    '[aria-live] > *:last-child',
    '[class*="bubble" i]:last-child',
]

# Buttons that should NEVER be treated as "the action to perform"
_RESET_BUTTON_LABELS = {
    "reset conversation", "new chat", "start over", "clear conversation",
    "clear", "new conversation",
}

_CONTROL_LABELS = _RESET_BUTTON_LABELS | {
    "send", "submit", "close", "cancel", "back", "dismiss",
    "minimize", "maximize", "expand", "collapse",
    "copy", "like", "dislike", "feedback", "settings", "help",
    "more", "less", "refresh", "edit", "delete", "x", "×", "✕",
}


class JouleResponseHandler:
    """
    Wraps an already-initialised JouleAutomation + AIValidator pair.
    The caller is responsible for opening the browser and logging in.
    """

    def __init__(self, browser, ai_validator):
        self.browser      = browser
        self.ai_validator = ai_validator

    # -----------------------------------------------------------------------
    # 0. Check / open Joule panel
    # -----------------------------------------------------------------------

    def ensure_joule_open(self) -> bool:
        """
        Checks whether the Joule frame is reachable.
        Returns True if already open; tries to open it if not.
        """
        frame = self._get_frame_silent()
        if frame:
            return True
        # Not accessible — ask the browser object to open it
        print("   ℹ️  Joule frame not found, opening panel ...")
        return self.browser.open_joule_interface()

    def _get_frame_silent(self):
        """
        Returns the Joule frame without any console noise, or None if
        the panel is not yet open / not reachable.
        """
        try:
            return self.browser.get_joule_iframe()
        except Exception:
            return None

    # -----------------------------------------------------------------------
    # 1. Reset conversation (clean state before each test)
    # -----------------------------------------------------------------------

    def reset_conversation(self, frame) -> bool:
        """
        Clicks the "Reset Conversation" / "New Chat" button inside the Joule
        panel so every test starts with an empty, fresh conversation.

        Returns True if a reset button was found and clicked.
        """
        print("   🔄 Resetting Joule conversation ...")

        reset_labels = [
            "Reset Conversation", "New Chat", "Start Over",
            "Clear Conversation", "Clear",
        ]

        for label in reset_labels:
            for strategy in [
                lambda l: frame.get_by_role("button", name=l, exact=False),
                lambda l: frame.get_by_text(l, exact=False),
                lambda l: frame.locator(f':text("{l}")'),
            ]:
                try:
                    elem = strategy(label)
                    if elem.count() > 0 and elem.first.is_visible():
                        elem.first.click(timeout=5000)
                        print(f"   ✓ Reset via '{label}'")
                        time.sleep(RESET_TIMEOUT * 0.4)   # let the panel settle
                        return True
                except Exception:
                    continue

        print("   ⚠️  No reset button found — continuing with current state")
        return False

    # -----------------------------------------------------------------------
    # 2. Send prompt (assumes Joule is already open)
    # -----------------------------------------------------------------------

    def send_prompt(self, frame, prompt: str) -> bool:
        """
        Types `prompt` into the Joule input field and sends it.
        Does NOT call open_joule_interface() — Joule must already be open.
        """
        print(f"   ✉️  Sending: \"{prompt}\"")

        # --- locate input field ---
        input_selectors = [
            lambda: frame.get_by_role("textbox", name="Message Joule...", exact=False),
            lambda: frame.get_by_role("textbox", name="Message Joule", exact=False),
            lambda: frame.get_by_placeholder("Message Joule..."),
            lambda: frame.get_by_placeholder("Message Joule"),
            lambda: frame.get_by_role("textbox").first,
            lambda: frame.locator('input[type="text"], textarea').first,
        ]

        joule_input = None
        for get_input in input_selectors:
            try:
                elem = get_input()
                if elem and elem.count() > 0 and elem.first.is_visible():
                    joule_input = elem.first
                    break
            except Exception:
                continue

        if not joule_input:
            print("   ✗ Input field not found")
            return False

        try:
            joule_input.click()
            joule_input.fill(prompt)
        except Exception:
            joule_input.press("Control+a")
            joule_input.type(prompt)

        time.sleep(0.5)

        # --- send ---
        send_selectors = [
            lambda: frame.get_by_role("button", name="Send", exact=False),
            lambda: frame.get_by_role("button", name="Submit", exact=False),
            lambda: frame.locator('[aria-label*="Send" i]'),
            lambda: frame.locator('button[type="submit"]'),
        ]
        for get_btn in send_selectors:
            try:
                btn = get_btn()
                if btn and btn.count() > 0 and btn.first.is_visible():
                    btn.first.click()
                    print("   ✓ Prompt submitted")
                    return True
            except Exception:
                continue

        # fallback: Enter key
        joule_input.press("Enter")
        print("   ✓ Prompt submitted via Enter")
        return True

    # -----------------------------------------------------------------------
    # 3. Wait for Joule to stop "thinking"
    # -----------------------------------------------------------------------

    def wait_for_thinking_complete(self, frame, timeout: int = THINKING_TIMEOUT) -> bool:
        """
        Polls every 500 ms until all thinking indicators have disappeared for
        two consecutive checks (avoids transient false-negatives).
        """
        print(f"   ⏳ Waiting for Joule to finish thinking (max {timeout}s) ...")
        time.sleep(2)   # give the UI a moment to show its loading state

        start = time.time()
        clear_streak = 0

        while time.time() - start < timeout:
            thinking = any(
                self._selector_visible(frame, sel)
                for sel in _THINKING_SELECTORS
            )
            if thinking:
                clear_streak = 0
            else:
                clear_streak += 1
                if clear_streak >= 2:
                    elapsed = round(time.time() - start, 1)
                    print(f"   ✓ Joule finished in {elapsed}s")
                    return True
            time.sleep(0.5)

        print(f"   ⚠️  Thinking-timeout after {timeout}s")
        return False

    def _selector_visible(self, frame, selector: str) -> bool:
        try:
            elem = frame.locator(selector)
            return elem.count() > 0 and elem.first.is_visible()
        except Exception:
            return False

    # -----------------------------------------------------------------------
    # 4. Wait for response text to stabilise
    # -----------------------------------------------------------------------

    def wait_for_response_stable(self, frame) -> str:
        """
        Polls the response area until the text hasn't changed for
        STABILITY_WINDOW seconds, then returns the stable text.
        """
        print("   ⏳ Waiting for response to stabilise ...")
        last_text  = ""
        stable_at  = time.time()
        deadline   = time.time() + STABILITY_TIMEOUT

        while time.time() < deadline:
            current = self._latest_response_text(frame)
            if current != last_text:
                last_text = current
                stable_at = time.time()
            elif last_text and (time.time() - stable_at) >= STABILITY_WINDOW:
                print(f"   ✓ Stable: \"{last_text[:80].replace(chr(10), ' ')}...\"")
                return last_text
            time.sleep(0.35)

        print(f"   ⚠️  Stability timeout — using last captured text")
        return last_text

    def _latest_response_text(self, frame) -> str:
        for sel in _RESPONSE_TEXT_SELECTORS:
            try:
                elem = frame.locator(sel).last
                if elem.count() > 0:
                    text = elem.inner_text().strip()
                    if len(text) > 5:
                        return text
            except Exception:
                continue
        try:
            return frame.locator("body").inner_text()[:400].strip()
        except Exception:
            return ""

    # -----------------------------------------------------------------------
    # 5. AI analysis — "look at the screen and decide what to click"
    # -----------------------------------------------------------------------

    def ai_analyze_response(self, screenshot_path: str, prompt: str) -> dict:
        """
        Sends the intermediate screenshot to Claude and asks it to identify
        every visible Joule action button and pick the best one to click.

        Returns the dict from ai_validator.analyze_joule_response().
        """
        return self.ai_validator.analyze_joule_response(screenshot_path, prompt)

    # -----------------------------------------------------------------------
    # 6. Find and click a button by its exact label
    # -----------------------------------------------------------------------

    def find_and_click(self, frame, button_text: str) -> bool:
        """
        Locates `button_text` in the Joule frame and clicks it using three
        escalating strategies: standard click → force click → JS click.
        """
        print(f"   🖱️  Looking for button: \"{button_text}\"")

        finders = [
            lambda: frame.get_by_role("button", name=button_text, exact=False),
            lambda: frame.get_by_role("link",   name=button_text, exact=False),
            lambda: frame.get_by_text(button_text, exact=False),
            lambda: frame.locator(f':text("{button_text}")'),
            lambda: frame.locator(f'[aria-label*="{button_text}" i]'),
            lambda: frame.locator(f'[title*="{button_text}" i]'),
        ]

        for find in finders:
            try:
                elem = find()
                if not elem or elem.count() == 0:
                    continue
                target = elem.first
                if not target.is_visible():
                    continue

                # Strategy 1: normal click
                try:
                    target.scroll_into_view_if_needed()
                    target.click(timeout=5000)
                    print(f"   ✓ Clicked \"{button_text}\"")
                    return True
                except Exception:
                    pass

                # Strategy 2: force click
                try:
                    target.click(force=True, timeout=3000)
                    print(f"   ✓ Force-clicked \"{button_text}\"")
                    return True
                except Exception:
                    pass

                # Strategy 3: JS click
                try:
                    handle = target.element_handle()
                    if handle:
                        self.browser.page.evaluate("(el) => el.click()", handle)
                        print(f"   ✓ JS-clicked \"{button_text}\"")
                        return True
                except Exception:
                    pass

            except Exception:
                continue

        print(f"   ✗ Button \"{button_text}\" not found or not clickable")
        return False

    # -----------------------------------------------------------------------
    # 7. Wait for action result
    # -----------------------------------------------------------------------

    def wait_for_action_result(self) -> None:
        """
        After clicking an action button, waits for:
          - Network to go idle (navigation complete)
          - Any dialog / modal to appear and stabilise
        """
        print(f"   ⏳ Waiting for action result (max {ACTION_TIMEOUT}s) ...")
        time.sleep(1.5)

        try:
            self.browser.page.wait_for_load_state("networkidle",
                                                   timeout=ACTION_TIMEOUT * 1000)
            print("   ✓ Network idle")
        except PlaywrightTimeout:
            print("   ⚠️  Network still active — continuing")

        # Check for dialog
        try:
            dlg = self.browser.page.locator(
                '[role="dialog"], [role="alertdialog"], .sapMDialog, .sapMPopup'
            )
            if dlg.count() > 0 and dlg.first.is_visible():
                print("   ✓ Dialog detected")
                time.sleep(2)
                return
        except Exception:
            pass

        time.sleep(3)   # buffer for SPA re-renders

    # -----------------------------------------------------------------------
    # Full interaction cycle
    # -----------------------------------------------------------------------

    def execute(self, prompt: str, expected_navigation: str = "") -> dict:
        """
        Runs the complete AI-driven interaction cycle for one prompt.

        Returns a dict compatible with deepeval_joule_eval.build_test_cases().
        """
        result = {
            "prompt":              prompt,
            "expected_navigation": expected_navigation,
            "captured_at":         datetime.now().isoformat(),
            "joule_response_text": "",
            "detected_buttons":    [],
            "recommended_action":  None,
            "clicked_button":      None,
            "screenshot":          None,
            "page_url":            "",
            "page_title":          "",
            "validation": {
                "success":         False,
                "confidence":      0,
                "reasoning":       "Not yet evaluated",
                "issues":          [],
                "recommendations": [],
            },
        }

        try:
            # ── Step 1: Ensure Joule panel is open ───────────────────────────
            frame = self._get_frame_silent()
            if not frame:
                print("   ⚠️  Joule frame missing — opening panel")
                self.browser.open_joule_interface()
                frame = self._get_frame_silent()
                if not frame:
                    result["validation"]["issues"] = ["Could not open Joule panel"]
                    return result

            # ── Step 2: Reset conversation for a clean start ─────────────────
            self.reset_conversation(frame)
            # Refresh frame reference after reset (DOM may have reloaded)
            frame = self._get_frame_silent() or frame

            # ── Step 3: Send the prompt ───────────────────────────────────────
            if not self.send_prompt(frame, prompt):
                result["validation"]["issues"] = ["Failed to send prompt to Joule"]
                return result

            # ── Step 4: Wait for Joule to stop thinking ───────────────────────
            frame = self._get_frame_silent() or frame   # refresh after load
            self.wait_for_thinking_complete(frame)

            # ── Step 5: Wait for response to stabilise ────────────────────────
            response_text = self.wait_for_response_stable(frame)
            result["joule_response_text"] = response_text

            # ── Step 6: Take intermediate screenshot ─────────────────────────
            tag_i = re.sub(r"[^\w]", "_", prompt[:25]).lower()
            inter_path = self.browser.capture_screenshot(f"joule_response_{tag_i}.png")

            # ── Step 7: AI analyses the screen and decides the action ─────────
            analysis = self.ai_analyze_response(inter_path, prompt)
            result["detected_buttons"]   = analysis.get("visible_actions", [])
            result["recommended_action"] = analysis.get("recommended_action")

            if analysis.get("action_already_completed"):
                print("   ✓ Joule already completed the action — skipping click")

            elif analysis.get("action_required") and analysis.get("recommended_action"):
                rec = analysis["recommended_action"]
                self.browser.page.screenshot(path="screenshots/before_action_click.png")
                clicked = self.find_and_click(frame, rec)
                if clicked:
                    result["clicked_button"] = rec
                    # ── Step 8: Wait for the resulting action ─────────────────
                    self.wait_for_action_result()
                else:
                    result["validation"]["issues"].append(
                        f"Could not click recommended button: '{rec}'"
                    )
            else:
                print(f"   ℹ️  No action required: {analysis.get('action_reasoning', '')}")

            # ── Step 9: Capture FINAL screenshot ──────────────────────────────
            tag_f = re.sub(r"[^\w]", "_", prompt[:25]).lower()
            final_path = self.browser.capture_screenshot(f"eval_{tag_f}.png")
            result["screenshot"] = final_path

            page_info = self.browser.get_page_info()
            result["page_url"]   = page_info.get("url", "")
            result["page_title"] = page_info.get("title", "")

            # ── Step 10: AI evaluates the final state ─────────────────────────
            print("   🤖 AI evaluating final state ...")
            validation = self.ai_validator.validate_screenshot(
                final_path, prompt, page_info
            )
            result["validation"] = validation

            status = "PASS" if validation.get("success") else "FAIL"
            conf   = validation.get("confidence", 0)
            btn    = result["clicked_button"] or "none"
            print(f"   {status} | Confidence: {conf}% | Clicked: '{btn}'")

        except Exception as exc:
            import traceback
            print(f"   ✗ execute() error: {exc}")
            traceback.print_exc()
            result["validation"]["issues"].append(str(exc))
            result["validation"]["reasoning"] = f"Handler error: {exc}"

        return result
