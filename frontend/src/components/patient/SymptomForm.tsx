import { zodResolver } from '@hookform/resolvers/zod'
import { AlertTriangle } from 'lucide-react'
import { Controller, useForm } from 'react-hook-form'
import { symptomSchema, type SymptomFormData } from '../../schemas/symptomSchema'
import { AppButton } from '../common/AppButton'

const symptoms = ['Sốt', 'Ho', 'Đau đầu', 'Buồn nôn', 'Chóng mặt', 'Đau bụng', 'Mệt mỏi']
const dangers = ['Khó thở', 'Đau ngực', 'Ngất', 'Chảy máu nhiều', 'Co giật']

const toggle = (items: string[], item: string) => items.includes(item) ? items.filter((value) => value !== item) : [...items, item]

export function SymptomForm({ onSubmit, loading, knownAge }: { onSubmit: (data: SymptomFormData) => void; loading?: boolean; knownAge?: number }) {
  const { register, control, handleSubmit, watch, setValue, formState: { errors } } = useForm<SymptomFormData>({
    resolver: zodResolver(symptomSchema),
    defaultValues: { description: '', age: knownAge, pregnancyStatus: 'NA', onset: '', painLevel: 0, commonSymptoms: [], dangerSigns: [] },
  })
  const selectedDangers = watch('dangerSigns')
  const isFemale = watch('gender') === 'FEMALE'

  return <form onSubmit={handleSubmit(onSubmit)} className="card space-y-6">
    <label className="block">
      <span className="field-label">Mô tả triệu chứng</span>
      <textarea {...register('description')} rows={5} className="form-control" placeholder="Kể như đang nói với bác sĩ: đau ở đâu, cảm giác thế nào, có gì kèm theo..."/>
      {errors.description && <span className="text-sm text-red-600">{errors.description.message}</span>}
    </label>
    <div className="grid gap-5 sm:grid-cols-3">
      <label>
        <span className="field-label">Tuổi người bệnh</span>
        <input type="number" min="0" max="120" inputMode="numeric" {...register('age', { valueAsNumber: true })} className="form-control"/>
        {errors.age && <span className="text-sm text-red-600">{errors.age.message}</span>}
      </label>
      <label>
        <span className="field-label">Giới tính</span>
        <select {...register('gender', { onChange: (event) => setValue('pregnancyStatus', event.target.value === 'FEMALE' ? 'NO' : 'NA') })} defaultValue="" className="form-control">
          <option value="" disabled>Chọn</option><option value="FEMALE">Nữ</option><option value="MALE">Nam</option><option value="OTHER">Khác</option>
        </select>
        {errors.gender && <span className="text-sm text-red-600">{errors.gender.message}</span>}
      </label>
      {isFemale && <label>
        <span className="field-label">Đang mang thai?</span>
        <select {...register('pregnancyStatus')} className="form-control"><option value="NO">Không</option><option value="YES">Có</option><option value="UNKNOWN">Chưa rõ</option></select>
      </label>}
    </div>
    <div className="grid gap-5 sm:grid-cols-2">
      <label>
        <span className="field-label">Xuất hiện từ khi nào?</span>
        <select {...register('onset')} className="form-control"><option value="">Chọn thời gian</option><option value="today">Hôm nay</option><option value="1-3-days">1–3 ngày</option><option value="week">Khoảng một tuần</option><option value="longer">Lâu hơn</option></select>
        {errors.onset && <span className="text-sm text-red-600">{errors.onset.message}</span>}
      </label>
      <label>
        <span className="field-label">Mức độ đau: {watch('painLevel')}/10</span>
        <input type="range" min="0" max="10" {...register('painLevel', { valueAsNumber: true })} className="mt-4 w-full accent-teal-700"/>
      </label>
    </div>
    <Controller control={control} name="commonSymptoms" render={({ field }) => <div>
      <span className="field-label">Triệu chứng phổ biến</span>
      <div className="flex flex-wrap gap-2">{symptoms.map((item) => <button type="button" key={item} onClick={() => field.onChange(toggle(field.value, item))} className={`rounded-full border px-3 py-2 text-sm font-semibold ${field.value.includes(item) ? 'border-teal-600 bg-teal-50 text-teal-800' : 'border-slate-200'}`}>{item}</button>)}</div>
    </div>}/>
    <Controller control={control} name="dangerSigns" render={({ field }) => <div>
      <span className="field-label text-red-700">Dấu hiệu nguy hiểm</span>
      <div className="grid gap-2 sm:grid-cols-2">{dangers.map((item) => <label key={item} className="flex items-center gap-3 rounded-xl border border-red-100 bg-red-50/50 p-3"><input type="checkbox" checked={field.value.includes(item)} onChange={() => field.onChange(toggle(field.value, item))} className="h-5 w-5 accent-red-600"/>{item}</label>)}</div>
    </div>}/>
    {selectedDangers.length > 0 && <div className="flex gap-3 rounded-xl bg-red-100 p-4 font-semibold text-red-800"><AlertTriangle className="shrink-0"/>Bạn sẽ được chuyển đến Cấp cứu. Hãy báo nhân viên ngay hoặc gọi 115.</div>}
    <AppButton type="submit" loading={loading} className="w-full text-lg">Gửi triệu chứng và nhận điều phối</AppButton>
  </form>
}
