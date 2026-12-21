import { api } from 'src/boot/axios'

export type WorkDocumentPreset = {
  id: string
  templateId: string
  name: string
  data: Record<string, Record<string, unknown> | Record<string, unknown>[]>
  createdAt: string
  warnings?: unknown[]
}

export const workDocumentPresetService = {
  async list(templateId: string): Promise<WorkDocumentPreset[]> {
    const { data } = await api.get<WorkDocumentPreset[]>('/work-document-presets', { params: { template_id: templateId } })
    return data
  },
  async create(templateId: string, name: string, presetData: WorkDocumentPreset['data']): Promise<WorkDocumentPreset> {
    const { data } = await api.post<WorkDocumentPreset>('/work-document-presets', {
      template_id: templateId, name, data: presetData,
    })
    return data
  },
  async importFile(templateId: string, name: string, file: File): Promise<WorkDocumentPreset> {
    const form = new FormData()
    form.append('template_id', templateId)
    form.append('name', name)
    form.append('file', file)
    const { data } = await api.post<WorkDocumentPreset>('/work-document-presets/import', form)
    return data
  },
  async remove(id: string): Promise<void> {
    await api.delete(`/work-document-presets/${id}`)
  },
}
