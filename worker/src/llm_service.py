import json
import random
import time
import requests
import sys
import os
sys.path.append(os.path.dirname(os.path.abspath(__file__)))
from config import Config
from logger import logger

class LLMService:
    """
    LLM service with mock and real modes.
    Mock mode simulates various failure scenarios for testing.
    """
    
    def __init__(self):
        self.mode = Config.LLM_MODE
        self.mock_scenario = None  # Can be set via env: MOCK_SCENARIO
    
    def parse_expense(self, raw_text, attempt_number=1):
        """
        Parse expense from raw text using LLM.
        Returns parsed expense dict or raises exception.
        """
        if self.mode == 'mock':
            return self._mock_parse(raw_text, attempt_number)
        else:
            return self._real_parse(raw_text)
    
    def _mock_parse(self, raw_text, attempt_number):
        """
        Mock LLM that simulates different scenarios:
        1. Valid JSON
        2. Invalid JSON
        3. Timeout error
        4. Wrong split totals
        5. Missing fields
        """
        # Determine scenario based on attempt number or random
        scenario = self._get_mock_scenario(attempt_number)
        
        logger.info("Mock LLM parsing", {
            "scenario": scenario,
            "attempt": attempt_number,
            "text_length": len(raw_text)
        })
        
        if scenario == 'timeout':
            time.sleep(10)  # Simulate timeout
            raise TimeoutError("LLM request timed out")
        
        elif scenario == 'invalid_json':
            return "This is not valid JSON {invalid"
        
        elif scenario == 'missing_fields':
            return json.dumps({
                "amount": 100.50,
                "currency": "USD"
                # Missing payer, participants, split
            })
        
        elif scenario == 'wrong_totals':
            return json.dumps({
                "amount": 100.50,
                "currency": "USD",
                "payer": "Alice",
                "participants": ["Alice", "Bob"],
                "split": {
                    "type": "explicit",
                    "shares": [
                        {"participant": "Alice", "amount": 60.00},
                        {"participant": "Bob", "amount": 50.00}  # Sum = 110, not 100.50
                    ]
                }
            })
        
        elif scenario == 'invalid_currency':
            return json.dumps({
                "amount": 100.50,
                "currency": "INVALID",
                "payer": "Alice",
                "participants": ["Alice", "Bob"],
                "split": {
                    "type": "equal"
                }
            })
        
        else:  # valid_json
            # Generate valid response
            participants = ["Alice", "Bob", "Charlie"]
            payer = random.choice(participants)
            split_type = random.choice(["equal", "explicit"])
            
            if split_type == "explicit":
                amount = round(random.uniform(10, 200), 2)
                shares = [
                    {"participant": p, "amount": round(amount / len(participants), 2)}
                    for p in participants
                ]
                # Ensure sum equals amount
                total = sum(s['amount'] for s in shares)
                shares[0]['amount'] += round(amount - total, 2)
            else:
                amount = round(random.uniform(10, 200), 2)
                shares = None
            
            return json.dumps({
                "amount": amount,
                "currency": "USD",
                "payer": payer,
                "participants": participants,
                "split": {
                    "type": split_type,
                    "shares": shares if split_type == "explicit" else None
                }
            })
    
    def _get_mock_scenario(self, attempt_number):
        """Determine which mock scenario to use"""
        # Check if scenario is set via env
        import os
        env_scenario = os.getenv('MOCK_SCENARIO')
        if env_scenario:
            return env_scenario
        
        # Default: cycle through scenarios based on attempt
        scenarios = ['valid_json', 'invalid_json', 'timeout', 'wrong_totals', 'missing_fields']
        # After attempt 3, always return valid_json
        if attempt_number >= 3:
            return 'valid_json'
        return scenarios[(attempt_number - 1) % len(scenarios)]
    
    def _real_parse(self, raw_text):
        """
        Real LLM parsing using OpenAI-compatible API
        """
        logger.info("Calling real LLM API")
        
        prompt = f"""Parse the following expense text and return a JSON object with this exact structure:
{{
  "amount": number,
  "currency": string (3-letter code like USD, EUR),
  "payer": string,
  "participants": array of strings,
  "split": {{
    "type": "equal" | "explicit",
    "shares": [
      {{"participant": string, "amount": number}}
    ]
  }}
}}

Text: {raw_text}

Return ONLY valid JSON, no other text."""

        try:
            response = requests.post(
                Config.LLM_API_URL,
                headers={
                    "Authorization": f"Bearer {Config.LLM_API_KEY}",
                    "Content-Type": "application/json"
                },
                json={
                    "model": "gpt-3.5-turbo",
                    "messages": [
                        {"role": "system", "content": "You are a JSON parser. Return only valid JSON."},
                        {"role": "user", "content": prompt}
                    ],
                    "temperature": 0
                },
                timeout=30
            )
            
            response.raise_for_status()
            result = response.json()
            content = result['choices'][0]['message']['content'].strip()
            
            logger.info("LLM response received", {"content_length": len(content)})
            return content
            
        except requests.exceptions.Timeout:
            logger.error("LLM request timed out")
            raise TimeoutError("LLM request timed out")
        except Exception as e:
            logger.error("LLM request failed", e)
            raise
