/**
 * Best order for the rooms a patient still has to visit.
 *
 * This module only describes the visit; the search itself runs in the AI service
 * (ai/service_routing_optimization). Without an answer the doctor's order is kept.
 */
const AppError = require('../../errors/app-error');
const prisma = require('../../lib/prisma');
const { requestAi } = require('../ai-gateway/ai-client');
const { currentQueueEntry } = require('../shared/presenters');
const { forecastWaits } = require('../shared/wait-forecast');
const { DEFAULT_SERVICE_TIMES } = require('../shared/wait-time');
const { moreUrgent } = require('../shared/triage');

const TO_VISIT = ['PENDING', 'READY', 'IN_QUEUE'];
const AI_TIMEOUT_MS = 3_000;

function isClosed(room) {
  return !room?.isActive || (room.equipments.length > 0 && room.equipments.every((item) => item.status === 'INACTIVE'));
}

/** Where the patient is now: the room of the latest service that has started. */
function currentRoom(journey) {
  const visited = journey.tasks
    .filter((task) => task.roomId && task.serviceStart)
    .sort((left, right) => right.serviceStart - left.serviceStart);
  return visited[0]?.roomId || journey.initialRoomId || 'reception';
}

async function optimizeServiceSequence(journeyId, { patientToken, db = prisma, ai = requestAi, now = new Date() } = {}) {
  const journey = await db.patientJourney.findFirst({
    where: { id: journeyId, ...(patientToken ? { patientToken } : {}) },
    include: {
      tasks: {
        include: { blockingDependencies: true, queueEntries: { orderBy: { enqueuedAt: 'desc' } }, room: { include: { equipments: true } } },
        orderBy: [{ sequenceOrder: 'asc' }, { createdAt: 'asc' }],
      },
    },
  });
  if (!journey) throw new AppError('Visit not found', 404, 'VISIT_NOT_FOUND');

  const tasks = journey.tasks.filter((task) => task.roomId && TO_VISIT.includes(task.status)
    && !['CALLED', 'IN_SERVICE'].includes(currentQueueEntry(task)?.status));
  const asOrdered = (source) => ({
    journeyId,
    sequence: tasks.map((task) => ({ taskId: task.id, roomId: task.roomId, sequenceOrder: task.sequenceOrder })),
    blockedTaskIds: [],
    minutesSaved: 0,
    reordered: false,
    source,
  });
  if (tasks.length < 2) return asOrdered('SINGLE_STOP');

  const [waits, corridors] = await Promise.all([
    forecastWaits(tasks.map((task) => {
      const entry = currentQueueEntry(task);
      return entry?.status === 'WAITING'
        ? { queueId: entry.queueId, entryId: entry.id }
        : { queueId: task.queueId, priority: task.clinicalPriority };
    }), { now, db, ai }),
    db.hospitalEdge.findMany({ select: { fromRoomId: true, toRoomId: true, travelMinutes: true } }),
  ]);
  const planned = new Set(tasks.map((task) => task.id));

  let plan;
  try {
    plan = await ai('/api/v1/routing/optimize', {
      method: 'POST',
      timeoutMs: AI_TIMEOUT_MS,
      retryDelaysMs: [],
      body: {
        start_room_id: currentRoom(journey),
        clinical_priority: tasks.map((task) => task.clinicalPriority).reduce(moreUrgent),
        tasks: tasks.map((task, index) => ({
          task_id: task.id,
          after: task.blockingDependencies.map((item) => item.dependsOnTaskId).filter((id) => planned.has(id)),
          options: isClosed(task.room) ? [] : [{
            room_id: task.roomId,
            wait_p50: waits[index]?.p50 ?? 0,
            wait_p80: waits[index]?.p80 ?? 0,
            // Already holding a number there: that line moves on while the patient is elsewhere.
            load: currentQueueEntry(task)?.status === 'WAITING' ? 0 : 1,
            service_minutes: DEFAULT_SERVICE_TIMES[task.serviceType] || 10,
          }],
        })),
        corridors: corridors.map((edge) => ({ from_room_id: edge.fromRoomId, to_room_id: edge.toRoomId, minutes: edge.travelMinutes })),
      },
    });
  } catch {
    return asOrdered('AS_ORDERED');
  }

  // Rooms that are closed right now keep their place after everything that can be done.
  const order = [...plan.stops.map((stop) => stop.task_id), ...plan.blocked_task_ids];
  const places = tasks.map((task, index) => task.sequenceOrder ?? index + 1).sort((left, right) => left - right);
  const sequence = order.map((taskId, index) => ({
    taskId,
    roomId: tasks.find((task) => task.id === taskId).roomId,
    sequenceOrder: places[index],
  }));
  if (plan.reordered || plan.blocked_task_ids.length) {
    await db.$transaction(sequence.map((item) => db.patientJourneyTask.update({
      where: { id: item.taskId },
      data: { sequenceOrder: item.sequenceOrder },
    })));
  }
  return {
    journeyId,
    sequence,
    blockedTaskIds: plan.blocked_task_ids,
    minutesSaved: plan.minutes_saved,
    reordered: plan.reordered,
    source: 'OPTIMIZED',
  };
}

module.exports = { optimizeServiceSequence };
