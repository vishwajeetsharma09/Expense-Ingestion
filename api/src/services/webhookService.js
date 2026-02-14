const jobRepository = require('../repositories/jobRepository');
const logger = require('../utils/logger');

class WebhookService {
  /**
   * Process webhook request with idempotency
   */
  async processWebhook(source, idempotencyKey, rawText) {
    logger.info('Webhook received', { source, idempotencyKey, textLength: rawText.length });

    // Check for existing job (idempotency)
    const existingJob = await jobRepository.findBySourceAndKey(source, idempotencyKey);
    
    if (existingJob) {
      logger.info('Duplicate webhook detected, returning existing job', { 
        jobId: existingJob.id,
        status: existingJob.status 
      });
      return existingJob;
    }

    // Create new job
    const job = await jobRepository.createJob(source, idempotencyKey, rawText);
    logger.info('Job created', { jobId: job.id, status: job.status });

    return job;
  }
}

module.exports = new WebhookService();
