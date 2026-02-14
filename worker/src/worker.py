import time
import sys
import os
sys.path.append(os.path.dirname(os.path.abspath(__file__)))
from config import Config
from logger import logger
from database import Database
from job_repository import JobRepository
from llm_service import LLMService
from validator import Validator

class Worker:
    def __init__(self):
        self.job_repo = JobRepository()
        self.llm_service = LLMService()
        self.validator = Validator()
        self.running = True
    
    def process_job(self, job):
        """
        Process a single job: parse with LLM, validate, save or retry
        """
        job_id = job['id']
        raw_text = job['raw_text']
        attempt_count = job['attempt_count']
        max_attempts = job['max_attempts']
        
        logger.info("Processing job", {
            "job_id": str(job_id),
            "attempt": attempt_count,
            "text_length": len(raw_text)
        })
        
        try:
            # Step 1: Parse with LLM
            logger.info("Calling LLM", {"job_id": str(job_id)})
            parsed_json = self.llm_service.parse_expense(raw_text, attempt_count)
            logger.info("LLM response received", {"job_id": str(job_id)})
            
            # Step 2: Validate
            logger.info("Validating parsed data", {"job_id": str(job_id)})
            is_valid, error_message, expense_data = self.validator.validate(parsed_json)
            
            if not is_valid:
                error_msg = f"Validation failed: {error_message}"
                logger.warn("Validation failed", {
                    "job_id": str(job_id),
                    "error": error_msg,
                    "parsed_json": parsed_json[:200]  # First 200 chars
                })
                
                # Schedule retry or move to dead letter
                self.job_repo.schedule_retry(job_id, error_msg, attempt_count, max_attempts)
                return
            
            # Step 3: Save expense
            logger.info("Saving expense", {"job_id": str(job_id)})
            self.job_repo.mark_job_succeeded(job_id, expense_data)
            logger.info("Job completed successfully", {"job_id": str(job_id)})
            
        except TimeoutError as e:
            error_msg = f"LLM timeout: {str(e)}"
            logger.error("LLM timeout", {"job_id": str(job_id), "error": error_msg})
            self.job_repo.schedule_retry(job_id, error_msg, attempt_count, max_attempts)
        
        except Exception as e:
            error_msg = f"Processing error: {str(e)}"
            logger.error("Job processing error", {"job_id": str(job_id), "error": error_msg})
            self.job_repo.schedule_retry(job_id, error_msg, attempt_count, max_attempts)
    
    def run(self):
        """
        Main worker loop: poll for jobs and process them
        """
        logger.info("Worker started", {
            "llm_mode": Config.LLM_MODE,
            "poll_interval": Config.POLL_INTERVAL
        })
        
        while self.running:
            try:
                # Claim next job (using SELECT FOR UPDATE SKIP LOCKED)
                job = self.job_repo.claim_next_job()
                
                if job:
                    self.process_job(job)
                else:
                    # No jobs available, wait before polling again
                    time.sleep(Config.POLL_INTERVAL)
            
            except KeyboardInterrupt:
                logger.info("Worker shutting down")
                self.running = False
                break
            except Exception as e:
                logger.error("Worker error", e)
                time.sleep(Config.POLL_INTERVAL)  # Wait before retrying
        
        Database.close_all()
        logger.info("Worker stopped")

def wait_for_database(max_retries=30, delay=2):
    """Wait for database to be ready"""
    import time
    for i in range(max_retries):
        try:
            conn = Database.get_connection()
            with conn.cursor() as cur:
                cur.execute("SELECT 1")
            Database.return_connection(conn)
            logger.info("Database connection established")
            return True
        except Exception as e:
            if i == 0:
                logger.info("Waiting for database to be ready...")
            if i < max_retries - 1:
                time.sleep(delay)
            else:
                logger.error("Failed to connect to database", e)
                return False
    return False

if __name__ == '__main__':
    # Wait for database to be ready
    if not wait_for_database():
        logger.error("Cannot start worker: database not available")
        sys.exit(1)
    
    worker = Worker()
    try:
        worker.run()
    except KeyboardInterrupt:
        logger.info("Worker interrupted")
        sys.exit(0)
