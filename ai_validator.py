# ai_validator.py
import requests
import base64
import json
from config import Config

class AIValidator:
    def __init__(self):
        self.access_token = None
        self.token_expiry = None
        
    def get_access_token(self):
        """Get OAuth token from SAP AI Core"""
        print("\n🔑 Obtaining SAP AI Core access token...")
        try:
            payload = {
                'grant_type': 'client_credentials'
            }
            
            # Basic auth with client credentials
            auth = (Config.AI_CORE_CLIENT_ID, Config.AI_CORE_CLIENT_SECRET)
            
            print(f"   Auth URL: {Config.AI_CORE_AUTH_URL}")
            
            response = requests.post(
                Config.AI_CORE_AUTH_URL,
                data=payload,
                auth=auth,
                headers={'Content-Type': 'application/x-www-form-urlencoded'},
                timeout=30
            )
            
            if response.status_code != 200:
                print(f"   ✗ Token request failed: {response.status_code}")
                print(f"   Response: {response.text}")
                return False
            
            token_data = response.json()
            self.access_token = token_data.get('access_token')
            
            if not self.access_token:
                print("   ✗ No access token in response")
                print(f"   Response: {token_data}")
                return False
            
            print(f"   ✓ Access token obtained successfully")
            return True
            
        except Exception as e:
            print(f"✗ Token generation failed: {str(e)}")
            import traceback
            traceback.print_exc()
            return False
    
    def encode_image(self, image_path):
        """Encode image to base64"""
        with open(image_path, "rb") as image_file:
            encoded = base64.b64encode(image_file.read()).decode('utf-8')
        return encoded
    
    def validate_screenshot(self, screenshot_path, user_prompt, page_info):
        """Validate screenshot using SAP AI Core with Claude"""
        print("\n🤖 Running AI validation with Claude 4.5 Sonnet...")
        
        try:
            # Ensure we have a valid token
            if not self.access_token:
                if not self.get_access_token():
                    raise Exception("Failed to obtain access token")
            
            # Encode screenshot
            print("   📸 Encoding screenshot...")
            image_base64 = self.encode_image(screenshot_path)
            
            # Create validation prompt optimized for Claude
            validation_prompt = f"""You are validating whether SAP HANA Cloud Central's Joule AI assistant successfully handled a user request.

**User's Request to Joule:**
"{user_prompt}"

**Current Page State:**
- URL: {page_info['url']}
- Page Title: {page_info['title']}
- Timestamp: {page_info['timestamp']}

**Your Task:**
Carefully analyze the provided screenshot and determine if Joule successfully completed the user's request.

**Evaluation Criteria:**
1. Did Joule navigate to the correct page or section?
2. Are the expected UI elements visible that match the user's intent?
3. Is there any error message or failure indicator visible?
4. Does the page content align with what the user requested?

**Response Format:**
Provide your assessment as a JSON object (and ONLY JSON, no other text):

{{
    "success": true or false,
    "confidence": 0-100,
    "reasoning": "Brief explanation of your assessment",
    "issues": ["list any problems found"],
    "recommendations": ["suggest improvements if any"]
}}

Be precise and objective. If unsure, reduce confidence score accordingly."""

            # SAP AI Core uses /invoke endpoint for Claude models
            inference_url = f"{Config.AI_CORE_BASE_URL}/v2/inference/deployments/{Config.AI_CORE_DEPLOYMENT_ID}/invoke"
            
            headers = {
                'Authorization': f'Bearer {self.access_token}',
                'AI-Resource-Group': Config.AI_CORE_RESOURCE_GROUP,
                'Content-Type': 'application/json'
            }
            
            # Anthropic Claude format with vision (used by SAP AI Core /invoke endpoint)
            payload = {
                "anthropic_version": "bedrock-2023-05-31",
                "max_tokens": 2000,
                "messages": [
                    {
                        "role": "user",
                        "content": [
                            {
                                "type": "image",
                                "source": {
                                    "type": "base64",
                                    "media_type": "image/png",
                                    "data": image_base64
                                }
                            },
                            {
                                "type": "text",
                                "text": validation_prompt
                            }
                        ]
                    }
                ]
            }
            
            print(f"   📡 Calling Claude deployment: {Config.AI_CORE_DEPLOYMENT_ID}")
            print(f"   🌐 Endpoint: {inference_url}")
            
            response = requests.post(
                inference_url,
                headers=headers,
                json=payload,
                timeout=120
            )
            
            if response.status_code != 200:
                print(f"   ✗ AI Core request failed: {response.status_code}")
                print(f"   Response: {response.text}")
                raise Exception(f"AI Core API error: {response.status_code} - {response.text}")
            
            # Parse Claude response (native Anthropic format from /invoke endpoint)
            ai_response = response.json()
            print(f"   ✓ Claude response received")
            
            # Extract content from Claude's native response format
            if 'content' in ai_response and len(ai_response['content']) > 0:
                # Native Claude format: {"content": [{"type": "text", "text": "..."}]}
                content = ai_response['content'][0].get('text', '')
            elif 'choices' in ai_response and len(ai_response['choices']) > 0:
                # OpenAI-compatible format fallback
                content = ai_response['choices'][0]['message']['content']
            elif 'completion' in ai_response:
                # Legacy completion format
                content = ai_response['completion']
            else:
                raise Exception(f"Unexpected response format: {ai_response}")
            
            print(f"   📄 Claude's response preview: {content[:200]}...")
            
            # Parse JSON from Claude's response
            try:
                # Try to find JSON in the content
                json_start = content.find('{')
                json_end = content.rfind('}') + 1
                
                if json_start >= 0 and json_end > json_start:
                    json_str = content[json_start:json_end]
                    validation_result = json.loads(json_str)
                    print("   ✓ Successfully parsed JSON response")
                else:
                    raise ValueError("No JSON found in response")
                    
            except (json.JSONDecodeError, ValueError) as e:
                print(f"   ⚠️  JSON parse error: {e}")
                print(f"   Creating structured response from text...")
                
                # Fallback: analyze text for success indicators
                text_lower = content.lower()
                is_success = not any(word in text_lower for word in ['error', 'failed', 'fail', 'incorrect', 'wrong'])
                
                validation_result = {
                    "success": is_success,
                    "confidence": 50,
                    "reasoning": content[:500],
                    "issues": ["Could not parse structured JSON from Claude response"],
                    "recommendations": ["Check Claude's response format"]
                }
            
            # Ensure all required fields exist
            validation_result.setdefault('success', False)
            validation_result.setdefault('confidence', 0)
            validation_result.setdefault('reasoning', 'No reasoning provided')
            validation_result.setdefault('issues', [])
            validation_result.setdefault('recommendations', [])
            
            print("   ✓ Validation completed")
            return validation_result
            
        except Exception as e:
            print(f"✗ AI validation error: {str(e)}")
            import traceback
            traceback.print_exc()

            return {
                "success": False,
                "confidence": 0,
                "reasoning": f"Validation failed with error: {str(e)}",
                "issues": [str(e)],
                "recommendations": [
                    "Check AI Core deployment status",
                    "Verify Claude deployment is running",
                    "Check network connectivity",
                    "Verify credentials are correct"
                ]
            }

    # ------------------------------------------------------------------
    # Shared low-level Claude API call
    # ------------------------------------------------------------------

    def _call_claude(self, image_base64: str, prompt_text: str) -> str:
        """
        Sends a screenshot (base64) + text prompt to Claude via SAP AI Core.
        Returns the raw text content from Claude's response.
        Raises an exception on API failure.
        """
        if not self.access_token:
            if not self.get_access_token():
                raise Exception("Failed to obtain SAP AI Core access token")

        inference_url = (
            f"{Config.AI_CORE_BASE_URL}/v2/inference/deployments"
            f"/{Config.AI_CORE_DEPLOYMENT_ID}/invoke"
        )
        headers = {
            "Authorization": f"Bearer {self.access_token}",
            "AI-Resource-Group": Config.AI_CORE_RESOURCE_GROUP,
            "Content-Type": "application/json",
        }
        payload = {
            "anthropic_version": "bedrock-2023-05-31",
            "max_tokens": 2000,
            "messages": [
                {
                    "role": "user",
                    "content": [
                        {
                            "type": "image",
                            "source": {
                                "type": "base64",
                                "media_type": "image/png",
                                "data": image_base64,
                            },
                        },
                        {"type": "text", "text": prompt_text},
                    ],
                }
            ],
        }

        response = requests.post(inference_url, headers=headers, json=payload, timeout=120)

        if response.status_code != 200:
            raise Exception(f"AI Core API error: {response.status_code} - {response.text}")

        ai_resp = response.json()
        if "content" in ai_resp and ai_resp["content"]:
            return ai_resp["content"][0].get("text", "")
        elif "choices" in ai_resp and ai_resp["choices"]:
            return ai_resp["choices"][0]["message"]["content"]
        elif "completion" in ai_resp:
            return ai_resp["completion"]
        raise Exception(f"Unexpected Claude response format: {ai_resp}")

    def _parse_json_from_text(self, text: str) -> dict:
        """Extracts the first JSON object found in `text`."""
        start = text.find("{")
        end = text.rfind("}") + 1
        if start >= 0 and end > start:
            return json.loads(text[start:end])
        raise ValueError("No JSON object found in Claude response")

    # ------------------------------------------------------------------
    # New: AI-based action analysis
    # ------------------------------------------------------------------

    def analyze_joule_response(self, screenshot_path: str, user_prompt: str) -> dict:
        """
        Takes a screenshot of the Joule panel AFTER it has responded and asks
        Claude to identify every visible button and recommend which one to click
        to best fulfill the user's original request.

        Returns:
        {
          "joule_response_summary": str,
          "visible_actions":        [str, ...],   # every button text seen
          "recommended_action":     str | None,   # exact text to click (or null)
          "action_reasoning":       str,
          "action_required":        bool,
          "action_already_completed": bool
        }
        """
        print("\n   🧠 AI analysing Joule response to decide next action ...")

        try:
            image_base64 = self.encode_image(screenshot_path)

            analysis_prompt = f"""You are an automation agent controlling SAP HANA Cloud Central.

The user sent this prompt to Joule AI: "{user_prompt}"

Look at the screenshot carefully — specifically at the JOULE PANEL on the RIGHT side of the screen.

Your job:
1. Identify EVERY button or clickable link visible inside the Joule panel.
2. Decide which ONE button/link should be clicked to best fulfil the user's request.
3. SKIP these control buttons — never recommend them as the action:
   "Reset Conversation", "New Chat", "Start Over", "Clear", "Close",
   "Send", "Submit", "Cancel", "Back", "Minimize", "Maximize",
   "Like", "Dislike", "Copy", "Feedback", "Settings", "Help".
4. If Joule has ALREADY completed the action (e.g. navigated to a page, opened a dialog),
   set action_already_completed to true and recommended_action to null.

Return ONLY valid JSON (no markdown, no extra text):
{{
  "joule_response_summary": "one-sentence description of what Joule displayed",
  "visible_actions": ["list every button/link text you can see in the Joule panel"],
  "recommended_action": "exact button text to click, or null",
  "action_reasoning": "why this button fulfils the user request, or why no click is needed",
  "action_required": true or false,
  "action_already_completed": true or false
}}"""

            content = self._call_claude(image_base64, analysis_prompt)
            print(f"   Claude analysis preview: {content[:200]}...")

            result = self._parse_json_from_text(content)

            result.setdefault("joule_response_summary", "")
            result.setdefault("visible_actions", [])
            result.setdefault("recommended_action", None)
            result.setdefault("action_reasoning", "")
            result.setdefault("action_required", False)
            result.setdefault("action_already_completed", False)

            print(f"   Recommended action: {result['recommended_action']!r}")
            print(f"   Visible actions: {result['visible_actions']}")
            return result

        except Exception as exc:
            print(f"   ✗ analyze_joule_response failed: {exc}")
            import traceback
            traceback.print_exc()
            return {
                "joule_response_summary": "",
                "visible_actions": [],
                "recommended_action": None,
                "action_reasoning": f"Analysis failed: {exc}",
                "action_required": False,
                "action_already_completed": False,
            }