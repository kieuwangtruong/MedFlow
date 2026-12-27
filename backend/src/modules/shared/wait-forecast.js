/**
 * Waiting time predicted from the live queue.
 *
 * The database is the only source of truth: the queue is described from its entries and sent
 * to the AI service, which keeps no state of its own. When the service cannot answer quickly
 * the formula in wait-time.js answers instead, so a patient always sees a number.
 *
 * describeQueue() mirrors ai/training/wait_time/snapshots.py. Change both or neither.
 */
const prisma = require('../../lib/prisma');
const { requestAi } = require('../ai-gateway/ai-client');
const { DEFAULT_SERVICE_TIMES, calculateEstimatedWaitTime, compareCallOrder, getPriorityTier, isInLine } = require('./wait-time');

const MINUTE = 60_000;
const ACTIVE = ['WAITING', 'CALLED', 'IN_SERVICE'];
const HISTORY_DAYS = 14;
const HISTORY_PER_QUEUE = 120;
// A patient nobody closed yesterday is not standing in today's line.
const LEFTOVER_AFTER = 16 * 60 * MINUTE;
const LONGEST_GAP_MINUTES = 240;
const PRIOR_STARTS = 5;
const FORMULA_P80 = 1.5;
const AI_TIMEOUT_MS = 2_500;
const AI_PAUSE_MS = 30_000;
const CLINIC_TIME = new Intl.DateTimeFormat('en-GB', { hour: 'numeric', minute: 'numeric', hourCycle: 'h23', timeZone: 'Asia/Ho_Chi_Minh' });

let aiPausedUntil = 0;

const round = (value) => Math.round(value * 10) / 10;
const time = (value) => new Date(value).getTime();
const startOf = (entry) => {
  const start = entry.calledAt || entry.serviceStartAt;
  return start ? time(start) : null;
};

function clinicHour(now) {
  const [hour, minute] = CLINIC_TIME.format(now).split(':').map(Number);
  return hour + minute / 60;
}

/** Minutes between two starts while somebody was waiting, steadied by the planned service time. */
function pace(starts, entries, plannedMinutes) {
  const ordered = [...starts].reverse();
  let total = PRIOR_STARTS * plannedMinutes;
  let count = PRIOR_STARTS;
  for (let index = 1; index < ordered.length; index += 1) {
    const gap = (ordered[index] - ordered[index - 1]) / MINUTE;
    const someoneWaited = entries.some((entry) => time(entry.enqueuedAt) <= ordered[index - 1] && startOf(entry) > ordered[index - 1]);
    if (someoneWaited && gap < LONGEST_GAP_MINUTES) {
      total += gap;
      count += 1;
    }
  }
  return total / count;
}

/**
 * @param {Object[]} entries queue entries of one queue, active and recent, each with its task
 * @param {Object} patient an entry of that queue, or { priority, isPriorityBump } for somebody about to join
 */
function describeQueue({ entries, patient, servers = 1, serviceType = 'CLINICAL_CONSULT', now = new Date() }) {
  const at = now.getTime();
  const doctors = Math.max(1, servers);
  const waiting = entries.filter((entry) => entry.status === 'WAITING' && isInLine(entry) && at - time(entry.enqueuedAt) < LEFTOVER_AFTER);
  const inService = entries.filter((entry) => ['CALLED', 'IN_SERVICE'].includes(entry.status) && at - startOf(entry) < LEFTOVER_AFTER);
  const called = entries.filter((entry) => startOf(entry) && startOf(entry) <= at).sort((left, right) => startOf(right) - startOf(left));
  const starts = called.map(startOf);
  const tier = getPriorityTier(patient);
  const ahead = waiting.filter((entry) => entry.id !== patient.id && (
    patient.id ? compareCallOrder(entry, patient) < 0 : getPriorityTier(entry) <= tier
  ));
  const within = (times, minutes) => times.filter((value) => value < at && value >= at - minutes * MINUTE).length;
  const arrivals = entries.filter((entry) => entry.id !== patient.id).map((entry) => time(entry.enqueuedAt));
  const overtakers = entries.filter((entry) => getPriorityTier(entry) < tier).map((entry) => time(entry.enqueuedAt));
  return {
    line: [...ahead, ...inService],
    snapshot: {
      people_ahead: ahead.length,
      in_service: inService.length,
      servers: doctors,
      slot_minutes: Math.min(240, Math.max(0.5, round(pace(starts, entries, (DEFAULT_SERVICE_TIMES[serviceType] || 10) / doctors)))),
      starts_last_30m: within(starts, 30),
      starts_last_60m: within(starts, 60),
      arrivals_last_30m: within(arrivals, 30),
      arrivals_last_60m: within(arrivals, 60),
      minutes_since_last_start: starts.length ? round((at - starts[0]) / MINUTE) : null,
      recent_waits_minutes: called.slice(0, 4).map((entry) => Math.max(0, round((startOf(entry) - time(entry.enqueuedAt)) / MINUTE))),
      overtaking_per_hour: within(overtakers, 120) / 2,
      hour: clinicHour(now),
    },
  };
}

