const express = require('express');
const router = express.Router();
const webhookController = require('../controllers/webhookController');

router.post('/webhook', (req, res) => webhookController.handleWebhook(req, res));
router.get('/jobs/:id', (req, res) => webhookController.getJobStatus(req, res));
router.get('/metrics', (req, res) => webhookController.getMetrics(req, res));

module.exports = router;
