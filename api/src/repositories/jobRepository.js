const pool = require('../config/database');
const { v4: uuidv4 } = require('uuid');

class JobRepository {
  /**
   * Find existing job by source and idempotency_key
   * Used for idempotency check
   */
  async findBySourceAndKey(source, idempotencyKey) {
    const result = await pool.query(
      'SELECT * FROM jobs WHERE source = $1 AND idempotency_key = $2',
      [source, idempotencyKey]
    );
    return result.rows[0] || null;
  }

  /**
   * Create a new job with idempotency handling
   * Uses transaction to handle race conditions
   */
  async createJob(source, idempotencyKey, rawText) {
    const client = await pool.connect();
    try {
      await client.query('BEGIN');

      // Check if job already exists
      const existing = await client.query(
        'SELECT * FROM jobs WHERE source = $1 AND idempotency_key = $2 FOR UPDATE',
        [source, idempotencyKey]
      );

      if (existing.rows.length > 0) {
        await client.query('COMMIT');
        return existing.rows[0];
      }

      // Create new job
      const result = await client.query(
        `INSERT INTO jobs (source, idempotency_key, raw_text, status)
         VALUES ($1, $2, $3, 'queued')
         RETURNING *`,
        [source, idempotencyKey, rawText]
      );

      await client.query('COMMIT');
      return result.rows[0];
    } catch (error) {
      await client.query('ROLLBACK');
      
      // Handle unique constraint violation (race condition)
      if (error.code === '23505') {
        // Another request created the job, fetch it
        const existing = await client.query(
          'SELECT * FROM jobs WHERE source = $1 AND idempotency_key = $2',
          [source, idempotencyKey]
        );
        if (existing.rows.length > 0) {
          return existing.rows[0];
        }
      }
      
      throw error;
    } finally {
      client.release();
    }
  }

  /**
   * Get job by ID
   */
  async findById(jobId) {
    const result = await pool.query(
      `SELECT j.*, e.id as expense_id, e.amount, e.currency, e.payer, 
              e.participants, e.split_type, e.shares
       FROM jobs j
       LEFT JOIN expenses e ON j.id = e.job_id
       WHERE j.id = $1`,
      [jobId]
    );
    return result.rows[0] || null;
  }

  /**
   * Get metrics
   */
  async getMetrics() {
    const result = await pool.query(`
      SELECT 
        COUNT(*) FILTER (WHERE status = 'succeeded') as processed_total,
        COUNT(*) FILTER (WHERE status = 'failed') as failed_total,
        COUNT(*) FILTER (WHERE status = 'dead_letter') as dead_letter_total,
        SUM(attempt_count) - COUNT(*) FILTER (WHERE attempt_count = 0) as retry_total
      FROM jobs
    `);
    return result.rows[0];
  }
}

module.exports = new JobRepository();
