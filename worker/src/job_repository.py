import sys
import os
import json
sys.path.append(os.path.dirname(os.path.abspath(__file__)))
from database import Database
from logger import logger
from datetime import datetime, timedelta
import psycopg2.extras

class JobRepository:
    """
    Repository for job operations using SELECT FOR UPDATE SKIP LOCKED
    for safe concurrent job claiming
    """
    
    def claim_next_job(self):
        """
        Claim the next available job using SELECT FOR UPDATE SKIP LOCKED.
        This ensures only one worker can claim a job at a time, even with
        multiple workers running concurrently.
        """
        conn = Database.get_connection()
        try:
            with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
                # Claim a job that is queued or ready for retry
                cur.execute("""
                    SELECT * FROM jobs
                    WHERE (status = 'queued' OR status = 'failed')
                    AND (next_retry_at IS NULL OR next_retry_at <= NOW())
                    ORDER BY created_at ASC
                    LIMIT 1
                    FOR UPDATE SKIP LOCKED
                """)
                
                job = cur.fetchone()
                
                if job:
                    # Update status to processing
                    cur.execute("""
                        UPDATE jobs
                        SET status = 'processing',
                            attempt_count = attempt_count + 1,
                            updated_at = NOW()
                        WHERE id = %s
                        RETURNING *
                    """, (job['id'],))
                    
                    updated_job = cur.fetchone()
                    conn.commit()
                    logger.info("Job claimed", {"job_id": str(job['id']), "attempt": updated_job['attempt_count']})
                    return dict(updated_job)
                
                conn.commit()
                return None
        except Exception as e:
            conn.rollback()
            logger.error("Error claiming job", e)
            raise
        finally:
            Database.return_connection(conn)
    
    def mark_job_succeeded(self, job_id, expense_data):
        """
        Mark job as succeeded and create expense record.
        Uses transaction to ensure idempotency.
        """
        conn = Database.get_connection()
        try:
            with conn.cursor() as cur:
                # Check if expense already exists (idempotency)
                cur.execute("SELECT id FROM expenses WHERE job_id = %s", (job_id,))
                if cur.fetchone():
                    logger.info("Expense already exists for job", {"job_id": str(job_id)})
                    conn.commit()
                    return
                
                # Update job status
                cur.execute("""
                    UPDATE jobs
                    SET status = 'succeeded',
                        updated_at = NOW()
                    WHERE id = %s
                """, (job_id,))
                
                # Insert expense (serialize JSONB columns for psycopg2)
                participants_json = json.dumps(expense_data['participants'])
                shares_raw = expense_data.get('shares')
                shares_json = json.dumps(shares_raw) if shares_raw is not None else None

                cur.execute("""
                    INSERT INTO expenses (job_id, amount, currency, payer, participants, split_type, shares)
                    VALUES (%s, %s, %s, %s, %s::jsonb, %s, %s::jsonb)
                """, (
                    job_id,
                    expense_data['amount'],
                    expense_data['currency'],
                    expense_data['payer'],
                    participants_json,
                    expense_data['split_type'],
                    shares_json
                ))
                
                conn.commit()
                logger.info("Job marked as succeeded", {"job_id": str(job_id)})
        except psycopg2.IntegrityError as e:
            conn.rollback()
            # Unique constraint violation - expense already exists
            logger.info("Expense already exists (race condition handled)", {"job_id": str(job_id)})
        except Exception as e:
            conn.rollback()
            logger.error("Error marking job succeeded", e)
            raise
        finally:
            Database.return_connection(conn)
    
    def schedule_retry(self, job_id, error_message, attempt_count, max_attempts):
        """
        Schedule a retry with exponential backoff.
        If max attempts exceeded, move to dead letter.
        """
        conn = Database.get_connection()
        try:
            with conn.cursor() as cur:
                # Calculate next retry time (exponential backoff)
                backoff_seconds = self._calculate_backoff(attempt_count)
                next_retry_at = datetime.now() + timedelta(seconds=backoff_seconds)
                
                if attempt_count >= max_attempts:
                    # Move to dead letter
                    cur.execute("""
                        UPDATE jobs
                        SET status = 'dead_letter',
                            last_error = %s,
                            updated_at = NOW()
                        WHERE id = %s
                    """, (error_message, job_id))
                    
                    # Insert into dead_letter table
                    cur.execute("""
                        SELECT raw_text FROM jobs WHERE id = %s
                    """, (job_id,))
                    raw_text = cur.fetchone()[0]
                    
                    cur.execute("""
                        INSERT INTO dead_letter (job_id, raw_text, failure_reason)
                        VALUES (%s, %s, %s)
                        ON CONFLICT (job_id) DO NOTHING
                    """, (job_id, raw_text, error_message))
                    
                    logger.warn("Job moved to dead letter", {
                        "job_id": str(job_id),
                        "attempts": attempt_count,
                        "error": error_message
                    })
                else:
                    # Schedule retry
                    cur.execute("""
                        UPDATE jobs
                        SET status = 'failed',
                            last_error = %s,
                            next_retry_at = %s,
                            updated_at = NOW()
                        WHERE id = %s
                    """, (error_message, next_retry_at, job_id))
                    
                    logger.info("Retry scheduled", {
                        "job_id": str(job_id),
                        "attempt": attempt_count,
                        "next_retry_at": next_retry_at.isoformat(),
                        "backoff_seconds": backoff_seconds
                    })
                
                # Log attempt
                cur.execute("""
                    INSERT INTO job_attempts (job_id, attempt_number, error_message)
                    VALUES (%s, %s, %s)
                """, (job_id, attempt_count, error_message))
                
                conn.commit()
        except Exception as e:
            conn.rollback()
            logger.error("Error scheduling retry", e)
            raise
        finally:
            Database.return_connection(conn)
    
    def _calculate_backoff(self, attempt_count):
        """Exponential backoff: 5s, 20s, 60s, 5min"""
        backoffs = [5, 20, 60, 300]  # 5s, 20s, 60s, 5min
        if attempt_count <= len(backoffs):
            return backoffs[attempt_count - 1]
        return backoffs[-1]  # Use max backoff for attempts beyond list
