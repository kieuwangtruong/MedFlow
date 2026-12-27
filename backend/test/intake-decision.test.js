const assert = require('node:assert/strict');
const { test } = require('node:test');
const AppError = require('../src/errors/app-error');
const { moreUrgent } = require('../src/modules/shared/triage');
const { assessIntake } = require('../src/modules/symptom-routing/symptom-routing.service');

function room(id, departmentCode, queueId, floor = 'Tầng 1') {
  return {
    id, name: `Phòng ${id}`, floor,
    specialty: { departmentId: departmentCode, department: { code: departmentCode, name: `Khoa ${departmentCode}` } },
    queues: queueId ? [{ id: queueId, serviceType: 'CLINICAL_CONSULT' }] : [],
  };
}

function fakeDb(rooms, waitingByQueue = {}) {
  const entries = Object.entries(waitingByQueue).flatMap(([queueId, count]) => Array.from({ length: count }, (_, index) => ({
    id: `${queueId}-${index}`, queueId, status: 'WAITING', priority: 'NORMAL', isPriorityBump: false, queueNumber: index + 1,
    enqueuedAt: new Date(Date.now() - 60_000 * (count - index)), calledAt: null, serviceStartAt: null, task: { status: 'IN_QUEUE' },
  })));
  return {
    clinicRoom: { findMany: async () => rooms },
    serviceQueue: { findMany: async () => [] },
    patientQueueEntry: { findMany: async ({ where }) => (where.status === 'DONE' ? [] : entries.filter((entry) => where.queueId.in.includes(entry.queueId))) },
  };
}

function fakeAi(intake, seen = []) {
  return async (path, options) => {
    seen.push({ path, body: options?.body });
    return intake;
  };
}

test('moreUrgent picks the higher urgency level', () => {
  assert.equal(moreUrgent('NORMAL', 'URGENT'), 'URGENT');
  assert.equal(moreUrgent('EMERGENCY', 'NORMAL'), 'EMERGENCY');
  assert.equal(moreUrgent('NORMAL', 'NORMAL'), 'NORMAL');
});

test('fake helpers construct valid fixtures', () => {
  const r = room('R1', 'NOI_TONG_QUAT', 'Q1');
  const db = fakeDb([r], { Q1: 2 });
  assert.equal(r.id, 'R1');
  assert.ok(db.clinicRoom.findMany);
  assert.ok(fakeAi({}));
  assert.ok(AppError);
  assert.ok(assessIntake);
});
