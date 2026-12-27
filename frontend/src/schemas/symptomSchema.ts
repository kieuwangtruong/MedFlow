import { z } from 'zod'

export const symptomSchema = z.object({
  description: z.string().min(10, 'Mô tả cần ít nhất 10 ký tự').max(2000, 'Mô tả tối đa 2000 ký tự'),
  age: z.number('Vui lòng nhập tuổi').int('Tuổi là số nguyên').min(0, 'Tuổi không hợp lệ').max(120, 'Tuổi không hợp lệ'),
  gender: z.enum(['MALE', 'FEMALE', 'OTHER'], 'Vui lòng chọn giới tính'),
  pregnancyStatus: z.enum(['YES', 'NO', 'NA', 'UNKNOWN']),
  onset: z.string().min(1, 'Vui lòng chọn thời gian xuất hiện'),
  painLevel: z.number().min(0).max(10),
  commonSymptoms: z.array(z.string()),
  dangerSigns: z.array(z.string()),
})

export type SymptomFormData = z.infer<typeof symptomSchema>
