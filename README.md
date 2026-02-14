# Expense Ingestion + Idempotent Async Processor with LLM Parsing

A production-quality distributed system for ingesting expense data via webhooks, processing them asynchronously with LLM parsing, and ensuring idempotency and reliability.

## 🏗️ Architecture

```
┌─────────────┐
│   Client    │
│  (Webhook)  │
└──────┬──────┘
       │
       │ POST /webhook
       │ {source, idempotency_key, raw_text}
       ▼
┌─────────────────────────────────────┐
│         API Service (Node.js)       │
│  ┌───────────────────────────────┐  │
│  │  POST /webhook                │  │
│  │  - Idempotency check          │  │
│  │  - Job creation               │  │
│  │  - Returns 202 + job_id       │  │
│  └───────────────────────────────┘  │
│  ┌───────────────────────────────┐  │
│  │  GET /jobs/:id                │  │
│  │  - Job status                 │  │
│  │  - Parsed result              │  │
│  └───────────────────────────────┘  │
│  ┌───────────────────────────────┐  │
│  │  GET /metrics                 │  │
│  │  - Counters                   │  │
│  └───────────────────────────────┘  │
└──────────────┬──────────────────────┘
               │
               │ INSERT INTO jobs
               ▼
┌─────────────────────────────────────┐
│      PostgreSQL Database             │
│  ┌───────────────────────────────┐  │
│  │  jobs                         │  │
│  │  expenses                     │  │
│  │  job_attempts                 │  │
│  │  dead_letter                  │  │
│  └───────────────────────────────┘  │
└──────────────┬──────────────────────┘
               │
               │ SELECT ... FOR UPDATE SKIP LOCKED
               ▼
┌─────────────────────────────────────┐
│    Worker Service (Python)           │
│  ┌───────────────────────────────┐  │
│  │  1. Poll jobs                 │  │
│  │  2. Claim job (SKIP LOCKED)   │  │
│  │  3. LLM parsing               │  │
│  │  4. Validation                │  │
│  │  5. Save expense              │  │
│  │  6. Retry on failure          │  │
│  │  7. Dead letter if max retry  │  │
│  └───────────────────────────────┘  │
└─────────────────────────────────────┘
```

## 🔑 Key Features

### Idempotency
- **Webhook Level**: Unique constraint on `(source, idempotency_key)` ensures duplicate webhooks return the same job
- **Expense Level**: Unique constraint on `job_id` in expenses table prevents duplicate expense creation
- **Race Condition Handling**: Uses database transactions and `FOR UPDATE` locks

### Concurrency Safety
- **SELECT FOR UPDATE SKIP LOCKED**: Multiple workers can safely claim different jobs concurrently
- **Why SKIP LOCKED?**: Prevents workers from blocking each other. Each worker gets a different job immediately, maximizing throughput.

### Reliability
- **Exponential Backoff**: Retries with increasing delays (5s → 20s → 60s → 5min)
- **Dead Letter Queue**: Jobs that exceed max attempts are moved to `dead_letter` table
- **Audit Trail**: All attempts logged in `job_attempts` table

### Observability
- Comprehensive logging at every step
- Metrics endpoint for monitoring
- Job status tracking

## 📦 System Components

### API Service (Node.js/Express)
- Handles webhook ingestion
- Implements idempotency checks
- Provides job status and metrics endpoints

### Worker Service (Python)
- Polls for jobs using `SELECT FOR UPDATE SKIP LOCKED`
- Calls LLM for parsing (mock or real mode)
- Validates parsed data
- Implements retry logic with exponential backoff
- Moves failed jobs to dead letter queue

### Database (PostgreSQL)
- `jobs`: Job queue with status tracking
- `expenses`: Parsed expense records
- `job_attempts`: Audit trail of processing attempts
- `dead_letter`: Failed jobs that exceeded retry limit

## 🚀 Quick Start

### Prerequisites
- Docker and Docker Compose
- Node.js 18+ (for local development)
- Python 3.11+ (for local development)

### Running with Docker Compose

1. **Clone and navigate to the project**
```bash
cd "Expense Ingestion + Idempotent Async Processor with LLM Parsing"
```

2. **Start all services**
```bash
docker-compose up --build
```

This will start:
- PostgreSQL on port 5432
- API service on port 3000
- Worker service (runs continuously)

