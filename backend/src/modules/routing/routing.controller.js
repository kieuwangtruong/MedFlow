const { z } = require('zod');
const asyncHandler = require('../../utils/async-handler');
const routingService = require('./routing.service');

const optimizeSequenceSchema = z.object({ journey_id: z.string().min(1) });

const optimizeSequence = asyncHandler(async (req, res) => {
  const { journey_id: journeyId } = optimizeSequenceSchema.parse(req.body);
  // A patient can only plan their own visit.
  const patientToken = req.auth.role === 'PATIENT' ? req.auth.patient_token : undefined;
  if (req.auth.role === 'PATIENT' && !patientToken) {
    res.status(403).json({ success: false, error: { code: 'FORBIDDEN', message: 'Missing patient identity' } });
    return;
  }
  res.json(await routingService.optimizeServiceSequence(journeyId, { patientToken }));
});

module.exports = { optimizeSequence };
