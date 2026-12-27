import { rooms, routingRecommendation } from '../mocks/data'
import type { AIRecommendation, Priority, Room, SymptomReport } from '../types'
import axiosClient, { mockDelay, USE_MOCK_API } from './axiosClient'

export type RoomOption = Room & {
  department: string
  room: string
  confidence: number
  estimatedWait: number
  queueLength?: number
  distance?: number
  score?: number
  [key: string]: unknown
}

export interface RoutingAnswer {
  options: RoomOption[]
  message: string
  requiresHumanReview: boolean
  isRedFlag: boolean
}

interface SymptomRoutingResponse {
  priority: Priority
  message: string
  requires_human_review: boolean
  triage: { priority: string; rationale: string }
  options: RoomOption[]
}

export interface SymptomRoutingContext {
  age: number
  gender: 'MALE' | 'FEMALE' | 'OTHER' | 'UNKNOWN'
  pregnancyStatus: 'YES' | 'NO' | 'NA' | 'UNKNOWN'
}

export const toAIRecommendation = (answer: RoutingAnswer, priority: Priority): AIRecommendation => {
  const [best, ...alternatives] = answer.options
  if (!best) throw new Error('Hiện chưa có phòng khám phù hợp đang mở. Vui lòng báo nhân viên tại quầy.')
  return {
    ...best,
    reason: answer.message,
    priority,
    requiresHumanReview: answer.requiresHumanReview,
    isRedFlag: answer.isRedFlag,
    alternatives,
  }
}

export const aiApi = {
  patientIntakeRouting: async (symptoms: SymptomReport, context: SymptomRoutingContext): Promise<AIRecommendation> => {
    if (USE_MOCK_API) return mockDelay(routingRecommendation, 1200)

    const { data } = await axiosClient.post<SymptomRoutingResponse>('/symptom-routing', {
      symptom_text: symptoms.description,
      age: context.age,
      gender: context.gender,
      pregnancy_status: context.pregnancyStatus,
    })
    const isRedFlag = data.priority === 'EMERGENCY'
    const requiresHumanReview = isRedFlag || data.requires_human_review
    return toAIRecommendation({
      options: data.options,
      isRedFlag,
      requiresHumanReview,
      message: isRedFlag
        ? data.triage.rationale
        : requiresHumanReview ? 'Mô hình chưa chắc chắn; cần nhân viên xác nhận phòng trước khi tạo lộ trình.' : data.message,
    }, data.priority)
  },
  symptomRouting: async (symptoms: string | SymptomReport, context: SymptomRoutingContext = { age: 30, gender: 'UNKNOWN', pregnancyStatus: 'UNKNOWN' }): Promise<AIRecommendation> => {
    const report: SymptomReport = typeof symptoms === 'string'
      ? { description: symptoms, symptoms: [], duration: '', severity: 'MILD' } as unknown as SymptomReport
      : symptoms
    return aiApi.patientIntakeRouting(report, context)
  },
  fastestRoom: async (payload: { type?: string } & Record<string, unknown>): Promise<Room[]> => {
    if (USE_MOCK_API) {
      const serviceType = payload.type === 'Siêu âm' ? 'ABDOMINAL_ULTRASOUND' : 'XRAY'
      return mockDelay(rooms.filter((room) => (room as unknown as { serviceTypes?: string[] }).serviceTypes?.includes(serviceType) ?? true))
    }
    const { data } = await axiosClient.post<Room[]>('/routing/fastest-room', payload)
    return data
  },
}