async function askModel(snapshots, ai) {
  if (!snapshots.length || Date.now() < aiPausedUntil) return null;
  try {
    const answer = await ai('/api/v1/wait-time/predict', { method: 'POST', body: { snapshots }, timeoutMs: AI_TIMEOUT_MS, retryDelaysMs: [] });
    return answer?.estimates?.length === snapshots.length ? answer : null;
  } catch {
    // Do not make every screen refresh wait for a service that is asleep.
    aiPausedUntil = Date.now() + AI_PAUSE_MS;
    return null;
  }
}

/**
 * @param {{queueId: string, entryId?: string, priority?: string, isPriorityBump?: boolean}[]} patients
 *   `entryId`: somebody already in that queue (minutes still to go); otherwise somebody about to join it.
 * @returns {Promise<{p50: number, p80: number, peopleAhead: number, breakdown: Object, source: string}[]>}
 */
async function forecastWaits(patients, { now = new Date(), db = prisma, ai = requestAi } = {}) {
  const queueIds = [...new Set(patients.map((patient) => patient.queueId).filter(Boolean))];
  if (!queueIds.length) return patients.map(() => null);
  const task = { select: { taskType: true, serviceType: true, status: true, readinessStatus: true } };
  const [queues, active, history] = await Promise.all([
    db.serviceQueue.findMany({
      where: { id: { in: queueIds } },
      select: { id: true, serviceType: true, room: { select: { doctorAssignments: { where: { status: 'ACTIVE' }, select: { doctorId: true } } } } },
    }),
    db.patientQueueEntry.findMany({ where: { queueId: { in: queueIds }, status: { in: ACTIVE } }, include: { task } }),
    db.patientQueueEntry.findMany({
      where: { queueId: { in: queueIds }, status: 'DONE', enqueuedAt: { gte: new Date(now.getTime() - HISTORY_DAYS * 24 * 60 * MINUTE) } },
      include: { task },
      orderBy: { enqueuedAt: 'desc' },
      take: HISTORY_PER_QUEUE * queueIds.length,
    }),
  ]);
  const queueById = new Map(queues.map((queue) => [queue.id, queue]));
  const entriesOf = new Map(queueIds.map((id) => [id, []]));
  for (const entry of [...active, ...history]) entriesOf.get(entry.queueId)?.push(entry);

  const described = patients.map((patient) => {
    const entries = entriesOf.get(patient.queueId);
    if (!entries) return null;
    const entry = patient.entryId ? entries.find((item) => item.id === patient.entryId) : null;
    if (patient.entryId && entry?.status !== 'WAITING') return null;
    const queue = queueById.get(patient.queueId);
    const servers = queue?.room?.doctorAssignments?.length || 1;
    const serviceType = queue?.serviceType || 'CLINICAL_CONSULT';
    const target = entry || { priority: patient.priority || 'NORMAL', isPriorityBump: Boolean(patient.isPriorityBump) };
    return { ...describeQueue({ entries, patient: target, servers, serviceType, now }), servers, serviceType };
  });

  const asked = described.flatMap((item, index) => (item ? [{ snapshot_id: String(index), ...item.snapshot }] : []));
  const answer = await askModel(asked, ai);
  const estimateById = new Map((answer?.estimates || []).map((estimate) => [estimate.snapshot_id, estimate]));

  return described.map((item, index) => {
    if (!item) return null;
    const formula = calculateEstimatedWaitTime({
      queueEntries: item.line,
      activeDoctorsCount: item.servers,
      avgServiceTime: DEFAULT_SERVICE_TIMES[item.serviceType],
    });
    const estimate = estimateById.get(String(index));
    return {
      p50: estimate ? estimate.p50_minutes : formula.estimatedWaitMinutes,
      p80: estimate ? estimate.p80_minutes : round(formula.estimatedWaitMinutes * FORMULA_P80),
      peopleAhead: item.snapshot.people_ahead,
      breakdown: formula.breakdown,
      source: estimate ? (answer.model_version || 'ai') : 'formula',
    };
  });
}

async function forecastWait(patient, options) {
  const [wait] = await forecastWaits([patient], options);
  return wait;
}

function promise(wait) {
  if (!wait) return {};
  return {
    predictedWaitP50: wait.p50,
    predictedWaitP80: wait.p80,
    waitModelVersion: wait.source,
  };
}

async function nextQueueNumber(db = prisma, queueId, now = new Date()) {
  const startOfDay = new Date(now);
  startOfDay.setUTCHours(0, 0, 0, 0);
  const { _max } = await db.patientQueueEntry.aggregate({
    where: { queueId, enqueuedAt: { gte: startOfDay } },
    _max: { queueNumber: true },
  });
  return (_max?.queueNumber || 0) + 1;
}

module.exports = {
  describeQueue,
  forecastWait,
  forecastWaits,
  nextQueueNumber,
  promise,
};
