const express = require('express');
const webhookRoutes = require('./routes/webhookRoutes');
const logger = require('./utils/logger');
require('dotenv').config();

const app = express();
const PORT = process.env.PORT || 3000;

// Middleware
app.use(express.json());
app.use(express.urlencoded({ extended: true }));

// Health check
app.get('/health', (req, res) => {
  res.json({ status: 'ok', timestamp: new Date().toISOString() });
});

// Routes
app.use('/', webhookRoutes);

// Error handling middleware
app.use((err, req, res, next) => {
  logger.error('Unhandled error', err);
  res.status(500).json({
    error: 'Internal server error',
    message: err.message
  });
});

// Only start HTTP server when not running tests (supertest uses the app directly)
if (process.env.NODE_ENV !== 'test') {
  app.listen(PORT, () => {
    logger.info(`API server started on port ${PORT}`);
  });
}

module.exports = app;
