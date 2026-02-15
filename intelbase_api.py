# intelbase_api.py
import requests
import json
from datetime import datetime
from typing import Dict, List
import logging

logger = logging.getLogger(__name__)

class IntelbaseAPI:
    def __init__(self, api_key: str):
        self.api_key = api_key
        self.base_url = "https://api.intelbase.is"
        self.headers = {
            "x-api-key": api_key,
            "Content-Type": "application/json",
            "User-Agent": "IntelbaseBot/1.0"
        }
    
    def lookup_email(self, email: str, include_data_breaches: bool = True, 
                    timeout_ms: int = 15000) -> Dict:
        """
        Intelbase API call - returns parsed data for formatted responses
        """
        url = f"{self.base_url}/lookup/email"
        
        payload = {
            "email": email,
            "include_data_breaches": include_data_breaches,
            "timeout_ms": timeout_ms
        }
        
        logger.info(f"🔍 API request: {email}")
        
        try:
            response = requests.post(
                url, 
                json=payload, 
                headers=self.headers,
                timeout=(timeout_ms/1000) + 10
            )
            
            if response.status_code == 200:
                raw_data = response.json()
                logger.info(f"✅ API success for {email}")
                
                # Parse the data
                parsed = self._parse_response(raw_data, email)
                parsed['raw_data'] = raw_data  # Keep original for reference
                
                return parsed
            
            else:
                error_msg = f"API Error {response.status_code}"
                logger.error(f"{error_msg}: {response.text[:200]}")
                
                return {
                    'email': email,
                    'error': True,
                    'message': error_msg,
                    'status_code': response.status_code
                }
                
        except Exception as e:
            error_msg = f"API request failed: {str(e)}"
            logger.error(error_msg)
            return {
                'email': email,
                'error': True,
                'message': error_msg
            }
    
    def _parse_response(self, raw_data: Dict, email: str) -> Dict:
        """
        Parse Intelbase response for formatted display
        """
        result = {
            'email': email,
            'lookup_info': {},
            'data_breaches': {
                'amount': 0,
                'sources': 0,
                'results': []
            },
            'accounts': [],
            'google': {},
            'raw_data': raw_data
        }
        
        try:
            # Extract meta info
            meta = raw_data.get('meta', {})
            result['lookup_info'] = {
                'first_seen': meta.get('first_seen', 'N/A'),
                'last_seen': meta.get('last_seen', 'N/A'),
                'lookup_date': datetime.now().strftime('%b %d, %Y')
            }
            
            # Extract data breaches
            data_breaches = raw_data.get('data_breaches', {})
            result['data_breaches']['amount'] = data_breaches.get('amount', 0)
            result['data_breaches']['sources'] = data_breaches.get('sources', 0)
            result['data_breaches']['results'] = data_breaches.get('results', [])
            
            # Extract accounts
            identifier = raw_data.get('identifier', {})
            accounts = identifier.get('accounts', [])
            
            for account in accounts:
                module = account.get('module', {})
                data = account.get('data', {})
                
                if module.get('name') == 'domain':
                    result['accounts'].append({
                        'domain': email.split('@')[1] if '@' in email else 'unknown',
                        'email_provider': data.get('email_provider', 'Unknown').title(),
                        'can_receive_email': data.get('can_receive_email', False),
                        'mx_hosts': data.get('mx_hosts', [])
                    })
                
                elif module.get('name') == 'google':
                    google_stats = data.get('google_stats', {})
                    result['google'] = {
                        'id': data.get('id', ''),
                        'profile_url': data.get('profile_url', ''),
                        'profile_image': data.get('avatar_url', ''),
                        'last_seen': data.get('last_seen_date', ''),
                        'enterprise_user': data.get('enterprise_user', False),
                        'entity_type': data.get('google_chat_extended_data', {}).get('entity_type', ''),
                        'active_apps': data.get('active_google_apps', []),
                        'google_stats': {
                            'reviews': google_stats.get('reviews', 0),
                            'ratings': google_stats.get('ratings', 0),
                            'photos': google_stats.get('photos', 0),
                            'videos': google_stats.get('videos', 0)
                        }
                    }
            
            return result
            
        except Exception as e:
            logger.error(f"Parse error: {e}")
            return {
                'email': email,
                'error': True,
                'message': f"Parse error: {str(e)}",
                'raw_data': raw_data
            }
    
    def test_connection(self):
        """Test API connection"""
        print(f"\n🔍 Testing Intelbase API connection...")
        result = self.lookup_email("test@gmail.com")
        
        if result.get('error'):
            print(f"❌ API Error: {result.get('message')}")
            return False
        
        print(f"✅ API Connected!")
        print(f"📧 Email: {result['email']}")
        print(f"📅 First seen: {result['lookup_info']['first_seen']}")
        print(f"📅 Last seen: {result['lookup_info']['last_seen']}")
        
        return True