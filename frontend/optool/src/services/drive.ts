import { api } from 'boot/axios'

export type DriveKind = 'post' | 'mindmap' | 'diagram' | 'spreadsheet' | 'excel' | 'archive'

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
  lastSavedBy?: string | null
  lastSavedUserId?: string | null
  lastSavedAt?: string | null
  deletedAt?: string | null
  deletedBy?: string | null
  fileName?: string | null
  fileSize?: number | null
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
  deletedAt?: string | null
  deletedBy?: string | null
}

export interface DriveTrash {
  documents: DriveDocument[]
  folders: DriveFolder[]
}

export interface DriveDocumentHistory {
  id: string
  documentId: string
  documentTitle: string
  action: string
  actorName: string
  occurredAt: string
  version?: number | null
  versionId?: string | null
  snapshotVersion?: number | null
  matchesCurrent?: boolean | null
  details: {
    sourceDocumentTitle?: string
    copyDocumentTitle?: string
    changedFields?: string[]
    fromFolderTitle?: string
    toFolderTitle?: string
    fileName?: string
    fileSize?: number
    changedCells?: number
    sheetName?: string
    sheet?: string
    cell?: string
    dimension?: string
  }
}

export type HistoryCell = [row: number, column: number, before: string | null, after: string | null]
export interface ExcelHistoryGrid {
  hasCurrent: boolean
  truncated: boolean
  sheets: { name: string; inVersion: boolean; inCurrent: boolean; cells: HistoryCell[] }[]
}

export interface DriveVersionPreview {
  excelGrid?: ExcelHistoryGrid | null
  versionNumber: number
  kind: DriveKind
  title: string
  docType: string
  tags: string[]
  contentPreview: string
  truncated: boolean
  fileName?: string | null
  fileSize?: number | null
  matchesCurrent: boolean
}

export interface DriveFolderInput {
  title: string
  parent_id: string | null
  is_shared: boolean
  editor_ids: string[]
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
  renameFolder: (id: string, title: string) => api.patch<DriveFolder>(`/drive/folders/${id}/title`, { title }).then((response) => response.data),
  moveFolder: (id: string, parentId: string | null) => api.patch<DriveFolder>(`/drive/folders/${id}/parent`, { parent_id: parentId }).then((response) => response.data),
  moveDocument: (id: string, folderId: string | null, expectedVersion: number) => api.patch<DriveDocument>(`/drive/documents/${id}/folder`, {
    folder_id: folderId,
    expected_version: expectedVersion,
  }).then((response) => response.data),
  removeFolder: (id: string) => api.delete(`/drive/folders/${id}`),
  listTrash: () => api.get<DriveTrash>('/drive/trash').then((response) => response.data),
  restoreDocument: (id: string) => api.post<DriveDocument>(`/drive/trash/documents/${id}/restore`).then((response) => response.data),
  restoreFolder: (id: string) => api.post<DriveFolder>(`/drive/trash/folders/${id}/restore`).then((response) => response.data),
  permanentlyDeleteDocument: (id: string) => api.delete(`/drive/trash/documents/${id}/permanent`),
  permanentlyDeleteFolder: (id: string) => api.delete(`/drive/trash/folders/${id}/permanent`),
  listHistory: (id: string) => api.get<DriveDocumentHistory[]>(`/drive/documents/${id}/history`).then((response) => response.data),
  previewVersion: (id: string, versionId: string) => api.get<DriveVersionPreview>(`/drive/documents/${id}/history/${versionId}/preview`).then((response) => response.data),
  adoptVersion: (id: string, versionId: string) => api.post<DriveDocument>(`/drive/documents/${id}/history/${versionId}/adopt`).then((response) => response.data),
  create: (input: DriveDocumentInput) => api.post<DriveDocument>('/drive/documents', input).then((response) => response.data),
  duplicate: (id: string) => api.post<DriveDocument>(`/drive/documents/${id}/duplicate`).then((response) => response.data),
  uploadExcel: (id: string, file: File) => {
    const form = new FormData()
    form.append('file', file)
    return api.post(`/drive/documents/${id}/excel/upload`, form)
  },
  uploadArchive: (file: File, options: { isShared: boolean; editorIds: string[]; tags: string[]; folderId: string | null }) => {
    const form = new FormData()
    form.append('file', file)
    form.append('is_shared', String(options.isShared))
    form.append('editor_ids', JSON.stringify(options.editorIds))
    form.append('tags', JSON.stringify(options.tags))
    if (options.folderId) form.append('folder_id', options.folderId)
    return api.post<DriveDocument>('/drive/archives', form, { timeout: 60 * 60 * 1000 }).then((response) => response.data)
  },
  downloadArchive: (id: string) => api.get<Blob>(`/drive/documents/${id}/archive`, { responseType: 'blob' }).then((response) => response.data),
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
