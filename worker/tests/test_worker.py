import unittest
import sys
import os
import json
import time
from datetime import datetime, timedelta

# Add src to path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'src'))

from database import Database
from job_repository import JobRepository
from llm_service import LLMService
from validator import Validator
import psycopg2

class TestWorker(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        """Set up test database connection"""
        cls.db = Database()
        cls.job_repo = JobRepository()
        cls.llm_service = LLMService()
        cls.validator = Validator()
        
        # Ensure we're using test database
        import os
        os.environ['DB_NAME'] = 'expenses'
    
    def setUp(self):
        """Clean up before each test"""
        conn = Database.get_connection()
        try:
            with conn.cursor() as cur:
                cur.execute('DELETE FROM expenses')
                cur.execute('DELETE FROM job_attempts')
                cur.execute('DELETE FROM dead_letter')
                cur.execute('DELETE FROM jobs')
                conn.commit()
        finally:
            Database.return_connection(conn)
    
    def test_happy_path_parsing(self):
        """Test successful expense parsing"""
        # Create a job
        conn = Database.get_connection()
        try:
            with conn.cursor() as cur:
                cur.execute("""
                    INSERT INTO jobs (source, idempotency_key, raw_text, status)
                    VALUES ('test', 'happy1', 'Alice paid $100 for dinner', 'queued')
                    RETURNING id
                """)
                job_id = cur.fetchone()[0]
                conn.commit()
        finally:
            Database.return_connection(conn)
        
        # Claim job
        job = self.job_repo.claim_next_job()
        self.assertIsNotNone(job)
        self.assertEqual(str(job['id']), str(job_id))
        
        # Mock LLM to return valid JSON
        import os
        os.environ['MOCK_SCENARIO'] = 'valid_json'
        self.llm_service = LLMService()
        
        # Process job
        parsed_json = self.llm_service.parse_expense(job['raw_text'], 1)
        is_valid, error, expense_data = self.validator.validate(parsed_json)
        
        self.assertTrue(is_valid, f"Validation failed: {error}")
        self.assertIsNotNone(expense_data)
        
        # Mark as succeeded
        self.job_repo.mark_job_succeeded(job['id'], expense_data)
        
        # Verify expense was created
        conn = Database.get_connection()
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT * FROM expenses WHERE job_id = %s", (job['id'],))
                expense = cur.fetchone()
                self.assertIsNotNone(expense)
        finally:
            Database.return_connection(conn)
    
    def test_duplicate_webhook_idempotency(self):
        """Test that duplicate webhooks create only one job"""
        conn = Database.get_connection()
        try:
            with conn.cursor() as cur:
                # First insert
                cur.execute("""
                    INSERT INTO jobs (source, idempotency_key, raw_text, status)
                    VALUES ('test', 'dup1', 'Test expense', 'queued')
                    RETURNING id
                """)
                job_id_1 = cur.fetchone()[0]
                
                # Try duplicate insert (should fail)
                try:
                    cur.execute("""
                        INSERT INTO jobs (source, idempotency_key, raw_text, status)
                        VALUES ('test', 'dup1', 'Test expense', 'queued')
                        RETURNING id
                    """)
                    self.fail("Should have raised unique constraint violation")
                except psycopg2.IntegrityError:
                    pass  # Expected
                
                conn.commit()
        finally:
            Database.return_connection(conn)
    
    def test_llm_invalid_json_retry(self):
        """Test retry logic for invalid JSON"""
        # Create job
        conn = Database.get_connection()
        try:
            with conn.cursor() as cur:
                cur.execute("""
                    INSERT INTO jobs (source, idempotency_key, raw_text, status, max_attempts)
                    VALUES ('test', 'invalid1', 'Test', 'queued', 3)
                    RETURNING id
                """)
                job_id = cur.fetchone()[0]
                conn.commit()
        finally:
            Database.return_connection(conn)
        
        # Mock invalid JSON scenario
        import os
        os.environ['MOCK_SCENARIO'] = 'invalid_json'
        self.llm_service = LLMService()
        
        job = self.job_repo.claim_next_job()
        parsed_json = self.llm_service.parse_expense(job['raw_text'], 1)
        is_valid, error, expense_data = self.validator.validate(parsed_json)
        
        self.assertFalse(is_valid)
        self.assertIn('Invalid JSON', error)
        
        # Schedule retry
        self.job_repo.schedule_retry(job['id'], error, job['attempt_count'], job['max_attempts'])
        
        # Verify job status is failed and retry scheduled
        conn = Database.get_connection()
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT status, next_retry_at FROM jobs WHERE id = %s", (job['id'],))
                result = cur.fetchone()
                self.assertEqual(result[0], 'failed')
                self.assertIsNotNone(result[1])
        finally:
            Database.return_connection(conn)
    
    def test_dead_letter_after_max_attempts(self):
        """Test job moves to dead letter after max attempts"""
        conn = Database.get_connection()
        try:
            with conn.cursor() as cur:
                cur.execute("""
                    INSERT INTO jobs (source, idempotency_key, raw_text, status, attempt_count, max_attempts)
                    VALUES ('test', 'dead1', 'Test', 'queued', 4, 5)
                    RETURNING id
                """)
                job_id = cur.fetchone()[0]
                conn.commit()
        finally:
            Database.return_connection(conn)
        
        job = self.job_repo.claim_next_job()
        # Schedule retry that will exceed max attempts
        self.job_repo.schedule_retry(job['id'], 'Test error', job['attempt_count'], job['max_attempts'])
        
        # Verify job moved to dead letter
        conn = Database.get_connection()
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT status FROM jobs WHERE id = %s", (job['id'],))
                status = cur.fetchone()[0]
                self.assertEqual(status, 'dead_letter')
                
                cur.execute("SELECT * FROM dead_letter WHERE job_id = %s", (job['id'],))
                dead_letter = cur.fetchone()
                self.assertIsNotNone(dead_letter)
        finally:
            Database.return_connection(conn)
    
    def test_explicit_split_validation_failure(self):
        """Test validation failure for explicit split with wrong totals"""
        import os
        os.environ['MOCK_SCENARIO'] = 'wrong_totals'
        self.llm_service = LLMService()
        
        parsed_json = self.llm_service.parse_expense('Test', 1)
        is_valid, error, expense_data = self.validator.validate(parsed_json)
        
        self.assertFalse(is_valid)
        self.assertIn('does not match amount', error)
    
    def test_concurrent_job_claiming(self):
        """Test that SELECT FOR UPDATE SKIP LOCKED prevents double processing"""
        # Create multiple jobs
        conn = Database.get_connection()
        job_ids = []
        try:
            with conn.cursor() as cur:
                for i in range(3):
                    cur.execute("""
                        INSERT INTO jobs (source, idempotency_key, raw_text, status)
                        VALUES ('test', %s, 'Test', 'queued')
                        RETURNING id
                    """, (f'concurrent{i}',))
                    job_ids.append(cur.fetchone()[0])
                conn.commit()
        finally:
            Database.return_connection(conn)
        
        # Claim jobs concurrently (simulated)
        claimed_jobs = []
        for _ in range(3):
            job = self.job_repo.claim_next_job()
            if job:
                claimed_jobs.append(job['id'])
        
        # Verify all jobs were claimed and are unique
        self.assertEqual(len(claimed_jobs), 3)
        self.assertEqual(len(set(claimed_jobs)), 3)  # All unique
        
        # Verify no more jobs available
        job = self.job_repo.claim_next_job()
        self.assertIsNone(job)

if __name__ == '__main__':
    unittest.main()
