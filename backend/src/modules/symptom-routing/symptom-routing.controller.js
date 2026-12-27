const { z } = require('zod');
const asyncHandler = require('../../utils/async-handler');
const symptomRoutingService = require('./symptom-routing.service');

const requestSchema = z.object({
  symptom_text: z.string().trim().min(5).max(2000),
  age: z.number().int().min(0).max(120).nullish(),
  gender: z.enum(['MALE', 'FEMALE', 'OTHER', 'UNKNOWN']).default('UNKNOWN'),
  pregnancy_status: z.enum(['YES', 'NO', 'NA', 'UNKNOWN']).default('NA'),
  common_symptoms: z.array(z.string().max(60)).max(20).default([]),
  onset: z.enum(['', 'today', '1-3-days', 'week', 'longer']).default(''),
  pain_level: z.number().int().min(0).max(10).nullish(),
  top_k: z.number().int().min(2).max(3).default(3),
});

const routeSymptoms = asyncHandler(async (req, res) => {
  res.json(await symptomRoutingService.recommend(requestSchema.parse(req.body)));
});

module.exports = { routeSymptoms };
