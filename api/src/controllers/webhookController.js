const webhookService = require('../services/webhookService');
const logger = require('../utils/logger');

class WebhookController {
  async handleWebhook(req, res) {
    try {
      const { source, idempotency_key, raw_text, received_at } = req.body;

      // Validation
      if (!source || !idempotency_key || !raw_text) {
        return res.status(400).json({
          error: 'Missing required fields: source, idempotency_key, raw_text'
        });
      }

      const job = await webhookService.processWebhook(source, idempotency_key, raw_text);

      res.status(202).json({
        job_id: job.id,
        status: job.status,
        message: job.status === 'queued' ? 'Job created' : 'Job already exists'
      });
    } catch (error) {
      logger.error('Webhook processing error', error);
      res.status(500).json({
        error: 'Internal server error',
        message: error.message
      });
    }
  }

  async getJobStatus(req, res) {
    try {
      const { id } = req.params;
      const jobRepository = require('../repositories/jobRepository');
      const job = await jobRepository.findById(id);

      if (!job) {
        return res.status(404).json({ error: 'Job not found' });
      }

      const response = {
        job_id: job.id,
        status: job.status,
        created_at: job.created_at,
        updated_at: job.updated_at,
        attempt_count: job.attempt_count,
        last_error: job.last_error
      };

      if (job.status === 'succeeded' && job.expense_id) {
        response.result = {
          amount: parseFloat(job.amount),
          currency: job.currency,
          payer: job.payer,
          participants: job.participants,
          split_type: job.split_type,
          shares: job.shares
        };
      }

      res.json(response);
    } catch (error) {
      logger.error('Get job status error', error);
      res.status(500).json({
        error: 'Internal server error',
        message: error.message
      });
    }
  }

  async getMetrics(req, res) {
    try {
      const jobRepository = require('../repositories/jobRepository');
      const metrics = await jobRepository.getMetrics();
      
      res.json({
        processed_total: parseInt(metrics.processed_total) || 0,
        failed_total: parseInt(metrics.failed_total) || 0,
        dead_letter_total: parseInt(metrics.dead_letter_total) || 0,
        retry_total: parseInt(metrics.retry_total) || 0
      });
    } catch (error) {
      logger.error('Get metrics error', error);
      res.status(500).json({
        error: 'Internal server error',
        message: error.message
      });
    }
  }
}

module.exports = new WebhookController();
