const request = require('supertest');
const app = require('../server');
const pool = require('../config/database');

// Check DB connectivity once; skip integration tests if Postgres is not available
let dbAvailable = false;
beforeAll(async () => {
  try {
    await pool.query('SELECT 1');
    dbAvailable = true;
  } catch (err) {
    console.warn(
      '\n⚠️  Skipping API integration tests: PostgreSQL is not available.\n' +
      '   Start Postgres (e.g. "docker compose up -d postgres") and set DB_* in .env,\n' +
      '   or run from project root so api/.env or root .env has correct DB_HOST, DB_USER, DB_PASSWORD.\n'
    );
  }
});

describe('Webhook API Tests', () => {
  beforeEach(async () => {
    if (!dbAvailable) return;
    // Clean up test data
    await pool.query('DELETE FROM expenses');
    await pool.query('DELETE FROM job_attempts');
    await pool.query('DELETE FROM dead_letter');
    await pool.query('DELETE FROM jobs');
  });

  afterAll(async () => {
    await pool.end();
  });

  describe('POST /webhook', () => {
    test('Happy path: creates new job', async () => {
      if (!dbAvailable) return;
      const response = await request(app)
        .post('/webhook')
        .send({
          source: 'test_source',
          idempotency_key: 'key1',
          raw_text: 'Alice paid $100 for dinner with Bob and Charlie'
        });

      expect(response.status).toBe(202);
      expect(response.body).toHaveProperty('job_id');
      expect(response.body.status).toBe('queued');
    });

    test('Idempotency: duplicate webhook returns same job', async () => {
      if (!dbAvailable) return;
      const payload = {
        source: 'test_source',
        idempotency_key: 'key2',
        raw_text: 'Bob paid $50 for coffee'
      };

      const response1 = await request(app)
        .post('/webhook')
        .send(payload);

      const response2 = await request(app)
        .post('/webhook')
        .send(payload);

      expect(response1.status).toBe(202);
      expect(response2.status).toBe(202);
      expect(response1.body.job_id).toBe(response2.body.job_id);
    });

    test('Missing required fields returns 400', async () => {
      // No DB needed for validation-only test
      const response = await request(app)
        .post('/webhook')
        .send({
          source: 'test_source'
          // Missing idempotency_key and raw_text
        });

      expect(response.status).toBe(400);
      expect(response.body.error).toContain('Missing required fields');
    });
  });

  describe('GET /jobs/:id', () => {
    test('Returns job status', async () => {
      if (!dbAvailable) return;
      // Create a job
      const createResponse = await request(app)
        .post('/webhook')
        .send({
          source: 'test_source',
          idempotency_key: 'key3',
          raw_text: 'Test expense'
        });

      const jobId = createResponse.body.job_id;

      const response = await request(app)
        .get(`/jobs/${jobId}`);

      expect(response.status).toBe(200);
      expect(response.body).toHaveProperty('job_id', jobId);
      expect(response.body).toHaveProperty('status');
      expect(response.body).toHaveProperty('created_at');
    });

    test('Returns 404 for non-existent job', async () => {
      if (!dbAvailable) return;
      const response = await request(app)
        .get('/jobs/00000000-0000-0000-0000-000000000000');

      expect(response.status).toBe(404);
    });
  });

  describe('GET /metrics', () => {
    test('Returns metrics', async () => {
      if (!dbAvailable) return;
      const response = await request(app)
        .get('/metrics');

      expect(response.status).toBe(200);
      expect(response.body).toHaveProperty('processed_total');
      expect(response.body).toHaveProperty('failed_total');
      expect(response.body).toHaveProperty('dead_letter_total');
      expect(response.body).toHaveProperty('retry_total');
    });
  });
});
