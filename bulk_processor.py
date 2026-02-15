import pandas as pd
import asyncio
from typing import List, Dict
import logging
from io import BytesIO
import aiohttp
from intelbase_api import IntelbaseAPI

logger = logging.getLogger(__name__)

class BulkProcessor:
    def __init__(self, primary_api: IntelbaseAPI, secondary_api: IntelbaseAPI):
        self.primary_api = primary_api
        self.secondary_api = secondary_api
        self.semaphore = asyncio.Semaphore(5)  # Limit concurrent requests
    
    async def process_email_list(self, emails: List[str], user_id: int, db) -> Dict:
        """
        Process bulk email list using secondary API key
        """
        results = []
        failed_emails = []
        
        # Process in chunks
        for i in range(0, len(emails), 10):
            chunk = emails[i:i+10]
            chunk_results = await self._process_chunk(chunk)
            
            # Save to database
            for result in chunk_results:
                if not result.get('error'):
                    db.add_search(user_id, result['email'], result, source='bulk', api_used='secondary')
                    results.append(result)
                else:
                    failed_emails.append(result['email'])
            
            # Rate limiting delay
            await asyncio.sleep(1)
        
        # Generate summary
        summary = {
            'total': len(emails),
            'successful': len(results),
            'failed': len(failed_emails),
            'results': results,
            'failed_emails': failed_emails
        }
        
        return summary
    
    async def _process_chunk(self, emails: List[str]) -> List[Dict]:
        """Process a chunk of emails concurrently"""
        tasks = []
        for email in emails:
            task = self._lookup_single_email(email)
            tasks.append(task)
        
        return await asyncio.gather(*tasks, return_exceptions=True)
    
    async def _lookup_single_email(self, email: str) -> Dict:
        """Lookup single email with semaphore limiting"""
        async with self.semaphore:
            try:
                return self.secondary_api.lookup_email(email)
            except Exception as e:
                logger.error(f"Failed to lookup {email}: {str(e)}")
                return {'email': email, 'error': True, 'message': str(e)}
    
    def create_excel_report(self, results: List[Dict]) -> BytesIO:
        """Create Excel report from bulk results"""
        # Prepare data for Excel
        excel_data = []
        for result in results:
            if not result.get('error'):
                excel_data.append({
                    'Email': result['email'],
                    'First Seen': result['lookup_info']['first_seen'],
                    'Last Seen': result['lookup_info']['last_seen'],
                    'Data Breaches': result['data_breaches']['amount'],
                    'Breach Sources': result['data_breaches']['sources'],
                    'Email Provider': result['accounts'][0]['email_provider'] if result['accounts'] else 'N/A',
                    'Google ID': result['google'].get('id', 'N/A'),
                    'Google Reviews': result['google'].get('reviews', 0)
                })
        
        # Create DataFrame and Excel file
        df = pd.DataFrame(excel_data)
        output = BytesIO()
        with pd.ExcelWriter(output, engine='openpyxl') as writer:
            df.to_excel(writer, sheet_name='Email Lookup Results', index=False)
            
            # Add summary sheet
            summary_df = pd.DataFrame([{
                'Total Emails': len(results),
                'Successful': len([r for r in results if not r.get('error')]),
                'Failed': len([r for r in results if r.get('error')]),
                'Total Breaches Found': sum(r['data_breaches']['amount'] for r in results if not r.get('error')),
                'Average Breaches per Email': sum(r['data_breaches']['amount'] for r in results if not r.get('error')) / max(1, len([r for r in results if not r.get('error')]))
            }])
            summary_df.to_excel(writer, sheet_name='Summary', index=False)
        
        output.seek(0)
        return output