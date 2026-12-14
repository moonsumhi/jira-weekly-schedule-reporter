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
  folderId: string | null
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
  folder_id?: string | null
  expected_version?: number
}

export interface DriveFolder {
  id: string
  title: string
  ownerId: string
  ownerName: string
  isShared: boolean
  editorIds: string[]
  editorNames: Record<string, string>
  parentId: string | null
  createdAt: string
  updatedAt: string
}

export interface DriveFolderInput {
  title: string
  parent_id: string | null
  is_shared: boolean
  editor_ids: string[]
}

export interface DriveDeletionRequest {
  id: string
  targetType: 'document' | 'folder'
  targetId: string
  targetTitle: string
  reason: string
  requesterId: string
  requesterName: string
  requesterEmail: string
  status: 'pending' | 'approved' | 'rejected'
  createdAt: string
  reviewedBy: string | null
  reviewedAt: string | null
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
  listFolders: () => api.get<DriveFolder[]>('/drive/folders').then((response) => response.data),
  createFolder: (input: DriveFolderInput) => api.post<DriveFolder>('/drive/folders', input).then((response) => response.data),
  moveDocument: (id: string, folderId: string | null, expectedVersion: number) => api.patch<DriveDocument>(`/drive/documents/${id}/folder`, {
    folder_id: folderId,
    expected_version: expectedVersion,
  }).then((response) => response.data),
  removeFolder: (id: string) => api.delete(`/drive/folders/${id}`),
  listDeletionRequests: () => api.get<DriveDeletionRequest[]>('/drive/deletion-requests').then((response) => response.data),
  createDeletionRequest: (targetType: DriveDeletionRequest['targetType'], targetId: string, reason: string) => api.post<DriveDeletionRequest>('/drive/deletion-requests', {
    target_type: targetType,
    target_id: targetId,
    reason,
  }).then((response) => response.data),
  reviewDeletionRequest: (id: string, decision: 'approve' | 'reject') => api.patch<DriveDeletionRequest>(`/drive/deletion-requests/${id}`, { decision }).then((response) => response.data),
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
