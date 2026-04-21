# browser_automation.py
from playwright.sync_api import sync_playwright, TimeoutError as PlaywrightTimeout
from datetime import datetime
import os
import time
from config import Config

class JouleAutomation:
    def __init__(self):
        self.playwright = None
        self.browser = None
        self.context = None
        self.page = None
        self.joule_frame = None
        
    def initialize_browser(self, headless=False):
        """Initialize Playwright browser"""
        print("🌐 Initializing browser...")
        self.playwright = sync_playwright().start()

        # Launch browser with maximized window (using Chrome instead of Chromium)
        self.browser = self.playwright.chromium.launch(
            channel='chrome',  # Use installed Chrome browser
            headless=headless,
            args=[
                '--start-maximized',
                '--window-position=0,0',
                '--disable-gpu',
                '--no-sandbox',
                '--disable-dev-shm-usage',
                '--disable-web-security',
                '--allow-running-insecure-content',
            ]
        )

        # Create context with no_viewport to use full window size
        # This allows the browser to render at its natural maximized size
        self.context = self.browser.new_context(
            no_viewport=True,  # Use natural window size instead of fixed viewport
            user_agent='Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
            ignore_https_errors=True,
        )

        self.page = self.context.new_page()
        self.page.set_default_timeout(Config.PAGE_LOAD_TIMEOUT * 1000)

        print("✓ Browser initialized (using natural window size)")
        
    def login_to_hana_cloud(self):
        """Navigate to SAP HANA Cloud Central"""
        print("\n🔐 Navigating to SAP HANA Cloud Central...")
        try:
            # Navigate directly to the URL
            self.page.goto(Config.HANA_CLOUD_URL, wait_until='networkidle')
            print(f"   ✓ Navigated to: {Config.HANA_CLOUD_URL}")
            
            # Wait for page to fully load
            time.sleep(3)
            
            # Take screenshot for debugging
            os.makedirs(Config.SCREENSHOT_DIR, exist_ok=True)
            self.page.screenshot(path='screenshots/01_initial_page.png')
            print("   📸 Initial page screenshot saved")
            
            print("✓ Page loaded successfully")
            return True
            
        except Exception as e:
            print(f"✗ Navigation failed: {str(e)}")
            self.page.screenshot(path='screenshots/navigation_error.png')
            return False
    
    def open_joule_interface(self):
        """Click the Joule button to open Joule panel"""
        print("\n🤖 Opening Joule interface...")
        try:
            # First, check if Joule panel is already open
            try:
                existing_iframe = self.page.query_selector('iframe[title="Joule"]')
                if existing_iframe:
                    print("   ✓ Joule panel already open (iframe found)")
                    return True
            except:
                pass

            # PRIMARY METHOD: Click on "Search anything" bar to open dropdown with Joule option
            print("   🔍 Looking for Search bar to open Joule...")
            try:
                # Click on the search bar - it should show "Open Joule Copilot" option
                search_bar = self.page.locator('input[placeholder*="Search anything" i], input[placeholder*="Search" i]').first
                if search_bar.is_visible():
                    print("   ✓ Found Search bar, clicking...")
                    search_bar.click()
                    time.sleep(2)  # Wait for dropdown to appear

                    # Take screenshot of dropdown
                    self.page.screenshot(path='screenshots/search_dropdown.png')
                    print("   📸 Screenshot: search_dropdown.png")

                    # Now look for "Open Joule Copilot" in the dropdown
                    joule_option = self.page.get_by_text("Open Joule Copilot")
                    if joule_option.count() > 0:
                        print("   ✓ Found 'Open Joule Copilot', clicking...")
                        joule_option.first.click()
                        time.sleep(3)  # Wait for Joule panel to open

                        # Wait for panel to load
                        try:
                            self.page.wait_for_load_state('networkidle', timeout=10000)
                        except:
                            pass
                        time.sleep(3)

                        self.page.screenshot(path='screenshots/03_joule_opened.png')
                        print("   📸 Screenshot: 03_joule_opened.png")

                        if self._verify_joule_panel_open():
                            print("   ✓ Joule panel opened successfully!")
                            return True
                        else:
                            print("   ⚠️ Joule panel may not be fully open")
                            # Continue anyway - sometimes verification fails but panel is open
                            return True
                    else:
                        print("   ⚠️ 'Open Joule Copilot' not found in dropdown")
                        # Try clicking directly on "Joule" text
                        joule_text = self.page.get_by_text("Joule", exact=False)
                        if joule_text.count() > 0:
                            joule_text.first.click()
                            time.sleep(3)
                            return True
            except Exception as search_err:
                print(f"   ⚠️ Search bar method failed: {search_err}")

            # Also check for direct Joule input (not in iframe)
            try:
                direct_input = self.page.query_selector('[placeholder*="Message Joule" i], [aria-label*="Message Joule" i]')
                if direct_input:
                    print("   ✓ Joule panel already open (direct render)")
                    return True
            except:
                pass

            # Check for Joule chat panel (side panel)
            try:
                joule_panel = self.page.query_selector('[class*="joule" i], [class*="copilot" i], [class*="assistant" i]')
                if joule_panel:
                    # Verify it has input
                    panel_input = self.page.query_selector('textarea, input[type="text"]:not([type="search"])')
                    if panel_input:
                        print("   ✓ Joule panel already open (panel found)")
                        return True
            except:
                pass

            # Strategy 1: Click on search bar to open dropdown, then click "Open Joule Copilot"
            try:
                # Multiple search bar selectors
                search_selectors = [
                    '[placeholder*="Try quick actions" i]',
                    '[placeholder*="Search anything" i]',
                    '[placeholder*="Search" i]',
                    'input[type="search"]',
                    '.sapUiShellSearchField input',
                ]

                search_bar = None
                for selector in search_selectors:
                    try:
                        search_bar = self.page.locator(selector)
                        if search_bar.count() > 0:
                            print(f"   🔍 Found search bar with selector: {selector}")
                            break
                        search_bar = None
                    except:
                        continue

                if search_bar and search_bar.count() > 0:
                    print("   🔍 Clicking search bar to open dropdown...")
                    search_bar.first.click(timeout=10000)
                    time.sleep(2)

                    # Take screenshot of dropdown
                    self.page.screenshot(path='screenshots/03_search_dropdown.png')
                    print("   📸 Screenshot saved: screenshots/03_search_dropdown.png")

                    # Look for "Open Joule Copilot" option in the dropdown with multiple strategies
                    joule_copilot = None
                    joule_selectors = [
                        self.page.get_by_text("Open Joule Copilot", exact=False),
                        self.page.get_by_text("Joule Copilot", exact=False),
                        self.page.locator('text="Open Joule Copilot"'),
                        self.page.locator('[class*="Open"] >> text=Joule'),
                        self.page.locator('span:has-text("Joule Copilot")'),
                        self.page.locator('div:has-text("Open Joule Copilot")').first,
                    ]

                    for selector in joule_selectors:
                        try:
                            if selector.count() > 0:
                                joule_copilot = selector
                                print(f"   ✓ Found 'Open Joule Copilot' option")
                                break
                        except:
                            continue

                    if joule_copilot and joule_copilot.count() > 0:
                        # Click with retry logic
                        for attempt in range(3):
                            try:
                                print(f"   🖱️ Clicking 'Open Joule Copilot' (attempt {attempt + 1})...")
                                joule_copilot.first.click(timeout=5000)
                                print("   ✓ Clicked 'Open Joule Copilot'")
                                break
                            except Exception as click_err:
                                print(f"   ⚠️ Click attempt {attempt + 1} failed: {click_err}")
                                if attempt < 2:
                                    time.sleep(1)
                                    # Try force click
                                    try:
                                        joule_copilot.first.click(force=True, timeout=5000)
                                        print("   ✓ Force clicked 'Open Joule Copilot'")
                                        break
                                    except:
                                        pass

                        # Wait for Joule panel to load
                        print("   ⏳ Waiting for Joule panel to load...")
                        time.sleep(3)

                        # Take screenshot after clicking
                        self.page.screenshot(path='screenshots/03_joule_opened.png')
                        print("   📸 Screenshot saved: screenshots/03_joule_opened.png")

                        # Wait for network idle
                        try:
                            self.page.wait_for_load_state('networkidle', timeout=15000)
                        except:
                            pass

                        # Additional wait for panel to render
                        time.sleep(5)

                        # Verify Joule panel opened
                        if self._verify_joule_panel_open():
                            print("   ✓ Joule panel verified open")
                            return True
                        else:
                            print("   ⚠️ Joule panel not detected after click, continuing...")
                    else:
                        print("   ⚠️ 'Open Joule Copilot' option not found in dropdown")
            except Exception as e:
                print(f"   ⚠️ Search bar strategy failed: {e}")

            # Strategy 2: Direct Joule button (if exists)
            joule_button = None
            
            # Try by role and name
            try:
                joule_button = self.page.get_by_role("button", name="Joule")
                if joule_button.count() > 0:
                    print("   ✓ Found Joule button by role")
            except:
                pass

            # Try by aria-label
            if not joule_button or joule_button.count() == 0:
                try:
                    joule_button = self.page.locator('button[aria-label*="Joule" i]')
                    if joule_button.count() > 0:
                        print("   ✓ Found Joule button by aria-label")
                except:
                    pass

            # Try by title attribute
            if not joule_button or joule_button.count() == 0:
                try:
                    joule_button = self.page.locator('button[title*="Joule" i]')
                    if joule_button.count() > 0:
                        print("   ✓ Found Joule button by title")
                except:
                    pass

            # Try Joule icon/copilot button in header
            if not joule_button or joule_button.count() == 0:
                try:
                    # Look for Joule copilot icon in the shell header
                    joule_button = self.page.locator('[class*="copilot" i], [class*="joule" i]').first
                    if joule_button:
                        print("   ✓ Found Joule by class name")
                except:
                    pass

            # Try clicking the Joule button with multiple strategies
            clicked_successfully = False

            if joule_button:
                # Strategy A: Normal click
                try:
                    joule_button.first.click(timeout=5000)
                    print("   ✓ Clicked Joule button (normal)")
                    clicked_successfully = True
                except Exception as e:
                    print(f"   ⚠️ Normal click failed: {e}")

                # Strategy B: Force click
                if not clicked_successfully:
                    try:
                        joule_button.first.click(force=True, timeout=5000)
                        print("   ✓ Clicked Joule button (force)")
                        clicked_successfully = True
                    except Exception as e:
                        print(f"   ⚠️ Force click failed: {e}")

                # Strategy C: Scroll into view and click
                if not clicked_successfully:
                    try:
                        joule_button.first.scroll_into_view_if_needed()
                        time.sleep(0.5)
                        joule_button.first.click(timeout=5000)
                        print("   ✓ Clicked Joule button (after scroll)")
                        clicked_successfully = True
                    except Exception as e:
                        print(f"   ⚠️ Scroll-click failed: {e}")

            # Strategy D: JavaScript click on any Joule/copilot element
            if not clicked_successfully:
                print("   🔧 Trying JavaScript click...")
                try:
                    js_result = self.page.evaluate("""
                        () => {
                            // Try clicking elements with joule/copilot in class or id
                            const selectors = [
                                '[class*="joule" i]',
                                '[class*="copilot" i]',
                                '[id*="joule" i]',
                                '[id*="copilot" i]',
                                '[aria-label*="joule" i]',
                                '[aria-label*="copilot" i]',
                                'button[class*="assistant" i]',
                            ];

                            for (const selector of selectors) {
                                const elements = document.querySelectorAll(selector);
                                for (const el of elements) {
                                    // Check if element is visible and clickable
                                    const rect = el.getBoundingClientRect();
                                    if (rect.width > 0 && rect.height > 0) {
                                        console.log('Found clickable element:', selector, el);
                                        el.scrollIntoView({block: 'center'});
                                        el.click();
                                        return {success: true, selector: selector};
                                    }
                                }
                            }

                            // Also try clicking on search bar and looking for Joule option
                            const searchBar = document.querySelector('input[type="search"], [placeholder*="Search" i], [placeholder*="quick" i]');
                            if (searchBar) {
                                searchBar.click();
                                return {success: true, action: 'clicked_search'};
                            }

                            return {success: false};
                        }
                    """)

                    if js_result and js_result.get('success'):
                        print(f"   ✓ JavaScript click successful: {js_result}")
                        clicked_successfully = True

                        # If we clicked search, wait and look for Joule option
                        if js_result.get('action') == 'clicked_search':
                            time.sleep(2)
                            # Try to click "Open Joule Copilot" from dropdown
                            try:
                                joule_opt = self.page.get_by_text("Open Joule Copilot")
                                if joule_opt.count() > 0:
                                    joule_opt.first.click()
                                    print("   ✓ Clicked 'Open Joule Copilot' from dropdown")
                            except:
                                pass
                    else:
                        print("   ⚠️ JavaScript click found no clickable elements")
                except Exception as e:
                    print(f"   ⚠️ JavaScript click failed: {e}")

            if clicked_successfully:

                # Wait for Joule panel to load with retry
                print("   ⏳ Waiting for Joule panel to load...")

                # Try network idle first
                try:
                    self.page.wait_for_load_state('networkidle', timeout=10000)
                except:
                    pass

                # Use the wait method with retries
                if self._wait_for_joule_panel(timeout=20):
                    self.page.screenshot(path='screenshots/03_joule_opened.png')
                    print("   📸 Screenshot saved: screenshots/03_joule_opened.png")
                    print("   ✓ Joule panel loaded successfully")
                    return True
                else:
                    # Even if verification failed, take screenshot and continue
                    self.page.screenshot(path='screenshots/03_joule_opened.png')
                    print("   📸 Screenshot saved: screenshots/03_joule_opened.png")
                    print("   ⚠️ Joule panel verification failed, but continuing...")
                    return True  # Still return True to attempt sending prompt
            
            # Strategy 3: Type in search bar to find Joule
            try:
                search_input = self.page.locator('input[placeholder*="Search" i]')
                if search_input.count() > 0:
                    print("   🔍 Typing 'Joule' in search bar...")
                    search_input.first.click()
                    time.sleep(1)
                    search_input.first.fill("Joule")
                    time.sleep(2)

                    # Click on Joule option
                    joule_option = self.page.get_by_text("Joule Copilot", exact=False).or_(
                        self.page.get_by_text("Open Joule", exact=False)
                    )
                    if joule_option.count() > 0:
                        joule_option.first.click()
                        print("   ✓ Clicked Joule from search results")
                        time.sleep(5)
                        self.page.screenshot(path='screenshots/03_joule_opened.png')
                        return True
            except Exception as e:
                print(f"   ⚠️ Search typing strategy failed: {e}")
            
            print("   ⚠️ Could not open Joule interface")
            self.page.screenshot(path='screenshots/02_no_joule_button.png')
            return False
            
        except Exception as e:
            print(f"   ✗ Failed to open Joule: {str(e)}")
            self.page.screenshot(path='screenshots/joule_open_error.png')
            import traceback
            traceback.print_exc()
            return False
    
    def _verify_joule_panel_open(self):
        """Verify that the Joule panel is actually open and ready"""
        try:
            # Check for Joule iframe
            iframe = self.page.query_selector('iframe[title="Joule"], iframe[src*="joule" i]')
            if iframe:
                print("   ✓ Found Joule iframe")
                return True

            # Check for direct Joule input on page - multiple selectors
            direct_input_selectors = [
                '[placeholder*="Message Joule" i]',
                '[aria-label*="Message Joule" i]',
                '[placeholder*="Ask Joule" i]',
                'textarea',
                'input[type="text"]:not([type="search"]):not([placeholder*="Search" i])',
            ]

            for selector in direct_input_selectors:
                try:
                    direct_input = self.page.query_selector(selector)
                    if direct_input and direct_input.is_visible():
                        print(f"   ✓ Found Joule input with: {selector}")
                        return True
                except:
                    continue

            # Check for Joule panel container
            panel_selectors = [
                '[class*="joule" i]',
                '[class*="copilot" i]',
                '[class*="assistant-panel" i]',
                '[class*="chat-panel" i]',
                'aside[class*="panel" i]',
                'div[role="complementary"]',
            ]
            for selector in panel_selectors:
                try:
                    panel = self.page.query_selector(selector)
                    if panel and panel.is_visible():
                        # Check if panel has input field
                        panel_input = self.page.query_selector(f'{selector} textarea, {selector} input[type="text"]')
                        if panel_input:
                            print(f"   ✓ Found Joule panel with: {selector}")
                            return True
                except:
                    continue

            return False
        except:
            return False

    def _wait_for_joule_panel(self, timeout=15):
        """Wait for Joule panel to be ready with retries"""
        print("   ⏳ Waiting for Joule panel to be ready...")
        start_time = time.time()

        while time.time() - start_time < timeout:
            if self._verify_joule_panel_open():
                return True
            time.sleep(1)

        print(f"   ⚠️ Joule panel not ready after {timeout}s")
        return False

    def get_joule_iframe(self):
        """Get the Joule iframe element with multiple selector strategies"""
        print("\n🔍 Locating Joule iframe or panel...")

        # List of iframe selectors to try
        iframe_selectors = [
            'iframe[title="Joule"]',
            'iframe[name*="joule" i]',
            'iframe[src*="joule" i]',
            'iframe[id*="joule" i]',
            'iframe[class*="joule" i]',
            'div[class*="joule" i] iframe',
            'div[id*="joule" i] iframe',
            # SAP Fiori specific selectors
            'iframe[title*="AI" i]',
            'iframe[title*="Assistant" i]',
            '.sapUiJoule iframe',
            'section[class*="joule" i] iframe',
            # Generic iframe in side panel
            'aside iframe',
            'div[role="complementary"] iframe',
            'div[role="dialog"] iframe',
        ]

        # Try each selector
        for selector in iframe_selectors:
            try:
                print(f"   Trying selector: {selector}")
                iframe_element = self.page.query_selector(selector)

                if iframe_element:
                    print(f"   ✓ Found iframe with selector: {selector}")
                    self.joule_frame = iframe_element.content_frame()

                    if self.joule_frame:
                        print("   ✓ Joule iframe located successfully")
                        return self.joule_frame
                    else:
                        print("   ⚠️ Found iframe but could not access content")

            except Exception as e:
                continue

        # If no iframe found, try waiting for any iframe to appear
        print("   ⏳ Waiting for iframe to load...")
        try:
            # Wait a bit more for dynamic content
            time.sleep(3)
            
            # Try to find all iframes and check them
            all_iframes = self.page.query_selector_all('iframe')
            print(f"   Found {len(all_iframes)} iframe(s) on page")
            
            for i, iframe in enumerate(all_iframes):
                try:
                    # Get iframe attributes for debugging
                    title = iframe.get_attribute('title') or ''
                    name = iframe.get_attribute('name') or ''
                    src = iframe.get_attribute('src') or ''
                    iframe_id = iframe.get_attribute('id') or ''

                    print(f"   Iframe {i+1}: title='{title}', name='{name}', id='{iframe_id}', src='{src[:50]}...'")

                    frame = iframe.content_frame()
                    if frame:
                        # Check if this frame has Joule-related content
                        try:
                            # Look for Joule input or buttons
                            joule_input = frame.query_selector('[placeholder*="Message" i], [placeholder*="Joule" i], [aria-label*="Message" i]')
                            if joule_input:
                                print(f"   ✓ Found Joule input in iframe {i+1}")
                                self.joule_frame = frame
                                return self.joule_frame
                        except:
                            pass
                except Exception as e:
                    print(f"   ⚠️ Error checking iframe {i+1}: {e}")
                    continue

        except Exception as e:
            print(f"   ⚠️ Error during iframe search: {e}")

        # Final fallback: Check if Joule is rendered directly (not in iframe)
        print("   🔍 Checking if Joule is rendered directly (no iframe)...")
        try:
            # Multiple selectors for direct Joule input
            direct_input_selectors = [
                '[placeholder*="Message Joule" i]',
                '[aria-label*="Message Joule" i]',
                '[placeholder*="Ask Joule" i]',
                # Look for input near send button icon
                'input[type="text"]',
                'textarea',
                # Joule panel specific selectors
                '[class*="joule" i] input',
                '[class*="joule" i] textarea',
                '[class*="copilot" i] input',
                '[class*="copilot" i] textarea',
            ]

            for selector in direct_input_selectors:
                try:
                    direct_input = self.page.query_selector(selector)
                    if direct_input:
                        # Verify it's visible
                        if direct_input.is_visible():
                            print(f"   ✓ Found Joule rendered directly with selector: {selector}")
                            # Return the main page as the "frame" context
                            self.joule_frame = self.page
                            return self.joule_frame
                except:
                    continue

            # Also check by looking for Joule panel header
            joule_header = self.page.query_selector('header:has-text("Joule"), div:has-text("Joule"):first-child')
            if joule_header:
                print("   ✓ Found Joule panel header, using main page")
                self.joule_frame = self.page
                return self.joule_frame

        except Exception as e:
            print(f"   ⚠️ Error checking direct render: {e}")

        print("   ✗ Could not locate Joule iframe or direct content")
        return None
    
    def send_joule_prompt(self, user_prompt):
        """Send prompt to Joule inside iframe"""
        print(f"\n💬 Sending prompt to Joule: '{user_prompt}'")
        try:
            # Open Joule if not already open
            if not self.open_joule_interface():
                return False
            
            # Get Joule iframe
            frame = self.get_joule_iframe()
            if not frame:
                return False
            
            # Locate the input textbox with multiple strategies
            print("   🔍 Locating message input...")
            joule_input = None
            
            # List of input selectors to try
            input_selectors = [
                ('role', 'textbox', 'Message Joule...'),
                ('role', 'textbox', 'Message Joule'),
                ('placeholder', 'Message Joule...'),
                ('placeholder', 'Message Joule'),
                ('placeholder', 'Message'),
                ('aria-label', 'Message Joule...'),
                ('aria-label', 'Message Joule'),
                ('aria-label', 'Message'),
                ('role', 'textbox', None),  # Any textbox
            ]

            for selector_type, *args in input_selectors:
                try:
                    if selector_type == 'role':
                        role, name = args
                        if name:
                            joule_input = frame.get_by_role(role, name=name)
                        else:
                            joule_input = frame.get_by_role(role).first
                    elif selector_type == 'placeholder':
                        joule_input = frame.get_by_placeholder(args[0])
                    elif selector_type == 'aria-label':
                        joule_input = frame.locator(f'[aria-label*="{args[0]}" i]')

                    if joule_input and joule_input.count() > 0:
                        print(f"   ✓ Found input with {selector_type}: {args}")
                        break
                    else:
                        joule_input = None
                except Exception:
                    joule_input = None
                    continue

            # Try CSS selectors as fallback
            if not joule_input:
                css_selectors = [
                    'input[type="text"]',
                    'textarea',
                    '[contenteditable="true"]',
                    'input:not([type="hidden"])',
                ]
                for css in css_selectors:
                    try:
                        joule_input = frame.locator(css).first
                        if joule_input and joule_input.count() > 0:
                            print(f"   ✓ Found input with CSS: {css}")
                            break
                        else:
                            joule_input = None
                    except:
                        continue

            if not joule_input:
                print("   ✗ Joule input textbox not found")
                self.page.screenshot(path='screenshots/04_no_input.png')
                return False
            
            # Click to focus
            joule_input.first.click()
            print("   ✓ Input field focused")
            time.sleep(0.5)
            
            # Clear any existing text and type the prompt
            try:
                joule_input.first.fill('')
                joule_input.first.fill(user_prompt)
            except:
                # Fallback: use keyboard
                joule_input.first.press('Control+a')
                joule_input.first.type(user_prompt)
            
            print(f"   ✓ Typed: '{user_prompt}'")
            
            # Take screenshot before sending
            self.page.screenshot(path='screenshots/05_prompt_entered.png')
            
            # Wait a moment
            time.sleep(1)
            
            # Click Send button with multiple strategies
            print("   🔘 Clicking Send button...")
            send_clicked = False
            
            send_selectors = [
                ('role', 'button', 'Send'),
                ('role', 'button', 'Submit'),
                ('aria-label', 'Send'),
                ('aria-label', 'Submit'),
                ('title', 'Send'),
                ('css', 'button[type="submit"]'),
                ('css', 'button:has-text("Send")'),
            ]

            for selector_type, *args in send_selectors:
                try:
                    send_button = None
                    if selector_type == 'role':
                        send_button = frame.get_by_role(args[0], name=args[1])
                    elif selector_type == 'aria-label':
                        send_button = frame.locator(f'[aria-label*="{args[0]}" i]')
                    elif selector_type == 'title':
                        send_button = frame.locator(f'[title*="{args[0]}" i]')
                    elif selector_type == 'css':
                        send_button = frame.locator(args[0])

                    if send_button and send_button.count() > 0:
                        send_button.first.click()
                        send_clicked = True
                        print(f"   ✓ Send button clicked ({selector_type}: {args})")
                        break
                except:
                    continue

            if not send_clicked:
                print("   ⚠️  Send button not found, trying Enter key...")
                joule_input.first.press("Enter")
                print("   ✓ Enter key pressed")
            
            # Wait for Joule to process and respond
            print("   ⏳ Waiting for Joule to respond...")
            time.sleep(5)
            
            # Take screenshot of Joule's response
            self.page.screenshot(path='screenshots/06_joule_response.png')
            print("   📸 Joule response captured")
            
            # Wait for navigation to complete (INCREASED WAIT TIME)
            print("   ⏳ Waiting for page navigation to complete...")
            time.sleep(5)  # Initial wait for navigation to start

            # Try to detect if page is loading
            try:
                # Wait for network to be idle (page fully loaded)
                self.page.wait_for_load_state('networkidle', timeout=Config.NAVIGATION_TIMEOUT * 1000)
                print("   ✓ Page load completed (networkidle)")
            except PlaywrightTimeout:
                print("   ⚠️  Network still active, continuing...")
            
            # Additional wait for dynamic content to render (INCREASED)
            print("   ⏳ Waiting for dynamic content to load...")
            time.sleep(8)  # Increased from 3 to 8 seconds
            
            # Take final screenshot after navigation
            self.page.screenshot(path='screenshots/07_after_navigation.png')
            
            print("✓ Joule prompt processing completed")
            return True
            
        except Exception as e:
            print(f"✗ Failed to send Joule prompt: {str(e)}")
            self.page.screenshot(path='screenshots/joule_prompt_error.png')
            import traceback
            traceback.print_exc()
            return False
    
    def handle_joule_confirmation(self, confirmation_text="yes"):
        """Handle Joule confirmation if needed"""
        print(f"\n✅ Sending confirmation: '{confirmation_text}'")
        try:
            # Get Joule iframe again
            frame = self.get_joule_iframe()
            if not frame:
                return False
            
            # Find input and send confirmation
            joule_input = frame.get_by_role("textbox", name="Message Joule...")
            
            if joule_input:
                joule_input.click()
                time.sleep(0.5)
                joule_input.fill(confirmation_text)
                
                # Click send or press Enter
                send_button = frame.get_by_role("button", name="Send")
                if send_button:
                    send_button.click()
                else:
                    joule_input.press("Enter")
                
                print(f"   ✓ Confirmation '{confirmation_text}' sent")
                
                # Wait for navigation after confirmation (INCREASED WAIT)
                print("   ⏳ Waiting for confirmation to process...")
                time.sleep(5)

                # Wait for page to load
                try:
                    self.page.wait_for_load_state('networkidle', timeout=30000)
                    print("   ✓ Page loaded after confirmation")
                except PlaywrightTimeout:
                    print("   ⚠️  Page still loading...")

                # Additional wait for dynamic content (INCREASED)
                time.sleep(8)

                # Take screenshot
                self.page.screenshot(path='screenshots/08_after_confirmation.png')
                return True
            
            return False
            
        except Exception as e:
            print(f"   ✗ Failed to send confirmation: {str(e)}")
            return False
    
    def capture_screenshot(self, filename=None):
        """Capture screenshot of current page"""
        try:
            if not filename:
                timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
                filename = f"validation_{timestamp}.png"
            
            os.makedirs(Config.SCREENSHOT_DIR, exist_ok=True)
            filepath = os.path.join(Config.SCREENSHOT_DIR, filename)
            
            # Full page screenshot
            self.page.screenshot(path=filepath, full_page=True)
            
            print(f"📸 Screenshot saved: {filepath}")
            return filepath
            
        except Exception as e:
            print(f"✗ Screenshot failed: {str(e)}")
            return None
    
    def get_page_info(self):
        """Get current page information"""
        return {
            'url': self.page.url,
            'title': self.page.title(),
            'timestamp': datetime.now().isoformat()
        }
    
    def close_browser(self):
        """Cleanup browser resources"""
        try:
            if self.context:
                try:
                    self.context.close()
                except:
                    pass
            if self.browser:
                try:
                    self.browser.close()
                except:
                    pass
            if self.playwright:
                try:
                    self.playwright.stop()
                except:
                    pass
            print("🔒 Browser closed")
        except Exception as e:
            print(f"⚠️ Browser cleanup warning: {e}")
