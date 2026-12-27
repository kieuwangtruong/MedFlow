const express = require('express');
const { authenticate, authorize } = require('../../middlewares/auth');
const { optimizeSequence } = require('./routing.controller');

const router = express.Router();

router.post('/optimize-sequence', authenticate, authorize('PATIENT', 'DOCTOR', 'ADMIN', 'RECEPTION'), optimizeSequence);

module.exports = router;