3. **Verify services are running**
```bash
curl http://localhost:3000/health
```

### Environment Configuration

Create a `.env` file (or use `.env.example`):

```env
# Database
DB_HOST=postgres
DB_PORT=5432
DB_NAME=expenses
DB_USER=postgres
DB_PASSWORD=postgres

# API
PORT=3000

# Worker
LLM_MODE=mock  # 'mock' or 'real'
POLL_INTERVAL=2
MAX_ATTEMPTS=5

# LLM (for real mode)
LLM_API_URL=https://api.openai.com/v1/chat/completions
LLM_API_KEY=your-api-key-here
```

## 📡 API Endpoints

### POST /webhook
Ingest an expense webhook.

**Request:**
```json
{
  "source": "slack",
  "idempotency_key": "unique-key-123",
  "raw_text": "Alice paid $100 for dinner. Split equally between Alice, Bob, and Charlie.",
  "received_at": "2026-02-13T10:00:00Z"  // optional
}
```

**Response (202 Accepted):**
```json
{
  "job_id": "550e8400-e29b-41d4-a716-446655440000",
  "status": "queued",
  "message": "Job created"
}
```

**Idempotency:** Sending the same `source` + `idempotency_key` returns the existing job.

### GET /jobs/:id
Get job status and result.

**Response:**
```json
{
  "job_id": "550e8400-e29b-41d4-a716-446655440000",
  "status": "succeeded",
  "created_at": "2026-02-13T10:00:00Z",
  "updated_at": "2026-02-13T10:00:05Z",
  "attempt_count": 1,
  "result": {
    "amount": 100.00,
    "currency": "USD",
    "payer": "Alice",
    "participants": ["Alice", "Bob", "Charlie"],
    "split_type": "equal",
    "shares": null
  }
}
```

### GET /metrics
Get system metrics.

**Response:**
```json
{
  "processed_total": 150,
  "failed_total": 5,
  "dead_letter_total": 2,
  "retry_total": 12
}
```

## 🤖 LLM Integration

### Mock Mode (Default)
The system runs in mock mode by default, simulating various scenarios:

1. **Valid JSON**: Returns properly formatted expense data
2. **Invalid JSON**: Returns malformed JSON to test retry logic
3. **Timeout**: Simulates LLM timeout
4. **Wrong Totals**: Returns explicit split with incorrect totals
5. **Missing Fields**: Returns incomplete data

**Mock scenarios can be controlled via `MOCK_SCENARIO` environment variable:**
```bash
MOCK_SCENARIO=invalid_json  # Force invalid JSON scenario
```

### Real Mode
To use a real LLM API:

1. Set `LLM_MODE=real` in environment
2. Configure `LLM_API_URL` and `LLM_API_KEY`
3. The worker will call the OpenAI-compatible API

## 📊 Database Schema

### jobs
```sql
- id UUID PRIMARY KEY
- source TEXT NOT NULL
- idempotency_key TEXT NOT NULL
- raw_text TEXT NOT NULL
- status ENUM (queued, processing, succeeded, failed, dead_letter)
- attempt_count INT DEFAULT 0
- max_attempts INT DEFAULT 5
- next_retry_at TIMESTAMP
- last_error TEXT
- created_at TIMESTAMP
- updated_at TIMESTAMP
UNIQUE(source, idempotency_key)
```

### expenses
```sql
- id UUID PRIMARY KEY
- job_id UUID UNIQUE REFERENCES jobs(id)
- amount NUMERIC(10,2)
- currency TEXT
- payer TEXT
- participants JSONB
- split_type TEXT (equal|explicit)
- shares JSONB
- created_at TIMESTAMP
```

### job_attempts
```sql
- id UUID PRIMARY KEY
- job_id UUID REFERENCES jobs(id)
- attempt_number INT
- error_message TEXT
- created_at TIMESTAMP
```

### dead_letter
```sql
- id UUID PRIMARY KEY
- job_id UUID UNIQUE REFERENCES jobs(id)
- raw_text TEXT
- failure_reason TEXT
- moved_at TIMESTAMP
```

## ✅ Validation Rules

The validator enforces:

- ✅ All required fields exist (`amount`, `currency`, `payer`, `participants`, `split`)
- ✅ `amount > 0`
- ✅ `participants` is non-empty array
- ✅ `payer` is in `participants`
- ✅ `currency` is 3-letter code
- ✅ For `explicit` split: all participants have shares
- ✅ For `explicit` split: share totals match amount (within tolerance)
- ✅ No duplicate participants in shares

