const assert = require('node:assert/strict');
const { test } = require('node:test');
const { describeQueue, forecastWait, forecastWaits, nextQueueNumber, promise } = require('../src/modules/shared/wait-forecast');

const NOW = new Date('2026-12-17T02:30:00Z'); // 09:30 in Vietnam
const ago = (minutes) => new Date(NOW.getTime() - minutes * 60_000);

let serial = 0;
function entry(status, { joined, called, priority = 'NORMAL', bump = false, task = {}, queueId = 'Q1' } = {}) {
  serial += 1;
  return {
    id: `entry-${serial}`,
    queueId,
    status,
    priority,
    isPriorityBump: bump,
    queueNumber: serial,
    enqueuedAt: ago(joined),
    calledAt: called == null ? null : ago(called),
    serviceStartAt: null,
    task: { taskType: 'INITIAL_CONSULT', serviceType: 'CLINICAL_CONSULT', status: 'IN_QUEUE', readinessStatus: null, ...task },
  };
}

function fakeDb(entries, queues = [{ id: 'Q1', serviceType: 'CLINICAL_CONSULT', room: { doctorAssignments: [{ doctorId: 'D1' }] } }]) {
  return {
    serviceQueue: { findMany: async ({ where }) => queues.filter((queue) => where.id.in.includes(queue.id)) },
    patientQueueEntry: {
      findMany: async ({ where }) => entries.filter((item) => where.queueId.in.includes(item.queueId)
        && (where.status.in ? where.status.in.includes(item.status) : item.status === where.status)),
      aggregate: async ({ where }) => ({
        _max: {
          queueNumber: entries
            .filter((item) => item.queueId === where.queueId && item.enqueuedAt >= where.enqueuedAt.gte)
            .reduce((highest, item) => Math.max(highest, item.queueNumber), 0) || null,
        },
      }),
    },
  };
}

const answering = (minutesPerPerson) => async (_path, { body }) => ({
  model_version: 'wait-test',
  estimates: body.snapshots.map((item) => ({
    snapshot_id: item.snapshot_id,
    p50_minutes: item.people_ahead * minutesPerPerson,
    p80_minutes: item.people_ahead * minutesPerPerson * 2,
    p90_minutes: item.people_ahead * minutesPerPerson * 3,
  })),
});

test('the snapshot counts only people who are really in line', () => {
  const entries = [
    entry('DONE', { joined: 70, called: 50 }),
    entry('DONE', { joined: 60, called: 40 }),
    entry('IN_SERVICE', { joined: 45, called: 10 }),
    entry('WAITING', { joined: 25 }),
    entry('WAITING', { joined: 20, task: { status: 'WAITING_RESULT' } }), // away for an X-ray
    entry('WAITING', { joined: 3000 }), // nobody closed this one two days ago
    entry('CANCELLED', { joined: 15 }),
  ];
  const { snapshot } = describeQueue({ entries, patient: { priority: 'NORMAL' }, servers: 1, now: NOW });

  assert.equal(snapshot.people_ahead, 1);
  assert.equal(snapshot.in_service, 1);
  assert.equal(snapshot.starts_last_30m, 1);
  assert.equal(snapshot.starts_last_60m, 3);
  assert.equal(snapshot.minutes_since_last_start, 10);
  assert.deepEqual(snapshot.recent_waits_minutes, [35, 20, 20]);
  assert.equal(snapshot.hour, 9.5);
});

test('priority decides who is ahead, and later urgent arrivals count as overtaking', () => {
  const normal = entry('WAITING', { joined: 30 });
  const urgent = entry('WAITING', { joined: 10, priority: 'URGENT' });
  const emergency = entry('WAITING', { joined: 5, priority: 'EMERGENCY' });
  const entries = [normal, urgent, emergency];
  const ahead = (patient) => describeQueue({ entries, patient, now: NOW }).snapshot.people_ahead;

  assert.equal(ahead(emergency), 0);
  assert.equal(ahead(urgent), 1);
  assert.equal(ahead(normal), 2);
  assert.equal(ahead({ priority: 'NORMAL' }), 3);
  assert.equal(ahead({ priority: 'NORMAL', isPriorityBump: true }), 1);
  assert.equal(describeQueue({ entries, patient: normal, now: NOW }).snapshot.overtaking_per_hour, 1);
});

test('the pace follows the room: a slow room gets longer slots than planned', () => {
  const slow = [];
  for (let index = 0; index < 12; index += 1) slow.push(entry('DONE', { joined: 400, called: 300 - index * 20 }));
  const { snapshot } = describeQueue({ entries: slow, patient: { priority: 'NORMAL' }, now: NOW });
  assert.ok(snapshot.slot_minutes > 14 && snapshot.slot_minutes < 20, String(snapshot.slot_minutes));

  const empty = describeQueue({ entries: [], patient: { priority: 'NORMAL' }, servers: 2, serviceType: 'XRAY', now: NOW }).snapshot;
  assert.equal(empty.slot_minutes, 4); // 8 planned minutes shared by two machines
  assert.equal(empty.minutes_since_last_start, null);
});

test('one call answers for several queues and keeps their order', async () => {
  const first = entry('WAITING', { joined: 20 });
  const second = entry('WAITING', { joined: 10 });
  const other = entry('WAITING', { joined: 5, queueId: 'Q2' });
  const queues = ['Q1', 'Q2'].map((id) => ({ id, serviceType: 'CLINICAL_CONSULT', room: { doctorAssignments: [] } }));
  let calls = 0;
  const ai = async (...args) => { calls += 1; return answering(7)(...args); };

  const waits = await forecastWaits([
    { queueId: 'Q1', entryId: second.id }, { queueId: 'Q2' }, { queueId: undefined }, { queueId: 'Q1', entryId: first.id }, { queueId: 'Q1', entryId: 'gone' },
  ], { now: NOW, db: fakeDb([first, second, other], queues), ai });

  assert.equal(calls, 1);
  assert.deepEqual(waits.map((wait) => wait && [wait.peopleAhead, wait.p50, wait.source]), [
    [1, 7, 'wait-test'], [1, 7, 'wait-test'], null, [0, 0, 'wait-test'], null,
  ]);
  assert.deepEqual(promise(waits[0]), { predictedWaitP50: 7, predictedWaitP80: 14, waitModelVersion: 'wait-test' });
  assert.deepEqual(promise(null), {});
});

test('queue numbers never go back when earlier patients leave', async () => {
  const entries = [entry('DONE', { joined: 90, called: 80 }), entry('DONE', { joined: 80, called: 60 }), entry('WAITING', { joined: 20 })];
  assert.equal(await nextQueueNumber(fakeDb(entries), 'Q1', NOW), entries[2].queueNumber + 1);
  assert.equal(await nextQueueNumber(fakeDb([]), 'Q1', NOW), 1);
});

test('the formula answers when the AI service is asleep, and the next refresh does not wait for it', async () => {
  const entries = [entry('IN_SERVICE', { joined: 30, called: 5 }), entry('WAITING', { joined: 20 }), entry('WAITING', { joined: 15 })];
  let calls = 0;
  const asleep = async () => { calls += 1; throw new Error('timeout'); };
  const options = { now: NOW, db: fakeDb(entries), ai: asleep };

  const wait = await forecastWait({ queueId: 'Q1' }, options);
  assert.equal(wait.source, 'formula');
  assert.equal(wait.peopleAhead, 2);
  assert.equal(wait.p50, 25); // two people at 10 minutes, and half of the one in the room
  assert.equal(wait.p80, 37.5);
  await forecastWait({ queueId: 'Q1' }, options);
  assert.equal(calls, 1);
});
