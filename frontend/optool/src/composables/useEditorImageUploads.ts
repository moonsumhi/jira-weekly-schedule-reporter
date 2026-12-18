import { api } from 'boot/axios'

export function useEditorImageUploads(setUploading: (value: boolean) => void, uploadUrl?: () => string | undefined) {
  async function uploadImageBlob(blob: Blob | File): Promise<string | null> {
    try {
      const fd = new FormData()
      fd.append('file', blob, blob instanceof File ? blob.name : 'image.png')
      const { data } = await api.post<{ url: string }>(uploadUrl?.() ?? '/pm/uploads', fd)
      return data.url
    } catch {
      return null
    }
  }

  // 이미지 업로드를 전부 이 큐를 통해 직렬화한다. 같은 이미지를 빠르게 연속으로
  // 붙여넣으면(Ctrl+V 반복) addImageBlobHook 호출이 서로 겹치면서 일부가 빈 링크로
  // 삽입되는 문제가 있었는데, 붙여넣기 방식(단일/다중, hook/직접삽입)과 무관하게
  // 모든 업로드를 하나의 체인으로 묶어 항상 이전 업로드가 끝난 뒤 다음이 시작되도록 한다.
  let uploadChain: Promise<unknown> = Promise.resolve()
  let pendingUploads = 0
  function queueUpload(blob: Blob | File): Promise<string | null> {
    pendingUploads += 1
    setUploading(true)
    const run = uploadChain.then(() => uploadImageBlob(blob))
    uploadChain = run.then(() => undefined, () => undefined)
    return run.finally(() => {
      pendingUploads -= 1
      // Keep saving disabled until the consumer has inserted the returned image.
      setTimeout(() => setUploading(pendingUploads > 0), 0)
    })
  }
  return queueUpload
}

export function dataUrlToBlob(dataUrl: string): Blob {
  const sepIdx = dataUrl.indexOf(',')
  const header = dataUrl.slice(0, sepIdx)
  const b64    = dataUrl.slice(sepIdx + 1)
  const mime   = header.match(/data:([^;]+)/)?.[1] ?? 'image/png'
  const decoded = atob(b64)
  const bytes = new Uint8Array(decoded.length)
  for (let i = 0; i < decoded.length; i++) bytes[i] = decoded.charCodeAt(i)
  return new Blob([bytes], { type: mime })
}

export function usableImageSource(source: string): boolean {
  try {
    const url = new URL(source, window.location.origin)
    return ['http:', 'https:'].includes(url.protocol)
      || /^data:image\/[a-z0-9.+-]+;base64,/i.test(source)
  } catch {
    return false
  }
}

export function htmlImageSources(html: string): string[] {
  if (!html || !/<img\b/i.test(html)) return []
  const parsed = new DOMParser().parseFromString(html, 'text/html')
  return Array.from(parsed.images)
    .map(image => image.getAttribute('src')?.trim() ?? '')
    .filter((source, index, sources) => usableImageSource(source) && sources.indexOf(source) === index)
}