## 🔁 Retry Logic

Exponential backoff schedule:
- Attempt 1 → 5 seconds
- Attempt 2 → 20 seconds
- Attempt 3 → 60 seconds
- Attempt 4 → 5 minutes

After `max_attempts` (default 5), job is moved to `dead_letter` table.

## 🧪 Testing

### Run API Tests
```bash
cd api
npm install
npm test
```

### Run Worker Tests
```bash
cd worker
pip install -r requirements.txt
python -m pytest tests/
```

### Manual Testing with curl

See `examples/` directory for test scripts:

```bash
# Basic webhook test
bash examples/test_webhook.sh

# Various scenarios
bash examples/test_scenarios.sh

# Retry and dead letter testing
bash examples/test_retry.sh
```

### Test Scenarios Covered

✅ Happy path parsing  
✅ Duplicate webhook returns same job  
✅ LLM invalid JSON retry  
✅ LLM timeout retry  
✅ Dead letter after max attempts  
✅ Explicit split validation failure  
✅ Concurrent job claiming  

## 🔒 Concurrency Safety

### SELECT FOR UPDATE SKIP LOCKED Explained

When multiple workers poll for jobs simultaneously:

1. **Without SKIP LOCKED**: Workers would block waiting for each other's locks, reducing throughput
2. **With SKIP LOCKED**: Each worker immediately gets a different job, maximizing parallel processing

**Example:**
```
Worker 1: SELECT ... FOR UPDATE SKIP LOCKED → Gets Job A
Worker 2: SELECT ... FOR UPDATE SKIP LOCKED → Gets Job B (skips locked Job A)
Worker 3: SELECT ... FOR UPDATE SKIP LOCKED → Gets Job C (skips locked Jobs A & B)
```

This ensures:
- No job is processed twice
- Workers don't block each other
- Maximum throughput with multiple workers

## 📁 Project Structure

```
project/
├── api/
│   ├── src/
│   │   ├── config/
│   │   ├── controllers/
│   │   ├── repositories/
│   │   ├── routes/
│   │   ├── services/
│   │   ├── utils/
│   │   └── server.js
│   ├── src/__tests__/
│   ├── Dockerfile
│   └── package.json
├── worker/
│   ├── src/
│   │   ├── config.py
│   │   ├── database.py
│   │   ├── job_repository.py
│   │   ├── llm_service.py
│   │   ├── validator.py
│   │   ├── worker.py
│   │   └── logger.py
│   ├── tests/
│   ├── Dockerfile
│   └── requirements.txt
├── db/
│   └── schema.sql
├── examples/
│   ├── test_webhook.sh
│   ├── test_scenarios.sh
│   └── test_retry.sh
├── docker-compose.yml
├── .env.example
└── README.md
```

## 🐛 Edge Cases Handled

- ✅ Duplicate webhook delivery (idempotency)
- ✅ Concurrent workers (SKIP LOCKED)
- ✅ LLM timeout (retry with backoff)
- ✅ Malformed JSON (validation + retry)
- ✅ Hallucinated fields (validation)
- ✅ Large raw_text (handled by DB)
- ✅ Invalid currency (validation)
- ✅ Split mismatch (validation)
- ✅ Worker crash mid-processing (job remains in processing, will be retried)
- ✅ DB unique constraint race (transaction handling)
- ✅ Multiple retries until dead letter

## 📝 Logging

The system logs:
- Webhook received
- Job created
- Job claimed
- LLM request/response
- Validation result
- Retry scheduled
- Dead letter moved
- Success saved

Logs are output to stdout/stderr and can be collected by Docker logging drivers.

## 🚨 Production Considerations

1. **Database Connection Pooling**: Already implemented
2. **Health Checks**: `/health` endpoint available
3. **Graceful Shutdown**: Workers handle SIGTERM
4. **Monitoring**: Metrics endpoint for Prometheus/Grafana
5. **Scaling**: Run multiple worker containers for horizontal scaling
6. **Database Backups**: Configure PostgreSQL backups
7. **Secrets Management**: Use Docker secrets or environment variable management

## 📄 License

ISC

## 🤝 Contributing

This is a production-quality reference implementation. Feel free to adapt it for your needs.
