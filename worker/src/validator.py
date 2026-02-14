import json
import re
import sys
import os
sys.path.append(os.path.dirname(os.path.abspath(__file__)))
from logger import logger

class Validator:
    """
    Validates parsed expense data according to business rules
    """
    
    VALID_CURRENCIES = {'USD', 'EUR', 'GBP', 'JPY', 'CAD', 'AUD', 'CHF', 'CNY', 'INR'}
    
    def validate(self, parsed_json_str):
        """
        Validate parsed expense JSON.
        Returns (is_valid, error_message, parsed_data)
        """
        try:
            # Parse JSON
            try:
                data = json.loads(parsed_json_str)
            except json.JSONDecodeError as e:
                return False, f"Invalid JSON: {str(e)}", None
            
            # Check required fields
            required_fields = ['amount', 'currency', 'payer', 'participants', 'split']
            missing_fields = [f for f in required_fields if f not in data]
            if missing_fields:
                return False, f"Missing required fields: {', '.join(missing_fields)}", None
            
            # Validate amount
            if not isinstance(data['amount'], (int, float)) or data['amount'] <= 0:
                return False, "Amount must be a positive number", None
            
            # Validate currency
            currency = str(data['currency']).upper()
            if len(currency) != 3 or not currency.isalpha():
                return False, "Currency must be a 3-letter code", None
            if currency not in self.VALID_CURRENCIES:
                logger.warn("Currency not in standard list", {"currency": currency})
                # Allow but warn
            
            # Validate payer
            if not isinstance(data['payer'], str) or not data['payer'].strip():
                return False, "Payer must be a non-empty string", None
            
            # Validate participants
            if not isinstance(data['participants'], list) or len(data['participants']) == 0:
                return False, "Participants must be a non-empty array", None
            
            if not all(isinstance(p, str) and p.strip() for p in data['participants']):
                return False, "All participants must be non-empty strings", None
            
            # Validate payer is in participants
            if data['payer'] not in data['participants']:
                return False, "Payer must be in participants list", None
            
            # Validate split
            split = data['split']
            if not isinstance(split, dict):
                return False, "Split must be an object", None
            
            split_type = split.get('type')
            if split_type not in ['equal', 'explicit']:
                return False, "Split type must be 'equal' or 'explicit'", None
            
            # Validate explicit shares
            if split_type == 'explicit':
                shares = split.get('shares')
                if not isinstance(shares, list) or len(shares) == 0:
                    return False, "Explicit split must have shares array", None
                
                # Validate share structure
                total_shares = 0
                share_participants = set()
                
                for share in shares:
                    if not isinstance(share, dict):
                        return False, "Each share must be an object", None
                    
                    if 'participant' not in share or 'amount' not in share:
                        return False, "Each share must have participant and amount", None
                    
                    if share['participant'] not in data['participants']:
                        return False, f"Share participant '{share['participant']}' not in participants list", None
                    
                    if share['participant'] in share_participants:
                        return False, f"Duplicate participant '{share['participant']}' in shares", None
                    
                    share_participants.add(share['participant'])
                    
                    amount = share['amount']
                    if not isinstance(amount, (int, float)) or amount <= 0:
                        return False, "Share amount must be a positive number", None
                    
                    total_shares += amount
                
                # Validate all participants have shares
                if len(share_participants) != len(data['participants']):
                    return False, "All participants must have shares in explicit split", None
                
                # Validate totals match (with small tolerance for floating point)
                tolerance = 0.01
                if abs(total_shares - data['amount']) > tolerance:
                    return False, f"Share total ({total_shares}) does not match amount ({data['amount']})", None
            
            # Transform to database format
            expense_data = {
                'amount': float(data['amount']),
                'currency': currency,
                'payer': data['payer'].strip(),
                'participants': data['participants'],
                'split_type': split_type,
                'shares': split.get('shares') if split_type == 'explicit' else None
            }
            
            logger.info("Validation passed", {"amount": expense_data['amount'], "currency": expense_data['currency']})
            return True, None, expense_data
            
        except Exception as e:
            logger.error("Validation error", e)
            return False, f"Validation error: {str(e)}", None
