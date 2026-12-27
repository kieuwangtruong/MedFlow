const AppError = require('../../errors/app-error');
const prisma = require('../../lib/prisma');
const { requestAi } = require('../ai-gateway/ai-client');
const { activeAssignmentFilter } = require('../shared/doctor-assignments');
const { floorNumber } = require('../shared/presenters');
const { findRedFlags, normalizeVietnamese } = require('../shared/red-flags');
const { forecastWaits } = require('../shared/wait-forecast');

const DISCLAIMER = 'Kết quả chỉ hỗ trợ phân loại khoa tiếp nhận, không phải chẩn đoán y khoa.';
const EMERGENCY_DEPARTMENT = 'ER';

/** Used only while the AI service cannot answer. */
function fallbackRouting(payload) {
  const normalizedText = normalizeVietnamese(payload?.symptom_text);
  const [redFlag] = findRedFlags(payload?.symptom_text);

  if (redFlag) {
    return {
      normalized_text: normalizedText,
      is_red_flag: true,
      priority: 'EMERGENCY',
      action: 'EMERGENCY_ROUTE',
      recommendations: [{
        rank: 1,
        department_code: EMERGENCY_DEPARTMENT,
        department_name: 'Khoa Cấp cứu',
        clinic_room: 'CC-102',
        confidence: 1,
        eligible: true,
      }],
      confidence_low: false,
      requires_human_review: true,
      red_flag: {
        code: redFlag.code,
        label: redFlag.label,
        matched_terms: [redFlag.phrase],
      },
      message: 'Phát hiện dấu hiệu cần đánh giá khẩn cấp: chuyển Cấp cứu và yêu cầu nhân viên xác nhận ngay.',
      disclaimer: DISCLAIMER,
      source: 'BACKEND_SAFETY_FALLBACK',
    };
  }

  return {
    normalized_text: normalizedText,
    is_red_flag: false,
    priority: 'NORMAL',
    action: 'HUMAN_REVIEW',
    recommendations: [{
      rank: 1,
      department_code: 'GENERAL',
      department_name: 'Khoa Khám bệnh Tổng quát',
      clinic_room: 'PK-TQ-101',
      confidence: 0.4,
      eligible: true,
    }],
    confidence_low: true,
    requires_human_review: true,
    red_flag: null,
    message: 'Dịch vụ AI đang khởi động; tạm chuyển phòng khám Tổng quát và yêu cầu nhân viên xác nhận.',
    disclaimer: DISCLAIMER,
    source: 'BACKEND_SAFETY_FALLBACK',
  };
}

function isAiAvailabilityError(error) {
  return error instanceof AppError && (error.statusCode >= 500 || error.statusCode === 404);
}

async function routeSymptoms(payload, aiRequest = requestAi, options = {}) {
  try {
    const data = await aiRequest('/api/v1/symptom-routing', { method: 'POST', body: payload, ...options });
    return { statusCode: 200, data };
  } catch (error) {
    if (!isAiAvailabilityError(error)) throw error;
    return { statusCode: 200, data: fallbackRouting(payload) };
  }
}

/** Rooms with a doctor on duty and a queue a newcomer can join. */
async function openClinicRooms(db = prisma) {
  const rooms = await db.clinicRoom.findMany({
    where: { isActive: true, doctorAssignments: { some: activeAssignmentFilter() } },
    include: { specialty: { include: { department: true } }, queues: { where: { isActive: true } } },
    orderBy: { code: 'asc' },
  });
  return rooms.map((room) => ({
    id: room.id,
    name: room.name,
    floor: floorNumber(room.floor),
    departmentCode: room.specialty.department.code || room.specialty.departmentId,
    department: room.specialty.department.name,
    queueId: (room.queues.find((queue) => queue.serviceType === 'CLINICAL_CONSULT') || room.queues[0])?.id || null,
  }));
}

/**
 * Turns recommended departments into real rooms: open ones only, quickest first within a
 * department, each with the wait a patient of this priority should expect.
 */
async function recommendRooms(assessment, { priority = 'NORMAL', rooms, db = prisma, ai = requestAi } = {}) {
  const open = rooms || await openClinicRooms(db);
  const suggested = [...assessment.recommendations];
  if (priority === 'EMERGENCY' && suggested[0]?.department_code !== EMERGENCY_DEPARTMENT) {
    suggested.unshift({ department_code: EMERGENCY_DEPARTMENT, department_name: 'Khoa Cấp cứu', confidence: 1 });
  }
  const candidates = suggested.flatMap((item, order) => open
    .filter((room) => room.departmentCode === item.department_code)
    .map((room) => ({ room, order, confidence: item.confidence })));
  const waits = await forecastWaits(candidates.map(({ room }) => ({ queueId: room.queueId, priority })), { db, ai });
  return candidates
    .map(({ room, order, confidence }, index) => ({
      roomId: room.id,
      room: room.name,
      department: room.department,
      departmentCode: room.departmentCode,
      floor: room.floor,
      confidence,
      order,
      // A room whose queue does not exist yet is empty.
      waitingCount: waits[index]?.peopleAhead ?? 0,
      estimatedWait: Math.round(waits[index]?.p50 ?? 0),
      estimatedWaitUpper: Math.round(waits[index]?.p80 ?? 0),
    }))
    .sort((left, right) => left.order - right.order || left.estimatedWait - right.estimatedWait)
    .filter((option, index, all) => all.findIndex((other) => other.departmentCode === option.departmentCode) === index)
    .map(({ order: _order, ...option }) => option);
}

/** AI answer plus real rooms. `priority` is what triage decided, when it already has. */
async function recommend(payload, { priority, aiOptions, db = prisma, ai = requestAi } = {}) {
  const rooms = await openClinicRooms(db);
  const request = { ...payload, available_department_codes: [...new Set(rooms.map((room) => room.departmentCode))] };
  const { data } = await routeSymptoms(request, ai, aiOptions);
  const decided = typeof priority === 'function' ? priority(data) : priority || data.priority;
  return { ...data, priority: decided, options: await recommendRooms(data, { priority: decided, rooms, db, ai }) };
}

module.exports = {
  assessIntake: recommend,
  fallbackRouting,
  openClinicRooms,
  recommend,
  recommendRooms,
  routeSymptoms,
};
