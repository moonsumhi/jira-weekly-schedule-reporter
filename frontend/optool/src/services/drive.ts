import { api } from 'boot/axios'

export type DriveKind = 'post' | 'mindmap' | 'diagram' | 'spreadsheet' | 'excel'

export interface DriveDocument {
  id: string
  kind: DriveKind
  title: string
  content: string
  searchText?: string
  docType: string
  ownerId: string
  ownerName: string
  isShared: boolean
  editorIds: string[]
  editorNames: Record<string, string>
  tags: string[]
  parentId: string | null
  version: number
  createdAt: string
  updatedAt: string
}

export interface DriveDocumentInput {
  kind: DriveKind
  title: string
  content: string
  doc_type: string
  is_shared: boolean
  editor_ids: string[]
  tags: string[]
  parent_id: string | null
  expected_version?: number
}

export interface DriveDocumentTypeOption {
  label: string
  value: string
  isActive: boolean
  template: string
}

export interface DrivePostPreset {
  id: string
  name: string
  title: string
  content: string
  tags: string[]
  docType: string
  createdAt: string | null
}

export interface DrivePostPresetInput {
  name: string
  title: string
  content: string
  tags: string[]
  docType: string
}

export const driveService = {
  list: () => api.get<DriveDocument[]>('/drive/documents').then((response) => response.data),
  create: (input: DriveDocumentInput) => api.post<DriveDocument>('/drive/documents', input).then((response) => response.data),
  uploadExcel: (id: string, file: File) => {
    const form = new FormData()
    form.append('file', file)
    return api.post(`/drive/documents/${id}/excel/upload`, form)
  },
  update: (id: string, input: DriveDocumentInput) => api.put<DriveDocument>(`/drive/documents/${id}`, input).then((response) => response.data),
  remove: (id: string) => api.delete(`/drive/documents/${id}`),
  listDocumentTypes: () => api.get<DriveDocumentTypeOption[]>('/drive/document-types').then((response) => response.data),
  listPresets: () => api.get<DrivePostPreset[]>('/drive/presets').then((response) => response.data),
  createPreset: (input: DrivePostPresetInput) => api.post<DrivePostPreset>('/drive/presets', {
    name: input.name,
    title: input.title,
    content: input.content,
    tags: input.tags,
    doc_type: input.docType,
  }).then((response) => response.data),
  deletePreset: (id: string) => api.delete(`/drive/presets/${id}`),
}
